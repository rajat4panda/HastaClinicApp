"""
ReferralService — S9-11.

Three public operations on the lifecycle:

  ensure_code(patient_id)
    → returns the patient's referral_code, minting one (unique, 6 char)
      if they don't have one yet. Idempotent.

  apply_referrer_code(patient_id, code)
    → on the new patient's first registration / first appointment.
      Resolves the code to a referrer, validates non-self-referral,
      creates a ReferralEvent in PENDING with credit_amount snapshotted.

  credit_on_appointment_completed(appointment_id)
    → hook fired when a referee's first ever appointment completes.
      Walks the ReferralEvent PENDING for that referee, flips it to
      CREDITED, mints the wallet credit.

Plus wallet ops:

  ensure_wallet(patient_id)
    → returns PatientWallet, creating it if missing. Idempotent.

  redeem_at_pos(patient_id, amount, invoice_id, performed_by)
    → debits the wallet (max = current balance). Used at POS.

Configuration:
  REFERRAL_CREDIT_AMOUNT_INR — env var, default ₹500 per successful referral.
"""
from __future__ import annotations

import logging
import random
import secrets
import string
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.patient import Patient
from app.db.models.referral import (
    PatientWallet,
    ReferralEvent,
    ReferralStatus,
    WalletLedger,
    WalletLedgerKind,
)

logger = logging.getLogger(__name__)


# ── Errors ─────────────────────────────────────────────────────────────────


class ReferralError(Exception):
    pass


class ReferralNotFound(ReferralError):
    pass


class InvalidReferral(ReferralError):
    """Self-referral, unknown code, already-referred patient, etc."""


class InsufficientWalletBalance(ReferralError):
    pass


# ── Constants ──────────────────────────────────────────────────────────────


# 6-character codes from 32-char alphabet → 32^6 = ~1 billion combos.
# We exclude visually ambiguous letters (0/O, 1/I/L) so codes can be
# read aloud or written on a card without confusion.
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE_LEN = 6
_CODE_MAX_ATTEMPTS = 8       # collision retry budget

# Cap loop attempts per call to avoid the (vanishingly small) case where
# Random.choice happens to keep colliding.
_DEFAULT_CREDIT_INR = Decimal("500")


def _generate_code() -> str:
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LEN))


def _credit_amount() -> Decimal:
    """Resolve REFERRAL_CREDIT_AMOUNT_INR from settings with a fallback."""
    raw = getattr(settings, "REFERRAL_CREDIT_AMOUNT_INR", None)
    if raw is None:
        return _DEFAULT_CREDIT_INR
    try:
        return Decimal(str(raw))
    except (ValueError, TypeError):
        return _DEFAULT_CREDIT_INR


# ── Service ────────────────────────────────────────────────────────────────


