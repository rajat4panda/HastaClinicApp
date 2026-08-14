"""
WalletService — memberships, gift cards, promo codes, patient wallet — Step 9.
"""
from __future__ import annotations

import datetime
import secrets
import string
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.package import PatientPackage, PackageStatus
from app.db.models.patient import Patient
from app.db.models.wallet import (
    GiftCard, GiftCardTransaction, MembershipTier,
    PatientMembership, PromoCode,
)
from app.packages.wallet_schemas import (
    GiftCardIssue, GiftCardRedeem, GiftCardResponse,
    GiftCardTransactionResponse, MembershipTierCreate,
    MembershipTierResponse, MembershipTierUpdate,
    PatientMembershipCreate, PatientMembershipResponse,
    PatientWalletResponse, PromoCodeCreate,
    PromoCodeResponse, PromoCodeValidateRequest,
    PromoCodeValidateResponse, WalletGiftCardItem,
    WalletMembershipItem, WalletPackageItem,
)


def _gift_card_code() -> str:
    """Generate a human-readable 12-char uppercase code like GC-A3X9-K7MQ."""
    chars = string.ascii_uppercase + string.digits
    raw = "".join(secrets.choice(chars) for _ in range(12))
    return f"GC-{raw[:4]}-{raw[4:8]}-{raw[8:]}"


