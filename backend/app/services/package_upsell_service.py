"""Package upsell service (P5-06).

Owns the audit-row creation for a package upsell. Pure DB work — the
WhatsApp send is a separate Celery task. Same shape as P5-03's
``NoShowFeeService``: synchronous row creation here, async comms call
elsewhere.

Idempotency
-----------
``record_touch`` honours the UNIQUE(patient_package_id) constraint.
A second event for the same package returns the existing row instead
of crashing on IntegrityError. The handler treats both outcomes
identically — log and skip the comms enqueue.

What this module does NOT do
----------------------------
- It does not send the WhatsApp / SMS. That's
  ``app/tasks/package_upsell_tasks.py``, which runs on the
  ``reminders`` queue.
- It does not commit the session — caller owns the unit of work.
- It does not decide the offer terms. The defaults
  (``DEFAULT_OFFER_CODE``, ``DEFAULT_OFFER_DISCOUNT_PCT``,
  ``DEFAULT_OFFER_VALIDITY_DAYS``) are imported from the model
  module so a future per-segment / per-branch campaign system can
  pass non-default values without touching this service.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.package_upsell_touch import (
    DEFAULT_OFFER_CODE,
    DEFAULT_OFFER_DISCOUNT_PCT,
    DEFAULT_OFFER_VALIDITY_DAYS,
    PackageUpsellTouch,
    UpsellDeliveryStatus,
)
from app.packages.threshold import percent_used

logger = logging.getLogger(__name__)


@dataclass
class UpsellTouchResult:
    touch_id:        UUID
    is_new:          bool                # False if idempotent return
    delivery_status: UpsellDeliveryStatus
    offer_code:      str
    sent_already:    bool                # True only on idempotent SENT row


class PackageUpsellService:
    """Owns the upsell-touch audit-row write.

    Construct per-handler-call with an open AsyncSession. Caller commits.
    """

    def __init__(self, session: AsyncSession):
        self._session = session

    async def record_touch(
        self,
        *,
        patient_package_id: UUID,
        patient_id:         UUID,
        branch_id:          UUID,
        package_id:         UUID,
        sessions_used:      int,
        sessions_total:     int,
        offer_code:         Optional[str]    = None,
        offer_discount_pct: Optional[Decimal] = None,
        offer_validity_days: Optional[int]   = None,
    ) -> UpsellTouchResult:
        """Create or return the upsell-touch row.

        Idempotent on patient_package_id: if a row already exists the
        existing one is returned with ``is_new=False`` and no changes
        are made. Caller should not enqueue the comms task in that
        case — the row's ``delivery_status`` reflects the outcome of
        the original send (PENDING / SENT / FAILED).
        """
        existing = await self._find_existing(patient_package_id)
        if existing is not None:
            logger.info(
                "package_upsell: existing touch for patient_package %s "
                "(is_new=False, status=%s)",
                patient_package_id, existing.delivery_status,
            )
            return self._to_result(existing, is_new=False)

        offer_code         = offer_code         or DEFAULT_OFFER_CODE
        offer_discount_pct = offer_discount_pct if offer_discount_pct is not None \
                                                else DEFAULT_OFFER_DISCOUNT_PCT
        offer_validity_days = offer_validity_days if offer_validity_days is not None \
                                                  else DEFAULT_OFFER_VALIDITY_DAYS
        offer_expires_at    = (
            datetime.now(timezone.utc) + timedelta(days=offer_validity_days)
        )

        row = PackageUpsellTouch(
            patient_package_id        = patient_package_id,
            patient_id                = patient_id,
            branch_id                 = branch_id,
            package_id                = package_id,
            offer_code                = offer_code,
            offer_discount_pct        = offer_discount_pct,
            offer_expires_at          = offer_expires_at,
            sessions_used_at_trigger  = sessions_used,
            sessions_total_at_trigger = sessions_total,
            percent_used_at_trigger   = percent_used(sessions_used, sessions_total),
            delivery_status           = UpsellDeliveryStatus.PENDING.value,
        )
        self._session.add(row)

        try:
            await self._session.flush()
        except IntegrityError:
            # Race: another worker inserted between our SELECT and INSERT.
            await self._session.rollback()
            existing = await self._find_existing(patient_package_id)
            if existing is None:
                # Race resolved with both losers — extremely unlikely;
                # propagate so the operator sees an explicit error.
                raise
            return self._to_result(existing, is_new=False)

        return self._to_result(row, is_new=True)

    async def mark_sent(
        self,
        *,
        touch_id:        UUID,
        delivery_channel: str,
    ) -> None:
        """Flip a PENDING row to SENT after the comms task succeeds."""
        from sqlalchemy import update

        await self._session.execute(
            update(PackageUpsellTouch)
            .where(PackageUpsellTouch.id == touch_id)
            .values(
                delivery_status  = UpsellDeliveryStatus.SENT.value,
                delivery_channel = delivery_channel,
                sent_at          = datetime.now(timezone.utc),
                delivery_error   = None,
            )
        )

    async def mark_failed(
        self,
        *,
        touch_id: UUID,
        error:    str,
    ) -> None:
        """Flip a PENDING row to FAILED with the gateway error."""
        from sqlalchemy import update

        await self._session.execute(
            update(PackageUpsellTouch)
            .where(PackageUpsellTouch.id == touch_id)
            .values(
                delivery_status = UpsellDeliveryStatus.FAILED.value,
                delivery_error  = (error or "")[:1000],
            )
        )

    # ── Internals ──────────────────────────────────────────────────────────

    async def _find_existing(
        self, patient_package_id: UUID,
    ) -> Optional[PackageUpsellTouch]:
        result = await self._session.execute(
            select(PackageUpsellTouch).where(
                PackageUpsellTouch.patient_package_id == patient_package_id,
            )
        )
        return result.scalars().first()

    @staticmethod
    def _to_result(row: PackageUpsellTouch, *, is_new: bool) -> UpsellTouchResult:
        status = UpsellDeliveryStatus(
            row.delivery_status.value
            if hasattr(row.delivery_status, "value") else row.delivery_status
        )
        return UpsellTouchResult(
            touch_id        = row.id,
            is_new          = is_new,
            delivery_status = status,
            offer_code      = row.offer_code,
            sent_already    = (status == UpsellDeliveryStatus.SENT),
        )
