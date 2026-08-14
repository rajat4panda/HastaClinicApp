"""No-show fee service (P5-03).

Resolves the deposit forfeiture policy and creates the forfeiture record.
Pure business logic — calls into the payment gateway are deferred to the
Celery refund task (``app/tasks/refund_tasks.py``) so this service stays
testable without a Razorpay double.

Policy resolution (today)
-------------------------
1. Caller may pass ``override_forfeit_pct`` (used by admin dashboards
   or special-case scripts). policy_source = OVERRIDE.
2. Else, the appointment's branch supplies ``deposit_forfeiture_pct``.
   policy_source = BRANCH.
3. Else, fall back to the platform-wide default of 50%.
   policy_source = BUILTIN.

Service-level overrides are *not* in scope for P5-03. The Appointment
table doesn't carry a service_id FK (only ``treatment_type`` text), so
there's no reliable join point. P5-03b will add the FK and extend the
chain with a SERVICE step. This is documented in the migration's
``policy_source`` ENUM comment.

Idempotency
-----------
``create_forfeiture`` honours the UNIQUE(appointment_id) constraint on
the table. If the no-show event is re-delivered (which P5-01's
at-least-once delivery guarantees can happen), a second call returns
the *existing* row instead of crashing on IntegrityError. The handler
treats both outcomes identically — log and move on.

What this module does NOT do
----------------------------
- It does not issue the actual refund. That's an async gateway call;
  it lives in ``app/tasks/refund_tasks.py`` and runs on the
  ``payments`` Celery queue.
- It does not send the rebook WhatsApp. That's the handler's job —
  see ``app/automation/no_show_fee.py``.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.appointment import Appointment
from app.db.models.appointment_deposit_forfeiture import (
    AppointmentDepositForfeiture,
    ForfeiturePolicySource,
    ForfeitureRefundStatus,
)
from app.db.models.branch import Branch
from app.db.models.payment_intent import (
    PaymentIntent,
    PaymentIntentPurpose,
    PaymentIntentStatus,
)

logger = logging.getLogger(__name__)


# Built-in fallback. Documented in the SRS / Phased Plan as the platform
# default when no branch-level policy is configured.
BUILTIN_FORFEIT_PCT = Decimal("50.00")

# Money quantization — INR rupees with 2 decimal places, banker-safe rounding.
_MONEY_Q = Decimal("0.01")


# ── Helpers ─────────────────────────────────────────────────────────────────

def _quant(amount: Decimal) -> Decimal:
    """Quantize to paise. Always ROUND_HALF_UP — accountants' default."""
    return amount.quantize(_MONEY_Q, rounding=ROUND_HALF_UP)


def split_deposit(
    deposit_amount: Decimal, forfeit_pct: Decimal,
) -> tuple[Decimal, Decimal]:
    """Compute (forfeited, refundable) given a deposit and a forfeit %.

    Money invariant: forfeited + refundable == deposit_amount, exactly.
    We compute one side and derive the other to avoid rounding drift.
    """
    if deposit_amount < 0 or forfeit_pct < 0 or forfeit_pct > 100:
        raise ValueError(
            f"Bad inputs: deposit_amount={deposit_amount}, "
            f"forfeit_pct={forfeit_pct}"
        )
    forfeited  = _quant(deposit_amount * forfeit_pct / Decimal("100"))
    # Derive refundable from the rounded forfeited so the sum reconciles
    # exactly to the deposit. Computing both sides independently and
    # rounding can produce a 1-paisa drift on certain ratios.
    refundable = _quant(deposit_amount - forfeited)
    return forfeited, refundable


# ── Result type ────────────────────────────────────────────────────────────

@dataclass
class NoShowDecision:
    """Decision returned by ``process_no_show``.

    Carries enough information for the handler to log structurally and
    enqueue downstream work (refund task, WhatsApp send) without having
    to re-query the DB.
    """
    forfeiture_id:   UUID
    is_new:          bool          # False if idempotent return
    deposit_paid:    bool
    deposit_amount:  Decimal
    forfeited_amount: Decimal
    refundable_amount: Decimal
    forfeit_pct_applied: Decimal
    policy_source:   ForfeiturePolicySource
    refund_status:   ForfeitureRefundStatus
    payment_intent_id: Optional[UUID]


