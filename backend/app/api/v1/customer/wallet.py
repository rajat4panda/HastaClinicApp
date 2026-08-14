"""Customer Wallet API — P5-07.

Mounted under /api/v1/customer/wallet.

Endpoints:
  GET /              → Aggregated wallet across all linked patient records.

Why this is a thin wrapper, not a re-implementation
---------------------------------------------------
The staff-side ``WalletService.get_patient_wallet`` already does the
heavy lifting per (branch_id, patient_id). The customer view is the
same data, aggregated across every patient_id the customer is linked
to (P1-07's cross-branch model: a customer may have a Patient row in
each branch they've visited).

Aggregation strategy
--------------------
Loop, not a single big query. Two reasons:

1. **Reuse the existing service.** Re-implementing the package +
   membership + gift-card SELECTs in a customer-shaped query
   duplicates code and bugs. Calling the service per (branch,
   patient) pair lets us inherit every fix and every future
   addition (e.g. promo-code visibility) for free.

2. **N is bounded and small.** A typical customer has 1–3 linked
   patients (one branch they regularly attend, maybe a second from a
   travel visit). Even a power-user with 5 branches issues 5
   sequential service calls in well under a second.

If profiling later shows this is hot — say, a 50-branch franchisee
with cross-network customers — the service can grow a batch method
that takes a list of (branch, patient) pairs. Not pre-optimising.

Empty-wallet contract
---------------------
A customer with no linked patients (a brand-new signup who hasn't
booked yet) gets an empty WalletResponse — packages: [],
active_membership: null, gift_cards: [], total_gift_balance: 0. The
frontend renders an EmptyState. We don't 404 on "no wallet" because
that's not an error condition — the customer just hasn't transacted
yet.
"""
from __future__ import annotations

from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.customer.deps import get_current_customer
from app.core.database import get_db
from app.db.models.customer import Customer
from app.db.models.customer_patient import CustomerPatient
from app.db.models.patient import Patient
from app.packages.wallet_schemas import (
    PatientWalletResponse,
    WalletGiftCardItem,
    WalletMembershipItem,
    WalletPackageItem,
)
from app.packages.wallet_service import WalletService


router = APIRouter(prefix="/wallet", tags=["Customer — Wallet"])


# ── Response shape ──────────────────────────────────────────────────────────
# Reuses the existing wallet schemas; wraps them in a customer-flavoured
# envelope that is explicit about being aggregated.

class CustomerWalletResponse(BaseModel):
    """Aggregated wallet across all branches the customer has linked patients in.

    The shape is identical to the staff ``PatientWalletResponse`` modulo
    two additions:

    * ``branches_searched``: how many (branch, patient) pairs were
      aggregated. Useful for the frontend to show "across 2 locations"
      when relevant. 0 when the customer has no patient links.
    * The lists are merged across branches; ordering is by the same
      keys the staff service uses (packages by expiry_date asc;
      gift_cards by expiry_date asc with NULLs last).
    """
    customer_id:        str
    branches_searched:  int
    packages:           List[WalletPackageItem]      = Field(default_factory=list)
    active_membership:  Optional[WalletMembershipItem] = None
    gift_cards:         List[WalletGiftCardItem]     = Field(default_factory=list)
    total_gift_balance: Decimal                      = Decimal("0")


# ── Helpers ─────────────────────────────────────────────────────────────────

async def _get_linked_patient_branch_pairs(
    db: AsyncSession, customer: Customer,
) -> list[tuple]:
    """Return (branch_id, patient_id) tuples for every patient the customer is linked to.

    A customer may have multiple patient records — one per branch they've
    visited. The wallet aggregates over every pair. We pull branch_id off
    each Patient because the wallet service is branch-scoped.
    """
    result = await db.execute(
        select(CustomerPatient.patient_id, Patient.branch_id)
        .join(Patient, Patient.id == CustomerPatient.patient_id)
        .where(CustomerPatient.customer_id == customer.id)
    )
    # rows are (patient_id, branch_id) — flip to (branch_id, patient_id)
    # to match the wallet service signature.
    return [(row.branch_id, row.patient_id) for row in result.all()]


# ── Endpoints ───────────────────────────────────────────────────────────────

@router.get(
    "",
    response_model=CustomerWalletResponse,
    summary="Get the current customer's wallet",
)
async def get_my_wallet(
    db:       AsyncSession = Depends(get_db),
    customer: Customer     = Depends(get_current_customer),
) -> CustomerWalletResponse:
    """Aggregated wallet for the authenticated customer.

    Sums across every patient_id the customer is linked to, in case the
    customer has visited multiple branches.
    """
    pairs = await _get_linked_patient_branch_pairs(db, customer)

    if not pairs:
        # Brand-new customer, no transactions yet. Return an empty
        # wallet rather than 404 — it's not an error.
        return CustomerWalletResponse(
            customer_id       = str(customer.id),
            branches_searched = 0,
        )

    service = WalletService(db)

    all_packages:    list[WalletPackageItem]  = []
    all_gift_cards:  list[WalletGiftCardItem] = []
    best_membership: Optional[WalletMembershipItem] = None
    total_gift = Decimal("0")

    for branch_id, patient_id in pairs:
        wallet: PatientWalletResponse = await service.get_patient_wallet(
            branch_id=branch_id, patient_id=patient_id,
        )
        all_packages.extend(wallet.packages)
        all_gift_cards.extend(wallet.gift_cards)
        total_gift += wallet.total_gift_balance

        # The customer "has" at most one active membership in the UI
        # contract — we surface the latest-ending one if multiple
        # branches each have one. (Rare; usually a customer has at
        # most one membership.)
        candidate = wallet.active_membership
        if candidate is not None:
            if best_membership is None or candidate.end_date > best_membership.end_date:
                best_membership = candidate

    # Re-sort the merged lists so the caller doesn't see a
    # branch-by-branch ordering artifact.
    all_packages.sort(key=lambda p: p.expiry_date)
    all_gift_cards.sort(
        key=lambda g: (g.expiry_date is None, g.expiry_date),
    )

    return CustomerWalletResponse(
        customer_id        = str(customer.id),
        branches_searched  = len(pairs),
        packages           = all_packages,
        active_membership  = best_membership,
        gift_cards         = all_gift_cards,
        total_gift_balance = total_gift,
    )
