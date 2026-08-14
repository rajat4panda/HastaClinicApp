"""
Customer-side S9 wallet endpoint — S10-07.

The S9 wallet (PatientWallet / WalletLedger / referral_code) lives at
/api/v1/patients/{id}/wallet and /api/v1/patients/{id}/referral-code
on the staff side — those take patient_id in the path.

For the customer-app, we expose:
  GET /api/v1/customer/s9-wallet
    → balance, lifetime credit, recent ledger, referral_code
    → aggregated across every patient_id the customer is linked to

Why a separate endpoint, not a thin wrapper around the staff endpoints:

  - The customer doesn't know their own patient_id (and shouldn't need to)
  - A customer may have multiple patient records across branches; this
    endpoint sums their balances and picks the most-recently-active
    referral code (or mints one on first call)
  - The staff endpoint uses `require_roles(...)` which would block customer
    JWTs — we need the customer auth path

The wallet ledger entries are scoped to whichever patient produced them.
We surface the most recent 25 across all linked patients, sorted newest
first — this matches the staff view's contract.
"""
from __future__ import annotations

import logging
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.customer.deps import get_current_customer
from app.core.database import get_db
from app.db.models.customer import Customer
from app.db.models.customer_patient import CustomerPatient
from app.db.models.patient import Patient
from app.db.models.referral import PatientWallet, WalletLedger
from app.services.referral_service import referral_service


logger = logging.getLogger(__name__)


router = APIRouter(tags=["Customer — S9 Wallet"])


# ── Schemas (mirror staff-side WalletOut + ReferralCodeOut) ────────────────


class CustomerLedgerEntry(BaseModel):
    id:            UUID
    kind:          str
    amount:        Decimal
    balance_after: Decimal
    note:          str | None
    created_at:    str  # ISO


class CustomerS9WalletOut(BaseModel):
    balance:         Decimal
    lifetime_credit: Decimal
    referral_code:   str | None
    recent_entries:  list[CustomerLedgerEntry]
    # How many patient records contributed to this aggregate. UI
    # may surface this as "across N visits" for transparency.
    linked_patients: int


# ── Helpers ────────────────────────────────────────────────────────────────


async def _linked_patient_ids(db: AsyncSession, customer: Customer) -> list[UUID]:
    """Patient ids this customer is linked to (one per branch typically)."""
    result = await db.execute(
        select(CustomerPatient.patient_id)
        .where(CustomerPatient.customer_id == customer.id)
    )
    return [row[0] for row in result.all()]


# ── Endpoint ───────────────────────────────────────────────────────────────


@router.get(
    "/s9-wallet",
    response_model=CustomerS9WalletOut,
    summary="Customer's S9 wallet — balance + referral code",
)
async def get_my_s9_wallet(
    db:       AsyncSession = Depends(get_db),
    customer: Customer     = Depends(get_current_customer),
) -> CustomerS9WalletOut:
    """
    Aggregate the customer's S9 wallet credit + referral code across
    every patient record they're linked to.

    Empty case: brand-new customer with no patient records. Returns
    zeros and a null referral code — they'll mint one on first use.
    """
    patient_ids = await _linked_patient_ids(db, customer)

    if not patient_ids:
        return CustomerS9WalletOut(
            balance         = Decimal("0"),
            lifetime_credit = Decimal("0"),
            referral_code   = None,
            recent_entries  = [],
            linked_patients = 0,
        )

    # Sum across wallets + collect ledger entries
    total_balance  = Decimal("0")
    total_lifetime = Decimal("0")
    all_entries:   list[WalletLedger] = []
    referral_code: str | None = None

    for pid in patient_ids:
        # Mint code on the first patient who has one or none
        if referral_code is None:
            try:
                code = await referral_service.ensure_code(db, pid)
                referral_code = code
            except Exception as e:
                # Not fatal — log and continue. Worst case: customer
                # sees null code; staff can mint via staff endpoint.
                logger.warning(
                    "ensure_code failed for patient %s: %s", pid, e,
                )

        # Fetch the wallet + last 25 ledger entries
        wallet, entries = await referral_service.get_wallet_with_ledger(
            db, pid, limit=25,
        )
        if wallet is not None:
            total_balance  += wallet.balance
            total_lifetime += wallet.lifetime_credit
        all_entries.extend(entries)

    await db.commit()  # ensure_code may have minted a code

    # Sort all collected ledger entries by created_at desc, take top 25
    all_entries.sort(key=lambda e: e.created_at, reverse=True)
    top = all_entries[:25]

    return CustomerS9WalletOut(
        balance         = total_balance,
        lifetime_credit = total_lifetime,
        referral_code   = referral_code,
        recent_entries  = [
            CustomerLedgerEntry(
                id            = e.id,
                kind          = e.kind.value if hasattr(e.kind, "value") else e.kind,
                amount        = e.amount,
                balance_after = e.balance_after,
                note          = e.note,
                created_at    = e.created_at.isoformat() if e.created_at else "",
            )
            for e in top
        ],
        linked_patients = len(patient_ids),
    )