# ── Service ────────────────────────────────────────────────────────────────

class NoShowFeeService:
    """Owns the no-show forfeiture decision.

    Construct per-request with an open AsyncSession. The service never
    commits — the caller (handler / API endpoint) owns the unit of work
    and decides when to commit.
    """

    def __init__(self, session: AsyncSession):
        self._session = session

    # ── Policy resolution ─────────────────────────────────────────────────

    async def resolve_forfeit_pct(
        self, branch: Branch, override: Optional[Decimal] = None,
    ) -> tuple[Decimal, ForfeiturePolicySource]:
        """Pick the forfeit_pct and record its provenance.

        See module docstring for the resolution chain. Returned
        percentage is in the range [0, 100].
        """
        if override is not None:
            if override < 0 or override > 100:
                raise ValueError(f"Override forfeit_pct out of range: {override}")
            return override, ForfeiturePolicySource.OVERRIDE

        branch_pct = getattr(branch, "deposit_forfeiture_pct", None)
        if branch_pct is not None:
            return Decimal(str(branch_pct)), ForfeiturePolicySource.BRANCH

        return BUILTIN_FORFEIT_PCT, ForfeiturePolicySource.BUILTIN

    # ── PaymentIntent lookup ──────────────────────────────────────────────

    async def find_captured_deposit_intent(
        self, appointment_id: UUID,
    ) -> Optional[PaymentIntent]:
        """Find the CAPTURED deposit PaymentIntent for an appointment.

        Returns None when:
        - no deposit was required (no PaymentIntent created), or
        - the deposit was created but never captured (FAILED / PENDING).

        Either way, no money was taken, so no forfeiture is meaningful.
        """
        result = await self._session.execute(
            select(PaymentIntent).where(
                PaymentIntent.appointment_id == appointment_id,
                PaymentIntent.purpose        == PaymentIntentPurpose.APPOINTMENT_DEPOSIT,
                PaymentIntent.status         == PaymentIntentStatus.CAPTURED,
            )
            # If there are multiple (shouldn't happen — one deposit per
            # appointment — but a manual operator action could create one),
            # prefer the latest by created_at.
            .order_by(PaymentIntent.created_at.desc())
            .limit(1)
        )
        return result.scalars().first()

    # ── Top-level entry point ─────────────────────────────────────────────

    async def process_no_show(
        self,
        appointment_id: UUID,
        *,
        override_forfeit_pct: Optional[Decimal] = None,
    ) -> NoShowDecision:
        """Create or return the forfeiture decision for a no-show.

        Idempotent on appointment_id: if a forfeiture already exists,
        the existing row is returned with ``is_new=False`` and no
        changes are made. The handler may safely call this multiple
        times; the database UNIQUE constraint backs the guarantee.
        """
        appt = await self._load_appointment(appointment_id)

        # Branch needed for both money invariants and the resolution chain.
        branch = await self._session.get(Branch, appt.branch_id)
        if branch is None:
            # Should be unreachable — appointments cascade-delete with branch.
            raise RuntimeError(
                f"Branch {appt.branch_id} for appointment {appointment_id} "
                "does not exist"
            )

        # Existing forfeiture? Idempotent return.
        existing = await self._find_existing(appointment_id)
        if existing is not None:
            logger.info(
                "no_show_fee: existing forfeiture for appointment %s "
                "(is_new=False)", appointment_id,
            )
            return self._to_decision(existing, is_new=False)

        # Resolve policy.
        forfeit_pct, source = await self.resolve_forfeit_pct(
            branch, override=override_forfeit_pct,
        )

        # Find captured deposit (if any).
        intent      = await self.find_captured_deposit_intent(appointment_id)
        deposit_amt = Decimal(str(intent.amount)) if intent is not None else Decimal("0.00")

        # No deposit captured ⇒ forfeiture row still created (audit trail
        # — "we considered the no-show, decided no money to forfeit").
        # Money split is (0, 0); refund_status = NOT_REQUIRED.
        if deposit_amt == 0:
            return await self._insert(
                appt              = appt,
                payment_intent    = None,
                deposit_amount    = Decimal("0.00"),
                forfeit_pct       = forfeit_pct,
                policy_source     = source,
                forfeited_amount  = Decimal("0.00"),
                refundable_amount = Decimal("0.00"),
                refund_status     = ForfeitureRefundStatus.NOT_REQUIRED,
            )

        # Deposit captured ⇒ split money + refund pipeline.
        forfeited, refundable = split_deposit(deposit_amt, forfeit_pct)
        refund_status = (
            ForfeitureRefundStatus.NOT_REQUIRED
            if refundable == 0
            else ForfeitureRefundStatus.PENDING
        )

        return await self._insert(
            appt              = appt,
            payment_intent    = intent,
            deposit_amount    = deposit_amt,
            forfeit_pct       = forfeit_pct,
            policy_source     = source,
            forfeited_amount  = forfeited,
            refundable_amount = refundable,
            refund_status     = refund_status,
        )

    # ── Internals ─────────────────────────────────────────────────────────

    async def _load_appointment(self, appointment_id: UUID) -> Appointment:
        appt = await self._session.get(Appointment, appointment_id)
        if appt is None:
            raise ValueError(f"Appointment {appointment_id} not found")
        return appt

    async def _find_existing(
        self, appointment_id: UUID,
    ) -> Optional[AppointmentDepositForfeiture]:
        result = await self._session.execute(
            select(AppointmentDepositForfeiture).where(
                AppointmentDepositForfeiture.appointment_id == appointment_id,
            )
        )
        return result.scalars().first()

    async def _insert(
        self,
        *,
        appt:              Appointment,
        payment_intent:    Optional[PaymentIntent],
        deposit_amount:    Decimal,
        forfeit_pct:       Decimal,
        policy_source:     ForfeiturePolicySource,
        forfeited_amount:  Decimal,
        refundable_amount: Decimal,
        refund_status:     ForfeitureRefundStatus,
    ) -> NoShowDecision:
        row = AppointmentDepositForfeiture(
            appointment_id      = appt.id,
            payment_intent_id   = payment_intent.id if payment_intent else None,
            branch_id           = appt.branch_id,
            patient_id          = appt.patient_id,
            forfeit_pct_applied = forfeit_pct,
            policy_source       = policy_source.value,
            deposit_amount      = deposit_amount,
            forfeited_amount    = forfeited_amount,
            refundable_amount   = refundable_amount,
            refund_status       = refund_status,
        )
        self._session.add(row)

        try:
            await self._session.flush()
        except IntegrityError:
            # UNIQUE(appointment_id) violation — another worker raced us
            # and got there first. Roll back the insert and re-fetch the
            # winner. Idempotent return.
            await self._session.rollback()
            existing = await self._find_existing(appt.id)
            if existing is None:
                # Race that resolved with the other side losing too —
                # very unlikely, but propagate so caller knows.
                raise
            return self._to_decision(existing, is_new=False)

        return self._to_decision(row, is_new=True)

    @staticmethod
    def _to_decision(
        row: AppointmentDepositForfeiture, *, is_new: bool,
    ) -> NoShowDecision:
        return NoShowDecision(
            forfeiture_id      = row.id,
            is_new             = is_new,
            deposit_paid       = row.deposit_amount > 0,
            deposit_amount     = Decimal(str(row.deposit_amount)),
            forfeited_amount   = Decimal(str(row.forfeited_amount)),
            refundable_amount  = Decimal(str(row.refundable_amount)),
            forfeit_pct_applied = Decimal(str(row.forfeit_pct_applied)),
            policy_source      = ForfeiturePolicySource(row.policy_source),
            refund_status      = ForfeitureRefundStatus(
                row.refund_status.value
                if hasattr(row.refund_status, "value") else row.refund_status
            ),
            payment_intent_id  = row.payment_intent_id,
        )
