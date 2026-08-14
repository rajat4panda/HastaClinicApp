"""
Referral + wallet API — S9-11.

Endpoints:

  GET    /api/v1/patients/{patient_id}/referral-code
      → ensure_code() — mints if missing, returns code. Idempotent.

  POST   /api/v1/patients/{patient_id}/apply-referrer
      → Apply an inbound referrer code to a newly registered patient.
        Creates a PENDING ReferralEvent.

  GET    /api/v1/patients/{patient_id}/wallet
      → Current balance + lifetime credit + recent ledger entries.

  POST   /api/v1/patients/{patient_id}/wallet/redeem
      → POS staff debits the wallet by N rupees (against an invoice).

  POST   /api/v1/admin/wallets/{patient_id}/credit
      → Manual credit grant (e.g. service-recovery gestures).
        Super-admin only; logged to ledger as CREDIT_MANUAL.

Permissions:
  - Read referral code / wallet: staff who can see patients
  - Apply referrer code: same set (receptionist usually does this)
  - Redeem: receptionist + branch manager + super admin (cashier roles)
  - Manual credit: super admin only

The CREDITED transition is fired by the appointment-completed hook,
NOT by an HTTP endpoint. See app/services/appointment_service.py
or wherever completion happens.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.db.models.referral import WalletLedger, WalletLedgerKind
from app.services.referral_service import (
    InsufficientWalletBalance,
    InvalidReferral,
    ReferralNotFound,
    referral_service,
)


router = APIRouter(prefix="/patients", tags=["Referrals & Wallet"])
admin_router = APIRouter(prefix="/admin/wallets", tags=["Admin — Wallets"])


# ── Schemas ────────────────────────────────────────────────────────────────


class ReferralCodeOut(BaseModel):
    patient_id:    UUID
    referral_code: str


class ApplyReferrerIn(BaseModel):
    code: str = Field(..., min_length=6, max_length=6)


class ApplyReferrerOut(BaseModel):
    event_id:     UUID
    referrer_id:  UUID
    referee_id:   UUID
    status:       str
    credit_amount: Decimal


class WalletLedgerEntryOut(BaseModel):
    id:            UUID
    kind:          str
    amount:        Decimal
    balance_after: Decimal
    note:          str | None
    invoice_id:    UUID | None
    created_at:    datetime


class WalletOut(BaseModel):
    patient_id:      UUID
    balance:         Decimal
    lifetime_credit: Decimal
    recent_entries:  list[WalletLedgerEntryOut]


class RedeemWalletIn(BaseModel):
    amount:     Decimal = Field(..., gt=0)
    invoice_id: UUID | None = None
    note:       str | None = None


class RedeemWalletOut(BaseModel):
    ledger_id:     UUID
    amount:        Decimal
    balance_after: Decimal


class ManualCreditIn(BaseModel):
    amount: Decimal = Field(..., gt=0, le=Decimal("100000"))
    note:   str = Field(..., min_length=3, max_length=500)


# ── Helpers ────────────────────────────────────────────────────────────────


def _ledger_to_out(le: WalletLedger) -> WalletLedgerEntryOut:
    return WalletLedgerEntryOut(
        id            = le.id,
        kind          = le.kind.value if hasattr(le.kind, "value") else le.kind,
        amount        = le.amount,
        balance_after = le.balance_after,
        note          = le.note,
        invoice_id    = le.invoice_id,
        created_at    = le.created_at,
    )


# ── Referral code ──────────────────────────────────────────────────────────


@router.get(
    "/{patient_id}/referral-code",
    response_model=ReferralCodeOut,
)
async def get_referral_code(
    patient_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_roles(
        "SUPER_ADMIN", "BRANCH_MANAGER", "RECEPTIONIST", "DOCTOR",
    )),
):
    """
    Return the patient's referral_code. Mints one lazily if absent.
    Idempotent — same patient always sees the same code.
    """
    try:
        code = await referral_service.ensure_code(db, patient_id)
    except ReferralNotFound:
        raise HTTPException(status_code=404, detail="Patient not found")
    await db.commit()
    return ReferralCodeOut(patient_id=patient_id, referral_code=code)


# ── Apply referrer (new patient onboarding) ────────────────────────────────


@router.post(
    "/{patient_id}/apply-referrer",
    response_model=ApplyReferrerOut,
    status_code=status.HTTP_201_CREATED,
)
async def apply_referrer_code(
    patient_id: UUID,
    body: ApplyReferrerIn,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_roles(
        "SUPER_ADMIN", "BRANCH_MANAGER", "RECEPTIONIST",
    )),
):
    """
    Attach an inbound referrer code to this patient. Used during
    front-desk registration when the patient says "my friend Aarti
    sent me".

    Validation in the service layer:
      - Code must exist
      - Self-referral blocked
      - One referee → one referrer (anti-fraud unique constraint)
    """
    try:
        event = await referral_service.apply_referrer_code(
            db, referee_id=patient_id, code=body.code,
        )
    except InvalidReferral as e:
        raise HTTPException(status_code=400, detail=str(e))

    if event is None:
        raise HTTPException(status_code=400, detail="Referral could not be applied")

    await db.commit()
    return ApplyReferrerOut(
        event_id      = event.id,
        referrer_id   = event.referrer_id,
        referee_id    = event.referee_id,
        status        = event.status.value if hasattr(event.status, "value") else event.status,
        credit_amount = event.credit_amount,
    )


# ── Wallet read ────────────────────────────────────────────────────────────


@router.get(
    "/{patient_id}/wallet",
    response_model=WalletOut,
)
async def get_patient_wallet(
    patient_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_roles(
        "SUPER_ADMIN", "BRANCH_MANAGER", "RECEPTIONIST", "DOCTOR",
    )),
):
    """Wallet + recent 25 ledger entries. Returns zeros if no wallet yet."""
    wallet, entries = await referral_service.get_wallet_with_ledger(
        db, patient_id, limit=25,
    )
    if wallet is None:
        return WalletOut(
            patient_id      = patient_id,
            balance         = Decimal("0"),
            lifetime_credit = Decimal("0"),
            recent_entries  = [],
        )
    return WalletOut(
        patient_id      = patient_id,
        balance         = wallet.balance,
        lifetime_credit = wallet.lifetime_credit,
        recent_entries  = [_ledger_to_out(e) for e in entries],
    )


# ── Wallet redeem at POS ───────────────────────────────────────────────────


@router.post(
    "/{patient_id}/wallet/redeem",
    response_model=RedeemWalletOut,
    status_code=status.HTTP_201_CREATED,
)
async def redeem_wallet(
    patient_id: UUID,
    body: RedeemWalletIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_roles(
        "SUPER_ADMIN", "BRANCH_MANAGER", "RECEPTIONIST",
    )),
):
    """
    Debit `amount` from the patient's wallet against an invoice.

    Use cases:
      - Cashier wants to apply ₹500 of wallet credit to a ₹2500 invoice.
        invoice_id = the open invoice; amount = ₹500.
      - Walk-up "use my credit for today's appointment" — invoice may
        not exist yet; that's fine, invoice_id stays null.

    Refuses with 409 if balance insufficient.
    """
    try:
        ledger = await referral_service.redeem_at_pos(
            db,
            patient_id   = patient_id,
            amount       = body.amount,
            invoice_id   = body.invoice_id,
            performed_by = user.id,
            note         = body.note,
        )
    except ReferralNotFound:
        raise HTTPException(status_code=404, detail="No wallet for this patient")
    except InsufficientWalletBalance as e:
        raise HTTPException(status_code=409, detail=str(e))
    except InvalidReferral as e:
        raise HTTPException(status_code=400, detail=str(e))

    await db.commit()
    return RedeemWalletOut(
        ledger_id     = ledger.id,
        amount        = ledger.amount,
        balance_after = ledger.balance_after,
    )


# ── Manual credit (admin only) ─────────────────────────────────────────────


@admin_router.post(
    "/{patient_id}/credit",
    response_model=WalletLedgerEntryOut,
    status_code=status.HTTP_201_CREATED,
)
async def manual_credit_wallet(
    patient_id: UUID,
    body: ManualCreditIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_roles("SUPER_ADMIN")),
):
    """
    Manually credit a patient's wallet — e.g. service-recovery gesture
    after a complaint. Logged in the ledger as CREDIT_MANUAL with the
    note required (no anonymous credits).
    """
    wallet = await referral_service.ensure_wallet(db, patient_id)
    new_balance = (wallet.balance + body.amount).quantize(Decimal("0.01"))
    ledger = WalletLedger(
        wallet_id     = wallet.id,
        kind          = WalletLedgerKind.CREDIT_MANUAL,
        amount        = body.amount,
        balance_after = new_balance,
        note          = body.note,
        performed_by  = user.id,
    )
    db.add(ledger)
    wallet.balance         = new_balance
    wallet.lifetime_credit = (wallet.lifetime_credit + body.amount).quantize(
        Decimal("0.01")
    )
    await db.commit()
    return _ledger_to_out(ledger)
