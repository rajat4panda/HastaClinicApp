"""Treatment-completed service (P5-04).

Owns the post-completion fan-out:

1. **Aftercare** — schedule an immediate WhatsApp/SMS to the patient.
2. **Review prompt** — schedule a +48h "rate your visit" message.
3. **Day-7 follow-up** — schedule a check-in 7 days out.
4. **Day-30 follow-up** — schedule a check-in 30 days out.
5. **Consumable deduction** — currently a no-op (data model gap;
   see ``deduct_consumables`` docstring).

All four scheduled touches are persisted as ``AppointmentFollowup``
rows in the same DB transaction as the consumable deduction. Idempotent
on (appointment_id, kind) — re-delivering ``appointment.completed``
does NOT produce duplicate touches. The handler relies on this.

Why this is a single service, not four
--------------------------------------
The four touches share:
- The same DB transaction (atomicity: either all four are scheduled
  or none are; we don't want a partial fan-out where the patient
  gets aftercare but no day-7 check-in).
- The same idempotency key shape (appointment_id + kind).
- The same lookup logic (load appointment + patient + branch once,
  reuse for all four).

A per-touch service would force four redundant queries.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.appointment import Appointment, AppointmentStatus
from app.db.models.appointment_followup import (
    AppointmentFollowup,
    FollowupKind,
    FollowupStatus,
    LEAD_TIME_HOURS,
)

logger = logging.getLogger(__name__)


# The four kinds we schedule on every completion. Defined as a constant
# so tests can assert "exactly these, in this order" rather than reading
# the handler's body.
TOUCHES_ON_COMPLETION: tuple[FollowupKind, ...] = (
    FollowupKind.AFTERCARE_NOW,
    FollowupKind.REVIEW_PROMPT,
    FollowupKind.FOLLOWUP_DAY_7,
    FollowupKind.FOLLOWUP_DAY_30,
)


@dataclass
class CompletionResult:
    appointment_id:   UUID
    is_new:           bool                # False if all touches already existed
    scheduled_count:  int                  # how many new rows were created
    skipped_count:    int                  # how many already existed (idempotent)
    consumables_deducted: bool             # True if the service kit was (or already was) deducted


class TreatmentCompletedService:
    """Owns the post-completion fan-out.

    Construct per-request with an open AsyncSession. Caller commits.
    """

    def __init__(self, session: AsyncSession):
        self._session = session

    async def process_completion(
        self,
        appointment_id: UUID,
        *,
        completed_at: Optional[datetime] = None,
    ) -> CompletionResult:
        """Schedule all four touches for a completed appointment.

        Idempotent: re-running on the same appointment finds existing
        rows and returns ``is_new=False`` with ``scheduled_count=0``.

        ``completed_at`` defaults to the system clock — overridable so
        tests can pin due_at expectations.
        """
        appt = await self._session.get(Appointment, appointment_id)
        if appt is None:
            raise ValueError(f"Appointment {appointment_id} not found")

        # Defensive: only schedule for actually-completed appointments.
        # The event publisher already guards this, but a future caller
        # (an admin "rerun completion fan-out" button, say) could call
        # us on a non-completed row.
        appt_status = (
            appt.status.value if hasattr(appt.status, "value") else appt.status
        )
        if str(appt_status) != AppointmentStatus.COMPLETED.value:
            raise ValueError(
                f"Appointment {appointment_id} is in status {appt_status!r}, "
                f"not COMPLETED — refusing to schedule completion touches"
            )

        completed_at = completed_at or datetime.now(timezone.utc)

        # ── 1. Schedule the four touches ─────────────────────────────────
        scheduled = 0
        skipped   = 0
        for kind in TOUCHES_ON_COMPLETION:
            created = await self._schedule_touch(
                appt          = appt,
                kind          = kind,
                completed_at  = completed_at,
            )
            if created:
                scheduled += 1
            else:
                skipped += 1

        # ── 2. Consumable deduction (currently no-op) ───────────────────
        deducted = await self.deduct_consumables(appt)

        return CompletionResult(
            appointment_id        = appt.id,
            is_new                = scheduled > 0,
            scheduled_count       = scheduled,
            skipped_count         = skipped,
            consumables_deducted  = deducted,
        )

    # ── Touch scheduling ──────────────────────────────────────────────────

    async def _schedule_touch(
        self,
        *,
        appt:         Appointment,
        kind:         FollowupKind,
        completed_at: datetime,
    ) -> bool:
        """Insert one followup row. Returns True if a new row was created,
        False if a row already existed for (appointment_id, kind)."""
        due_at = completed_at + timedelta(hours=LEAD_TIME_HOURS[kind])

        row = AppointmentFollowup(
            appointment_id = appt.id,
            patient_id     = appt.patient_id,
            branch_id      = appt.branch_id,
            kind           = kind,
            due_at         = due_at,
            status         = FollowupStatus.PENDING,
        )
        self._session.add(row)

        try:
            # We use a SAVEPOINT-style nested flush so a UNIQUE violation
            # on (appointment_id, kind) doesn't poison the outer
            # transaction. Each kind is independent; one duplicate
            # shouldn't roll back the others.
            async with self._session.begin_nested():
                await self._session.flush()
            return True
        except IntegrityError:
            # Idempotent path: row already exists. The nested-savepoint
            # rollback is automatic via the context manager exit.
            logger.debug(
                "treatment_completed: %s touch for appointment %s already "
                "scheduled — idempotent skip",
                kind.value, appt.id,
            )
            return False

    # ── Consumable deduction (S19 / P5-04b) ───────────────────────────────

    async def deduct_consumables(self, appt: Appointment) -> bool:
        """FEFO-deduct the appointment's service treatment kit from stock.

        Now live (was a no-op until the S19 schema landed). Flow:

        1. No ``service_id`` on the appointment → nothing to deduct (legacy /
           walk-in / free-text). Returns False.
        2. **Idempotency** — if an ``AUTO_KIT`` dispersal already exists for
           this appointment, the event has been processed before (the Beat
           replay net can re-deliver ``appointment.completed``). Returns True
           without deducting again.
        3. Load the service's ``service_consumables`` kit. Empty kit → returns
           False.
        4. FEFO-deduct via ``InventoryService.disperse_kit`` (graceful: never
           raises, deducts what's available, reports shortfalls). The dispersal
           is created in *this* transaction, so it commits atomically with the
           four followup touches.

        Returns True when the kit is (or already was) deducted, False when
        there's nothing to deduct.
        """
        from app.db.models.inventory import StockDispersal
        from app.db.models.service_consumable import ServiceConsumable
        from app.inventory.service import InventoryService

        if not getattr(appt, "service_id", None):
            logger.debug("deduct_consumables: appt %s has no service_id — skip", appt.id)
            return False

        # Idempotency guard — already auto-deducted?
        existing = await self._session.scalar(
            select(StockDispersal.id).where(
                StockDispersal.appointment_id == appt.id,
                StockDispersal.source == "AUTO_KIT",
            ).limit(1)
        )
        if existing is not None:
            logger.debug("deduct_consumables: appt %s already auto-deducted — skip", appt.id)
            return True

        # Load the kit.
        kit = (await self._session.scalars(
            select(ServiceConsumable).where(
                ServiceConsumable.service_id == appt.service_id
            )
        )).all()
        if not kit:
            logger.debug("deduct_consumables: service %s has no kit — skip", appt.service_id)
            return False

        line_items = [(row.inventory_item_id, row.quantity) for row in kit]
        result = await InventoryService(self._session).disperse_kit(
            branch_id       = appt.branch_id,
            appointment_id  = appt.id,
            line_items      = line_items,
            dispersed_by_id = None,   # system / self-service completion
        )

        if result["shortfalls"]:
            logger.warning(
                "deduct_consumables: appt %s dispersed with %d shortfall(s) — "
                "inventory needs reconciliation: %s",
                appt.id, len(result["shortfalls"]), result["shortfalls"],
            )
        return True
