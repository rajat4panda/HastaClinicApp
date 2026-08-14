"""
Customer profile routes — Step C3.

GET    /api/v1/customer/profile
PATCH  /api/v1/customer/profile
PATCH  /api/v1/customer/profile/medical-history
PATCH  /api/v1/customer/profile/allergies
PATCH  /api/v1/customer/profile/preferences
POST   /api/v1/customer/profile/picture
GET    /api/v1/customer/profile/marketing-preferences   ← S16.5-lite
PATCH  /api/v1/customer/profile/marketing-preferences   ← S16.5-lite
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.customer.deps import get_current_customer
from app.core.database import get_db
from app.db.models.customer import Customer
from app.schemas.customer_marketing import (
    MarketingPreferencesResponse,
    MarketingPreferencesUpdate,
)
from app.schemas.customer_profile import (
    AllergiesUpdate,
    CustomerProfileFull,
    CustomerProfileUpdate,
    MedicalHistoryUpdate,
    PreferencesUpdate,
    ProfilePictureResponse,
)
from app.services import customer_marketing_preferences_service as mp_svc
from app.services.customer_profile_service import CustomerProfileService

router = APIRouter(prefix="/profile", tags=["Customer — Profile"])


def _svc(db: AsyncSession = Depends(get_db)) -> CustomerProfileService:
    return CustomerProfileService(db)


@router.get(
    "",
    response_model=CustomerProfileFull,
    summary="Get full customer profile",
)
async def get_profile(
    current_customer: Customer = Depends(get_current_customer),
    svc: CustomerProfileService = Depends(_svc),
) -> CustomerProfileFull:
    return await svc.get_profile(current_customer)


@router.patch(
    "",
    response_model=CustomerProfileFull,
    summary="Update basic profile info (name, email, DOB, gender, address)",
)
async def update_profile(
    payload: CustomerProfileUpdate,
    current_customer: Customer = Depends(get_current_customer),
    svc: CustomerProfileService = Depends(_svc),
) -> CustomerProfileFull:
    return await svc.update_profile(current_customer, payload)


@router.patch(
    "/medical-history",
    response_model=CustomerProfileFull,
    summary="Update medical history (conditions, medications, surgical history)",
)
async def update_medical_history(
    payload: MedicalHistoryUpdate,
    current_customer: Customer = Depends(get_current_customer),
    svc: CustomerProfileService = Depends(_svc),
) -> CustomerProfileFull:
    return await svc.update_medical_history(current_customer, payload)


@router.patch(
    "/allergies",
    response_model=CustomerProfileFull,
    summary="Update known allergies list",
)
async def update_allergies(
    payload: AllergiesUpdate,
    current_customer: Customer = Depends(get_current_customer),
    svc: CustomerProfileService = Depends(_svc),
) -> CustomerProfileFull:
    return await svc.update_allergies(current_customer, payload)


@router.patch(
    "/preferences",
    response_model=CustomerProfileFull,
    summary="Update notification and communication preferences",
)
async def update_preferences(
    payload: PreferencesUpdate,
    current_customer: Customer = Depends(get_current_customer),
    svc: CustomerProfileService = Depends(_svc),
) -> CustomerProfileFull:
    return await svc.update_preferences(current_customer, payload)


@router.post(
    "/picture",
    response_model=ProfilePictureResponse,
    summary="Upload profile picture (JPEG / PNG / WebP, max 5 MB)",
)
async def upload_picture(
    file: UploadFile = File(...),
    current_customer: Customer = Depends(get_current_customer),
    svc: CustomerProfileService = Depends(_svc),
) -> ProfilePictureResponse:
    return await svc.upload_profile_picture(current_customer, file)


# ── S16.5-lite — Marketing preferences (self-service) ───────────────────────


@router.get(
    "/marketing-preferences",
    response_model=MarketingPreferencesResponse,
    summary="Get marketing communication preferences (S16.5-lite)",
)
async def get_marketing_preferences(
    current_customer: Customer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
) -> MarketingPreferencesResponse:
    """Return the customer's three marketing channel opt-out flags
    plus a 30-day send summary. Distinct from /preferences which
    governs transactional notifications (reminders, receipts). DPDP
    and GDPR require these consent surfaces to be separate."""
    data = await mp_svc.get_marketing_preferences(db, current_customer)
    return MarketingPreferencesResponse(**data)


@router.patch(
    "/marketing-preferences",
    response_model=MarketingPreferencesResponse,
    summary="Update marketing communication preferences (S16.5-lite)",
)
async def update_marketing_preferences(
    payload: MarketingPreferencesUpdate,
    request: Request,
    current_customer: Customer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
) -> MarketingPreferencesResponse:
    """Toggle one or more marketing-channel opt-outs.

    The change applies to ALL patient records linked to this customer.
    Each channel that actually changes writes one audit row per
    affected patient with source='customer_app' and captured IP +
    user agent. A no-op update writes no audit rows."""
    from fastapi import HTTPException, status

    # Capture client metadata for the audit trail
    ip         = _client_ip(request)
    user_agent = request.headers.get("user-agent")

    try:
        data = await mp_svc.update_marketing_preferences(
            db, current_customer,
            updates=payload.model_dump(exclude_none=True),
            ip=ip, user_agent=user_agent,
        )
        await db.commit()
    except ValueError as e:
        await db.rollback()
        if str(e) == "no_linked_patient":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    "No clinical record linked to this account yet. "
                    "Once you book or visit a clinic, your preferences "
                    "will be applied automatically."
                ),
            )
        raise

    return MarketingPreferencesResponse(**data)


def _client_ip(request: Request) -> str | None:
    """Best-effort client IP. Honours X-Forwarded-For (set by the nginx
    reverse proxy in production), falls back to request.client.host.
    Truncated to 64 chars to fit the audit column."""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        # First IP in the chain = origin client (others are proxies)
        return xff.split(",")[0].strip()[:64]
    if request.client and request.client.host:
        return request.client.host[:64]
    return None