class WalletService:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    # ── Membership tiers ──────────────────────────────────────────────────────

    async def list_tiers(self, branch_id: UUID) -> list[MembershipTierResponse]:
        result = await self._s.execute(
            select(MembershipTier)
            .where(MembershipTier.branch_id == branch_id)
            .order_by(MembershipTier.price)
        )
        return [self._tier_resp(t) for t in result.scalars().all()]

    async def create_tier(self, branch_id: UUID, data: MembershipTierCreate) -> MembershipTierResponse:
        tier = MembershipTier(
            branch_id=branch_id,
            name=data.name.strip(),
            description=data.description,
            billing_cycle=data.billing_cycle,
            price=data.price,
            gst_rate=data.gst_rate,
            discount_pct=data.discount_pct,
            free_consultations=data.free_consultations,
            perks_json=data.perks,
            is_active=data.is_active,
        )
        self._s.add(tier)
        await self._s.flush()
        await self._s.commit()
        return self._tier_resp(tier)

    async def update_tier(
        self, tier_id: UUID, branch_id: UUID, data: MembershipTierUpdate
    ) -> MembershipTierResponse:
        tier = await self._get_tier(tier_id, branch_id)
        updates = data.model_dump(exclude_none=True)
        if "perks" in updates:
            tier.perks_json = updates.pop("perks")
        for k, v in updates.items():
            setattr(tier, k, v)
        await self._s.flush()
        await self._s.commit()
        return self._tier_resp(tier)

    # ── Patient memberships ───────────────────────────────────────────────────

    async def list_memberships(
        self, branch_id: UUID, patient_id: Optional[UUID] = None,
        status: Optional[str] = None,
    ) -> list[PatientMembershipResponse]:
        stmt = (
            select(PatientMembership)
            .options(
                selectinload(PatientMembership.patient),
                selectinload(PatientMembership.tier),
            )
            .where(PatientMembership.branch_id == branch_id)
        )
        if patient_id:
            stmt = stmt.where(PatientMembership.patient_id == patient_id)
        if status:
            stmt = stmt.where(PatientMembership.status == status)
        result = await self._s.execute(stmt.order_by(PatientMembership.created_at.desc()))
        rows = result.scalars().all()
        today = datetime.date.today()
        for row in rows:
            if row.status == "ACTIVE" and row.end_date < today:
                row.status = "EXPIRED"
        await self._s.flush()
        return [self._membership_resp(m) for m in rows]

    async def enroll(
        self, branch_id: UUID, data: PatientMembershipCreate, current_user_id: UUID
    ) -> PatientMembershipResponse:
        # Validate patient
        p = await self._s.get(Patient, data.patient_id)
        if not p:
            raise HTTPException(status_code=404, detail="Patient not found")

        # Validate tier
        tier = await self._get_tier(data.tier_id, branch_id)

        # Check no overlapping active membership
        existing = await self._s.execute(
            select(PatientMembership).where(
                PatientMembership.patient_id == data.patient_id,
                PatientMembership.branch_id  == branch_id,
                PatientMembership.status     == "ACTIVE",
            )
        )
        if existing.scalar_one_or_none():
            raise HTTPException(
                status_code=409,
                detail="Patient already has an active membership. Cancel it first.",
            )

        # Calculate end date
        start = data.start_date
        if tier.billing_cycle == "MONTHLY":
            end = start.replace(month=start.month % 12 + 1) if start.month < 12 \
                  else start.replace(year=start.year + 1, month=1)
            end = end - datetime.timedelta(days=1)
        elif tier.billing_cycle == "ANNUAL":
            end = start.replace(year=start.year + 1) - datetime.timedelta(days=1)
        else:  # ONE_TIME — 365 days
            end = start + datetime.timedelta(days=364)

        membership = PatientMembership(
            patient_id=data.patient_id,
            tier_id=data.tier_id,
            branch_id=branch_id,
            invoice_id=data.invoice_id,
            start_date=start,
            end_date=end,
            status="ACTIVE",
            auto_renew=data.auto_renew,
            notes=data.notes,
        )
        self._s.add(membership)
        await self._s.flush()
        await self._s.commit()

        await self._s.refresh(membership)
        # Load relationships
        result = await self._s.execute(
            select(PatientMembership)
            .options(selectinload(PatientMembership.patient),
                     selectinload(PatientMembership.tier))
            .where(PatientMembership.id == membership.id)
        )
        return self._membership_resp(result.scalar_one())

    async def cancel_membership(
        self, membership_id: UUID, branch_id: UUID
    ) -> PatientMembershipResponse:
        m = await self._get_membership(membership_id, branch_id)
        m.status = "CANCELLED"
        await self._s.flush()
        await self._s.commit()
        result = await self._s.execute(
            select(PatientMembership)
            .options(selectinload(PatientMembership.patient),
                     selectinload(PatientMembership.tier))
            .where(PatientMembership.id == membership_id)
        )
        return self._membership_resp(result.scalar_one())

    # ── Gift cards ────────────────────────────────────────────────────────────

    async def list_gift_cards(
        self, branch_id: UUID, patient_id: Optional[UUID] = None
    ) -> list[GiftCardResponse]:
        stmt = (
            select(GiftCard)
            .options(
                selectinload(GiftCard.issued_to),
                selectinload(GiftCard.transactions),
            )
            .where(GiftCard.branch_id == branch_id)
        )
        if patient_id:
            stmt = stmt.where(GiftCard.issued_to_patient_id == patient_id)
        result = await self._s.execute(stmt.order_by(GiftCard.created_at.desc()))
        return [self._gc_resp(gc) for gc in result.scalars().all()]

    async def issue_gift_card(
        self, branch_id: UUID, data: GiftCardIssue, issued_by: UUID
    ) -> GiftCardResponse:
        # Generate unique code
        code = _gift_card_code()
        for _ in range(5):
            exists = await self._s.execute(select(GiftCard).where(GiftCard.code == code))
            if not exists.scalar_one_or_none():
                break
            code = _gift_card_code()

        gc = GiftCard(
            branch_id=branch_id,
            code=code,
            initial_amount=data.amount,
            balance=data.amount,
            issued_to_patient_id=data.issued_to_patient_id,
            issued_by_user_id=issued_by,
            expiry_date=data.expiry_date,
            is_active=True,
            notes=data.notes,
        )
        self._s.add(gc)
        await self._s.flush()

        txn = GiftCardTransaction(
            gift_card_id=gc.id,
            transaction_type="ISSUE",
            amount=data.amount,
            balance_after=data.amount,
            notes="Initial issue",
            created_at=datetime.datetime.utcnow(),
        )
        self._s.add(txn)
        await self._s.flush()
        await self._s.commit()

        result = await self._s.execute(
            select(GiftCard)
            .options(selectinload(GiftCard.issued_to), selectinload(GiftCard.transactions))
            .where(GiftCard.id == gc.id)
        )
        return self._gc_resp(result.scalar_one())

    async def get_gift_card_by_code(self, branch_id: UUID, code: str) -> GiftCardResponse:
        result = await self._s.execute(
            select(GiftCard)
            .options(selectinload(GiftCard.issued_to), selectinload(GiftCard.transactions))
            .where(GiftCard.branch_id == branch_id, GiftCard.code == code.upper())
        )
        gc = result.scalar_one_or_none()
        if not gc:
            raise HTTPException(status_code=404, detail=f"Gift card '{code}' not found")
        return self._gc_resp(gc)

    async def redeem_gift_card(
        self, branch_id: UUID, code: str, data: GiftCardRedeem
    ) -> GiftCardResponse:
        result = await self._s.execute(
            select(GiftCard)
            .options(selectinload(GiftCard.transactions))
            .where(GiftCard.branch_id == branch_id, GiftCard.code == code.upper())
            .with_for_update()
        )
        gc = result.scalar_one_or_none()
        if not gc:
            raise HTTPException(status_code=404, detail="Gift card not found")
        if not gc.is_active:
            raise HTTPException(status_code=409, detail="Gift card is inactive")
        if gc.expiry_date and gc.expiry_date < datetime.date.today():
            raise HTTPException(status_code=409, detail="Gift card has expired")
        if Decimal(str(gc.balance)) < data.amount:
            raise HTTPException(
                status_code=409,
                detail=f"Insufficient balance. Available: ₹{gc.balance}",
            )

        gc.balance = Decimal(str(gc.balance)) - data.amount
        txn = GiftCardTransaction(
            gift_card_id=gc.id,
            invoice_id=data.invoice_id,
            transaction_type="REDEEM",
            amount=data.amount,
            balance_after=gc.balance,
            notes=data.notes,
            created_at=datetime.datetime.utcnow(),
        )
        self._s.add(txn)
        await self._s.flush()
        await self._s.commit()

        result = await self._s.execute(
            select(GiftCard)
            .options(selectinload(GiftCard.issued_to), selectinload(GiftCard.transactions))
            .where(GiftCard.id == gc.id)
        )
        return self._gc_resp(result.scalar_one())

    # ── Promo codes ───────────────────────────────────────────────────────────

    async def list_promo_codes(self, branch_id: UUID) -> list[PromoCodeResponse]:
        result = await self._s.execute(
            select(PromoCode)
            .where(PromoCode.branch_id == branch_id)
            .order_by(PromoCode.created_at.desc())
        )
        return [PromoCodeResponse.model_validate(p) for p in result.scalars().all()]

    async def create_promo_code(
        self, branch_id: UUID, data: PromoCodeCreate
    ) -> PromoCodeResponse:
        existing = await self._s.execute(
            select(PromoCode).where(
                PromoCode.branch_id == branch_id,
                PromoCode.code == data.code,
            )
        )
        if existing.scalar_one_or_none():
            raise HTTPException(status_code=409, detail=f"Code '{data.code}' already exists")

        promo = PromoCode(branch_id=branch_id, **data.model_dump())
        self._s.add(promo)
        await self._s.flush()
        await self._s.commit()
        return PromoCodeResponse.model_validate(promo)

    async def validate_promo(
        self, branch_id: UUID, data: PromoCodeValidateRequest
    ) -> PromoCodeValidateResponse:
        result = await self._s.execute(
            select(PromoCode).where(
                PromoCode.branch_id == branch_id,
                PromoCode.code == data.code.upper(),
                PromoCode.is_active.is_(True),
            )
        )
        promo = result.scalar_one_or_none()
        if not promo:
            return PromoCodeValidateResponse(valid=False, code=data.code, message="Code not found or inactive")

        today = datetime.date.today()
        if promo.valid_from and promo.valid_from > today:
            return PromoCodeValidateResponse(valid=False, code=data.code, message="Code is not yet active")
        if promo.valid_until and promo.valid_until < today:
            return PromoCodeValidateResponse(valid=False, code=data.code, message="Code has expired")
        if promo.usage_limit and promo.usage_count >= promo.usage_limit:
            return PromoCodeValidateResponse(valid=False, code=data.code, message="Code usage limit reached")
        if data.order_amount < (promo.min_order_amount or 0):
            return PromoCodeValidateResponse(
                valid=False, code=data.code,
                message=f"Minimum order amount ₹{promo.min_order_amount} required",
            )

        # Calculate discount
        if promo.discount_type == "PCT":
            raw = data.order_amount * (promo.discount_value / 100)
            if promo.max_discount_amount:
                raw = min(raw, promo.max_discount_amount)
            discount_amount = raw.quantize(Decimal("0.01"))
        else:
            discount_amount = min(promo.discount_value, data.order_amount)

        return PromoCodeValidateResponse(
            valid=True, code=data.code,
            discount_type=promo.discount_type,
            discount_value=promo.discount_value,
            discount_amount=discount_amount,
            message=f"✓ {promo.description or promo.code} — ₹{discount_amount} off",
        )

    async def deactivate_promo(self, promo_id: UUID, branch_id: UUID) -> PromoCodeResponse:
        result = await self._s.execute(
            select(PromoCode).where(PromoCode.id == promo_id, PromoCode.branch_id == branch_id)
        )
        promo = result.scalar_one_or_none()
        if not promo:
            raise HTTPException(status_code=404, detail="Promo code not found")
        promo.is_active = False
        await self._s.flush()
        await self._s.commit()
        return PromoCodeResponse.model_validate(promo)

    # ── Patient wallet (aggregated) ───────────────────────────────────────────

    async def get_patient_wallet(
        self, branch_id: UUID, patient_id: UUID
    ) -> PatientWalletResponse:
        patient = await self._s.get(Patient, patient_id)
        if not patient:
            raise HTTPException(status_code=404, detail="Patient not found")

        today = datetime.date.today()

        # Active packages
        pkg_result = await self._s.execute(
            select(PatientPackage)
            .options(selectinload(PatientPackage.package))
            .where(
                PatientPackage.patient_id == patient_id,
                PatientPackage.branch_id  == branch_id,
                PatientPackage.status     == "ACTIVE",
                PatientPackage.expiry_date >= today,
                PatientPackage.sessions_remaining > 0,
            )
            .order_by(PatientPackage.expiry_date)
        )
        packages = [
            WalletPackageItem(
                patient_package_id=pp.id,
                package_name=pp.package.name if pp.package else "—",
                category=str(pp.package.category.value if hasattr(pp.package.category, "value")
                              else pp.package.category) if pp.package else "—",
                sessions_remaining=pp.sessions_remaining,
                sessions_total=pp.sessions_total,
                expiry_date=pp.expiry_date,
                status=str(pp.status.value if hasattr(pp.status, "value") else pp.status),
            )
            for pp in pkg_result.scalars().all()
        ]

        # Active membership
        mem_result = await self._s.execute(
            select(PatientMembership)
            .options(selectinload(PatientMembership.tier))
            .where(
                PatientMembership.patient_id == patient_id,
                PatientMembership.branch_id  == branch_id,
                PatientMembership.status     == "ACTIVE",
                PatientMembership.end_date   >= today,
            )
            .order_by(PatientMembership.end_date.desc())
            .limit(1)
        )
        mem = mem_result.scalar_one_or_none()
        active_membership = None
        if mem and mem.tier:
            active_membership = WalletMembershipItem(
                patient_membership_id=mem.id,
                tier_name=mem.tier.name,
                billing_cycle=mem.tier.billing_cycle,
                discount_pct=Decimal(str(mem.tier.discount_pct or 0)),
                free_consultations=mem.tier.free_consultations or 0,
                consultations_used=mem.consultations_used or 0,
                end_date=mem.end_date,
                status=mem.status,
            )

        # Gift cards with balance
        gc_result = await self._s.execute(
            select(GiftCard).where(
                GiftCard.branch_id == branch_id,
                GiftCard.issued_to_patient_id == patient_id,
                GiftCard.is_active.is_(True),
                GiftCard.balance > 0,
            ).order_by(GiftCard.expiry_date.asc().nullslast())
        )
        gift_cards = [
            WalletGiftCardItem(
                gift_card_id=gc.id,
                code=gc.code,
                balance=Decimal(str(gc.balance)),
                expiry_date=gc.expiry_date,
            )
            for gc in gc_result.scalars().all()
        ]
        total_gift = sum(g.balance for g in gift_cards)

        return PatientWalletResponse(
            patient_id=patient_id,
            patient_name=patient.full_name,
            packages=packages,
            active_membership=active_membership,
            gift_cards=gift_cards,
            total_gift_balance=total_gift,
        )

    # ── Helpers ───────────────────────────────────────────────────────────────

    async def _get_tier(self, tier_id: UUID, branch_id: UUID) -> MembershipTier:
        t = await self._s.get(MembershipTier, tier_id)
        if not t or t.branch_id != branch_id:
            raise HTTPException(status_code=404, detail="Membership tier not found")
        return t

    async def _get_membership(self, membership_id: UUID, branch_id: UUID) -> PatientMembership:
        m = await self._s.get(PatientMembership, membership_id)
        if not m or m.branch_id != branch_id:
            raise HTTPException(status_code=404, detail="Membership not found")
        return m

    def _tier_resp(self, t: MembershipTier) -> MembershipTierResponse:
        return MembershipTierResponse(
            id=t.id, branch_id=t.branch_id, name=t.name,
            description=t.description, billing_cycle=t.billing_cycle,
            price=Decimal(str(t.price)), gst_rate=Decimal(str(t.gst_rate or 18)),
            discount_pct=Decimal(str(t.discount_pct or 0)),
            free_consultations=t.free_consultations or 0,
            perks=t.perks_json if isinstance(t.perks_json, list) else [],
            is_active=t.is_active,
            created_at=t.created_at, updated_at=t.updated_at,
        )

    def _membership_resp(self, m: PatientMembership) -> PatientMembershipResponse:
        tier = m.tier if hasattr(m, "tier") and m.tier else None
        patient = m.patient if hasattr(m, "patient") and m.patient else None
        return PatientMembershipResponse(
            id=m.id, patient_id=m.patient_id,
            patient_name=patient.full_name if patient else "—",
            tier_id=m.tier_id,
            tier_name=tier.name if tier else "—",
            billing_cycle=tier.billing_cycle if tier else "",
            discount_pct=Decimal(str(tier.discount_pct or 0)) if tier else Decimal("0"),
            free_consultations=tier.free_consultations or 0 if tier else 0,
            consultations_used=m.consultations_used or 0,
            branch_id=m.branch_id, start_date=m.start_date, end_date=m.end_date,
            status=m.status, auto_renew=m.auto_renew, notes=m.notes,
            created_at=m.created_at, updated_at=m.updated_at,
        )

    def _gc_resp(self, gc: GiftCard) -> GiftCardResponse:
        issued_to = gc.issued_to if hasattr(gc, "issued_to") and gc.issued_to else None
        txns = gc.transactions if hasattr(gc, "transactions") else []
        return GiftCardResponse(
            id=gc.id, branch_id=gc.branch_id, code=gc.code,
            initial_amount=Decimal(str(gc.initial_amount)),
            balance=Decimal(str(gc.balance)),
            issued_to_patient_id=gc.issued_to_patient_id,
            issued_to_name=issued_to.full_name if issued_to else None,
            expiry_date=gc.expiry_date, is_active=gc.is_active, notes=gc.notes,
            transactions=[
                GiftCardTransactionResponse(
                    id=t.id, transaction_type=t.transaction_type,
                    amount=Decimal(str(t.amount)),
                    balance_after=Decimal(str(t.balance_after)),
                    notes=t.notes, created_at=t.created_at,
                )
                for t in txns
            ],
            created_at=gc.created_at, updated_at=gc.updated_at,
        )
