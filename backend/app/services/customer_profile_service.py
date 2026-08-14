"""
Customer profile service — Step C3.
Handles profile updates, medical history, allergies,
notification preferences, and profile picture upload.
"""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.customer import Customer
from app.db.repositories.customer_repo import CustomerRepository
from app.schemas.customer_profile import (
    AllergiesUpdate,
    CustomerProfileFull,
    CustomerProfileUpdate,
    MedicalHistoryUpdate,
    PreferencesUpdate,
    ProfilePictureResponse,
)

# ── File upload settings ───────────────────────────────────────────────────────
PROFILE_PICS_DIR = Path("/app/uploads/customer/profile_pictures")
ALLOWED_TYPES    = {"image/jpeg", "image/png", "image/webp"}
MAX_SIZE_MB      = 5


class CustomerProfileService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = CustomerRepository(db)

    # ── Get profile ────────────────────────────────────────────────────────────

    async def get_profile(self, customer: Customer) -> CustomerProfileFull:
        return CustomerProfileFull.model_validate(customer)

    # ── Update basic info ──────────────────────────────────────────────────────

    async def update_profile(
        self, customer: Customer, payload: CustomerProfileUpdate
    ) -> CustomerProfileFull:
        updates = {k: v for k, v in payload.model_dump().items() if v is not None}

        # Check email uniqueness if changing
        if "email" in updates and updates["email"] != customer.email:
            existing = await self.repo.get_by_email(updates["email"])
            if existing and existing.id != customer.id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This email is already registered to another account.",
                )

        customer = await self.repo.update(customer, **updates)
        await self.db.commit()
        return CustomerProfileFull.model_validate(customer)

    # ── Medical history ────────────────────────────────────────────────────────

    async def update_medical_history(
        self, customer: Customer, payload: MedicalHistoryUpdate
    ) -> CustomerProfileFull:
        # Merge into existing JSONB — only update provided fields
        current: dict = dict(customer.medical_history or {})
        updates = payload.model_dump(exclude_none=True)
        current.update(updates)

        customer = await self.repo.update(customer, medical_history=current)
        await self.db.commit()
        return CustomerProfileFull.model_validate(customer)

    # ── Allergies ──────────────────────────────────────────────────────────────

    async def update_allergies(
        self, customer: Customer, payload: AllergiesUpdate
    ) -> CustomerProfileFull:
        # Deduplicate, strip whitespace, sort
        clean = sorted({a.strip() for a in payload.allergies if a.strip()})
        customer = await self.repo.update(customer, allergies=clean)
        await self.db.commit()
        return CustomerProfileFull.model_validate(customer)

    # ── Preferences ────────────────────────────────────────────────────────────

    async def update_preferences(
        self, customer: Customer, payload: PreferencesUpdate
    ) -> CustomerProfileFull:
        current: dict = dict(customer.preferences or {})
        updates = payload.model_dump(exclude_none=True)
        current.update(updates)

        customer = await self.repo.update(customer, preferences=current)
        await self.db.commit()
        return CustomerProfileFull.model_validate(customer)

    # ── Profile picture ────────────────────────────────────────────────────────

    async def upload_profile_picture(
        self, customer: Customer, file: UploadFile
    ) -> ProfilePictureResponse:
        if file.content_type not in ALLOWED_TYPES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"File type not allowed. Use JPEG, PNG, or WebP.",
            )

        content = await file.read()
        if len(content) > MAX_SIZE_MB * 1024 * 1024:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File exceeds {MAX_SIZE_MB}MB limit.",
            )

        ext = (file.filename or "photo.jpg").rsplit(".", 1)[-1].lower()
        if ext not in ("jpg", "jpeg", "png", "webp"):
            ext = "jpg"

        filename   = f"{uuid.uuid4().hex}.{ext}"
        dest_dir   = PROFILE_PICS_DIR / str(customer.id)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path  = dest_dir / filename
        dest_path.write_bytes(content)

        # Build the URL served via Nginx /uploads/ static route
        url = f"/uploads/customer/profile_pictures/{customer.id}/{filename}"

        # Delete old picture file if it exists on disk
        if customer.profile_picture_url:
            old_rel = customer.profile_picture_url.lstrip("/")
            old_path = Path("/app") / old_rel
            if old_path.exists():
                old_path.unlink(missing_ok=True)

        customer = await self.repo.update(customer, profile_picture_url=url)
        await self.db.commit()

        return ProfilePictureResponse(
            profile_picture_url=url,
            message="Profile picture updated.",
        )