class ReferralService:
    """Stateless — pass AsyncSession to every method."""

    # ── Code minting ────────────────────────────────────────────────────

    async def ensure_code(
        self,
        session: AsyncSession,
        patient_id: UUID,
    ) -> str:
        """
        Return the patient's referral_code, minting one if needed.

        Idempotent: subsequent calls return the existing code.

        Race-safe: a unique index on patients.referral_code ensures
        only one successful insert. If we lose the race we re-read.
        """
        patient = await session.get(Patient, patient_id)
        if patient is None:
            raise ReferralNotFound(f"Patient {patient_id} not found")

        if patient.referral_code:
            return patient.referral_code

        # Generate + try to set, retrying on collisions
        for _ in range(_CODE_MAX_ATTEMPTS):
            candidate = _generate_code()
            try:
                patient.referral_code = candidate
                await session.flush()
                logger.info("Minted referral code %s for patient %s",
                            candidate, patient_id)
                return candidate
            except IntegrityError:
                # Unique violation — pick a new code and try again.
                # session.rollback the partial state.
                await session.rollback()
                # Re-fetch (the session is now clean)
                patient = await session.get(Patient, patient_id)
                if patient.referral_code:
                    # Someone else minted in the meantime
                    return patient.referral_code

        raise ReferralError(
            f"Failed to mint a unique code after {_CODE_MAX_ATTEMPTS} attempts"
        )

    # ── Wallet ──────────────────────────────────────────────────────────

    async def ensure_wallet(
        self,
        session: AsyncSession,
        patient_id: UUID,
    ) -> PatientWallet:
        """Return the patient's wallet, creating it if absent. Idempotent."""
        stmt = select(PatientWallet).where(
            PatientWallet.patient_id == patient_id,
        )
        wallet = (await session.execute(stmt)).scalar_one_or_none()
        if wallet:
            return wallet

        wallet = PatientWallet(
            patient_id      = patient_id,
            balance         = Decimal("0"),
            lifetime_credit = Decimal("0"),
        )
        session.add(wallet)
        try:
            await session.flush()
        except IntegrityError:
            # Race lost — re-read
            await session.rollback()
            wallet = (await session.execute(stmt)).scalar_one()
        return wallet

    # ── Apply referrer code on new patient ──────────────────────────────

    async def apply_referrer_code(
        self,
        session: AsyncSession,
        *,
        referee_id: UUID,
        code: str,
    ) -> ReferralEvent | None:
        """
        Called when a new patient is registered with a referred_by_code.

        Resolves the code to a referrer, validates:
          - Code exists
          - Not self-referral (referrer != referee)
          - Referee not already a referee in another event (unique constraint)

        Creates a PENDING ReferralEvent. Returns the event (or raises).
        """
        code = (code or "").strip().upper()
        if not code or len(code) != _CODE_LEN:
            raise InvalidReferral(f"Code must be exactly {_CODE_LEN} characters")

        # Look up referrer
        stmt = select(Patient).where(Patient.referral_code == code)
        referrer = (await session.execute(stmt)).scalar_one_or_none()
        if referrer is None:
            raise InvalidReferral(f"Unknown referral code: {code}")

        if referrer.id == referee_id:
            raise InvalidReferral("Self-referral not allowed")

        # Snapshot the credit amount at referral time (config could change)
        credit = _credit_amount()

        event = ReferralEvent(
            referrer_id   = referrer.id,
            referee_id    = referee_id,
            referrer_code = code,
            status        = ReferralStatus.PENDING,
            credit_amount = credit,
        )
        session.add(event)
        # Also stamp the patient's referred_by_code for backward
        # traceability (in case the event row is later edited).
        referee = await session.get(Patient, referee_id)
        if referee:
            referee.referred_by_code = code

        try:
            await session.flush()
        except IntegrityError as e:
            await session.rollback()
            raise InvalidReferral(
                "This patient has already been referred"
            ) from e

        logger.info(
            "Referral PENDING: referrer=%s referee=%s code=%s amount=₹%s",
            referrer.id, referee_id, code, credit,
        )
        return event

    # ── Credit on appointment completion ────────────────────────────────

    async def credit_on_appointment_completed(
        self,
        session: AsyncSession,
        *,
        appointment_id: UUID,
        patient_id: UUID,
    ) -> ReferralEvent | None:
        """
        Hook fired when a referee's appointment is marked COMPLETED.

        Idempotency rules:
          - If the referee has no PENDING ReferralEvent → no-op (returns None).
          - If they have one → flip to CREDITED, mint wallet credit.
          - If they already have a CREDITED event → no-op (returns existing).

        The hook is intentionally tolerant — appointment completion
        already does a dozen other things, and we don't want a referral
        credit error to roll back the entire appointment close.
        """
        # Find a PENDING event for this referee
        stmt = (
            select(ReferralEvent)
            .where(ReferralEvent.referee_id == patient_id)
        )
        event = (await session.execute(stmt)).scalar_one_or_none()

        if event is None:
            return None    # not a referee → nothing to do

        if event.status == ReferralStatus.CREDITED:
            return event   # already credited — idempotent replay

        if event.status == ReferralStatus.VOID:
            return event   # voided — don't resurrect

        # State is PENDING; we credit the referrer.
        wallet = await self.ensure_wallet(session, event.referrer_id)
        new_balance = (wallet.balance + event.credit_amount).quantize(
            Decimal("0.01")
        )
        ledger = WalletLedger(
            wallet_id         = wallet.id,
            kind              = WalletLedgerKind.CREDIT_REFERRAL,
            amount            = event.credit_amount,
            balance_after     = new_balance,
            referral_event_id = event.id,
            note              = f"Referral credit (referee appt completed)",
        )
        session.add(ledger)
        wallet.balance         = new_balance
        wallet.lifetime_credit = (wallet.lifetime_credit + event.credit_amount).quantize(
            Decimal("0.01")
        )

        event.status                 = ReferralStatus.CREDITED
        event.credited_at            = datetime.now(timezone.utc)
        event.trigger_appointment_id = appointment_id

        await session.flush()
        # Backfill the ledger link on the event (we needed ledger.id first)
        event.wallet_ledger_id = ledger.id
        await session.flush()

        logger.info(
            "Referral CREDITED: event=%s referrer=%s amount=₹%s new_balance=₹%s",
            event.id, event.referrer_id, event.credit_amount, new_balance,
        )
        return event

    # ── Wallet redemption at POS ────────────────────────────────────────

    async def redeem_at_pos(
        self,
        session: AsyncSession,
        *,
        patient_id: UUID,
        amount: Decimal,
        invoice_id: UUID | None = None,
        performed_by: UUID | None = None,
        note: str | None = None,
    ) -> WalletLedger:
        """
        Debit the patient's wallet by `amount`. Refuses if balance
        insufficient or amount non-positive.

        Returns the persisted WalletLedger row so the caller can link
        it to whatever business object triggered the redemption.
        """
        if amount <= 0:
            raise InvalidReferral("Amount must be positive")

        # Lock the wallet row to prevent concurrent debits going below zero.
        stmt = (
            select(PatientWallet)
            .where(PatientWallet.patient_id == patient_id)
            .with_for_update()
        )
        wallet = (await session.execute(stmt)).scalar_one_or_none()
        if wallet is None:
            raise ReferralNotFound(
                f"Wallet not found for patient {patient_id}"
            )
        if wallet.balance < amount:
            raise InsufficientWalletBalance(
                f"Wallet balance ₹{wallet.balance} < requested ₹{amount}"
            )

        new_balance = (wallet.balance - amount).quantize(Decimal("0.01"))
        ledger = WalletLedger(
            wallet_id     = wallet.id,
            kind          = WalletLedgerKind.DEBIT_REDEEM,
            amount        = amount,
            balance_after = new_balance,
            invoice_id    = invoice_id,
            performed_by  = performed_by,
            note          = note or "POS wallet redemption",
        )
        session.add(ledger)
        wallet.balance = new_balance
        await session.flush()
        return ledger

    # ── Reads ──────────────────────────────────────────────────────────

    async def get_wallet_with_ledger(
        self,
        session: AsyncSession,
        patient_id: UUID,
        limit: int = 25,
    ) -> tuple[PatientWallet | None, list[WalletLedger]]:
        """Return the wallet and the N most-recent ledger entries."""
        wallet_stmt = select(PatientWallet).where(
            PatientWallet.patient_id == patient_id,
        )
        wallet = (await session.execute(wallet_stmt)).scalar_one_or_none()
        if wallet is None:
            return None, []

        ledger_stmt = (
            select(WalletLedger)
            .where(WalletLedger.wallet_id == wallet.id)
            .order_by(WalletLedger.created_at.desc())
            .limit(limit)
        )
        ledger = list((await session.execute(ledger_stmt)).scalars().all())
        return wallet, ledger


referral_service = ReferralService()
