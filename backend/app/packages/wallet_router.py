"""
Wallet API Router — /api/v1/wallet  (Step 9)

GET    /wallet/patient/{patient_id}             Patient wallet summary
GET    /wallet/membership-tiers                 List membership tiers
POST   /wallet/membership-tiers                 Create tier
PATCH  /wallet/membership-tiers/{id}            Update tier
GET    /wallet/memberships                      List patient memberships
POST   /wallet/memberships                      Enrol patient in tier
PATCH  /wallet/memberships/{id}/cancel          Cancel membership
GET    /wallet/gift-cards                       List gift cards
POST   /wallet/gift-cards                       Issue gift card
GET    /wallet/gift-cards/{code}                Look up by code
POST   /wallet/gift-cards/{code}/redeem         Redeem amount
GET    /wallet/promo-codes                      List promo codes
POST   /wallet/promo-codes                      Create promo code
POST   /wallet/promo-codes/validate             Validate + calculate discount
PATCH  /wallet/promo-codes/{id}/deactivate      Deactivate code
"""
from __future__ import annotations

from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.user import User, UserRole
from app.packages.wallet_schemas import (
    GiftCardIssue, GiftCardRedeem, GiftCardResponse,
    MembershipTierCreate, MembershipTierResponse, MembershipTierUpdate,
    PatientMembershipCreate, PatientMembershipResponse,
    PatientWalletResponse, PromoCodeCreate, PromoCodeResponse,
    PromoCodeValidateRequest, PromoCodeValidateResponse,
)
from app.packages.wallet_service import WalletService

router = APIRouter(prefix="/wallet", tags=["Wallet"])

_ADMIN  = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR]
_ALL    = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.DOCTOR,
           UserRole.FRONT_DESK, UserRole.CASHIER]

SessionDep  = Annotated[AsyncSession, Depends(get_db)]
BranchIdDep = Annotated[UUID, Depends(get_branch_id)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _svc(session: SessionDep) -> WalletService:
    return WalletService(session)


# ── Patient wallet ─────────────────────────────────────────────────────────────

@router.get(
    "/patient/{patient_id}",
    response_model=PatientWalletResponse,
    dependencies=[Depends(require_roles(*_ALL))],
)
async def get_patient_wallet(
    patient_id: UUID,
    branch_id:  BranchIdDep,
    svc: WalletService = Depends(_svc),
) -> PatientWalletResponse:
    return await svc.get_patient_wallet(branch_id, patient_id)


# ── Membership tiers ───────────────────────────────────────────────────────────

@router.get(
    "/membership-tiers",
    response_model=list[MembershipTierResponse],
    dependencies=[Depends(require_roles(*_ALL))],
)
async def list_tiers(
    branch_id: BranchIdDep,
    svc: WalletService = Depends(_svc),
) -> list[MembershipTierResponse]:
    return await svc.list_tiers(branch_id)


@router.post(
    "/membership-tiers",
    response_model=MembershipTierResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*_ADMIN))],
)
async def create_tier(
    body: MembershipTierCreate,
    branch_id: BranchIdDep,
    svc: WalletService = Depends(_svc),
) -> MembershipTierResponse:
    return await svc.create_tier(branch_id, body)


@router.patch(
    "/membership-tiers/{tier_id}",
    response_model=MembershipTierResponse,
    dependencies=[Depends(require_roles(*_ADMIN))],
)
async def update_tier(
    tier_id:   UUID,
    body:      MembershipTierUpdate,
    branch_id: BranchIdDep,
    svc: WalletService = Depends(_svc),
) -> MembershipTierResponse:
    return await svc.update_tier(tier_id, branch_id, body)


# ── Patient memberships ────────────────────────────────────────────────────────

@router.get(
    "/memberships",
    response_model=list[PatientMembershipResponse],
    dependencies=[Depends(require_roles(*_ALL))],
)
async def list_memberships(
    branch_id:  BranchIdDep,
    patient_id: Optional[UUID] = Query(None),
    mem_status: Optional[str]  = Query(None, alias="status"),
    svc: WalletService = Depends(_svc),
) -> list[PatientMembershipResponse]:
    return await svc.list_memberships(branch_id, patient_id, mem_status)


@router.post(
    "/memberships",
    response_model=PatientMembershipResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*_ALL))],
)
async def enrol_membership(
    body:         PatientMembershipCreate,
    branch_id:    BranchIdDep,
    current_user: CurrentUser,
    svc: WalletService = Depends(_svc),
) -> PatientMembershipResponse:
    return await svc.enroll(branch_id, body, current_user.id)


@router.patch(
    "/memberships/{membership_id}/cancel",
    response_model=PatientMembershipResponse,
    dependencies=[Depends(require_roles(*_ADMIN))],
)
async def cancel_membership(
    membership_id: UUID,
    branch_id:     BranchIdDep,
    svc: WalletService = Depends(_svc),
) -> PatientMembershipResponse:
    return await svc.cancel_membership(membership_id, branch_id)


# ── Gift cards ─────────────────────────────────────────────────────────────────

@router.get(
    "/gift-cards",
    response_model=list[GiftCardResponse],
    dependencies=[Depends(require_roles(*_ALL))],
)
async def list_gift_cards(
    branch_id:  BranchIdDep,
    patient_id: Optional[UUID] = Query(None),
    svc: WalletService = Depends(_svc),
) -> list[GiftCardResponse]:
    return await svc.list_gift_cards(branch_id, patient_id)


@router.post(
    "/gift-cards",
    response_model=GiftCardResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*_ALL))],
)
async def issue_gift_card(
    body:         GiftCardIssue,
    branch_id:    BranchIdDep,
    current_user: CurrentUser,
    svc: WalletService = Depends(_svc),
) -> GiftCardResponse:
    return await svc.issue_gift_card(branch_id, body, current_user.id)


@router.get(
    "/gift-cards/{code}",
    response_model=GiftCardResponse,
    dependencies=[Depends(require_roles(*_ALL))],
)
async def get_gift_card(
    code:      str,
    branch_id: BranchIdDep,
    svc: WalletService = Depends(_svc),
) -> GiftCardResponse:
    return await svc.get_gift_card_by_code(branch_id, code)


@router.post(
    "/gift-cards/{code}/redeem",
    response_model=GiftCardResponse,
    dependencies=[Depends(require_roles(*_ALL))],
)
async def redeem_gift_card(
    code:      str,
    body:      GiftCardRedeem,
    branch_id: BranchIdDep,
    svc: WalletService = Depends(_svc),
) -> GiftCardResponse:
    return await svc.redeem_gift_card(branch_id, code, body)


# ── Promo codes ────────────────────────────────────────────────────────────────

@router.get(
    "/promo-codes",
    response_model=list[PromoCodeResponse],
    dependencies=[Depends(require_roles(*_ALL))],
)
async def list_promo_codes(
    branch_id: BranchIdDep,
    svc: WalletService = Depends(_svc),
) -> list[PromoCodeResponse]:
    return await svc.list_promo_codes(branch_id)


@router.post(
    "/promo-codes",
    response_model=PromoCodeResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*_ADMIN))],
)
async def create_promo_code(
    body:      PromoCodeCreate,
    branch_id: BranchIdDep,
    svc: WalletService = Depends(_svc),
) -> PromoCodeResponse:
    return await svc.create_promo_code(branch_id, body)


@router.post(
    "/promo-codes/validate",
    response_model=PromoCodeValidateResponse,
    dependencies=[Depends(require_roles(*_ALL))],
)
async def validate_promo(
    body:      PromoCodeValidateRequest,
    branch_id: BranchIdDep,
    svc: WalletService = Depends(_svc),
) -> PromoCodeValidateResponse:
    return await svc.validate_promo(branch_id, body)


@router.patch(
    "/promo-codes/{promo_id}/deactivate",
    response_model=PromoCodeResponse,
    dependencies=[Depends(require_roles(*_ADMIN))],
)
async def deactivate_promo(
    promo_id:  UUID,
    branch_id: BranchIdDep,
    svc: WalletService = Depends(_svc),
) -> PromoCodeResponse:
    return await svc.deactivate_promo(promo_id, branch_id)
