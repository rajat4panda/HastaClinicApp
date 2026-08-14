"""
Staff admin — user management and doctor profile (P1-08 + P2-06).

Endpoints:
  POST  /admin/users/{user_id}/force-logout   (P1-08 / G-M2)
  PATCH /admin/users/{user_id}/profile        (P2-06 — therapist profile fields)
  GET   /admin/users/{user_id}/profile        (P2-06 — read current profile)

Only BRANCH_MGR and SUPER_ADMIN may update profiles within their branch.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.db.models.user import User, UserRole
from app.db.repositories.staff_refresh_token_repo import StaffRefreshTokenRepository
from app.db.repositories.user_repo import UserRepository

router = APIRouter(prefix="/admin/users", tags=["Admin — Users"])


# ─── Schemas ──────────────────────────────────────────────────────────────────

class ForceLogoutResponse(BaseModel):
    user_id:          UUID
    sessions_revoked: int
    message:          str


class DoctorProfileUpdate(BaseModel):
    """
    All fields optional — PATCH semantics, only supplied fields are updated.
    Only meaningful for DOCTOR / BRANCH_MGR roles; the endpoint accepts it
    for any user but the booking UI only surfaces doctor profiles.
    """
    bio:              str  | None = Field(None, max_length=500)
    specialization:   str  | None = Field(None, max_length=200)
    years_experience: int  | None = Field(None, ge=0, le=80)
    photo_url:        str  | None = Field(None, max_length=1000)
    languages:        str  | None = Field(
        None,
        max_length=200,
        description="Comma-separated language codes, e.g. 'en,ml,hi'",
    )


class DoctorProfileOut(BaseModel):
    user_id:          UUID
    full_name:        str
    role:             str
    bio:              str  | None
    specialization:   str  | None
    years_experience: int  | None
    photo_url:        str  | None
    languages:        str  | None

    model_config = {"from_attributes": True}


# ─── S23: staff CRUD schemas ────────────────────────────────────────────────

class StaffCreateIn(BaseModel):
    full_name: str        = Field(..., max_length=200)
    email:     str        = Field(..., max_length=200)
    phone:     str | None = Field(None, max_length=20)
    role:      UserRole
    branch_id: UUID | None = None


class StaffUpdateIn(BaseModel):
    full_name: str | None      = Field(None, max_length=200)
    email:     str | None      = Field(None, max_length=200)
    phone:     str | None      = Field(None, max_length=20)
    role:      UserRole | None = None
    branch_id: UUID | None     = None
    is_active: bool | None     = None


class StaffOut(BaseModel):
    id:                   UUID
    email:                str
    full_name:            str
    phone:                str | None
    role:                 str
    branch_id:            UUID | None
    is_active:            bool
    must_change_password: bool

    model_config = {"from_attributes": True}


class StaffCreatedOut(BaseModel):
    user:               StaffOut
    temporary_password: str   # shown once — never retrievable again


class TempPasswordOut(BaseModel):
    user_id:            UUID
    temporary_password: str


# ─── Endpoints ────────────────────────────────────────────────────────────────

@router.post(
    "/{user_id}/force-logout",
    response_model=ForceLogoutResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke every active refresh token for a staff user",
)
async def force_logout(
    user_id: UUID,
    db:      AsyncSession = Depends(get_db),
    actor:   User         = Depends(require_roles(UserRole.BRANCH_MGR, UserRole.SUPER_ADMIN)),
) -> ForceLogoutResponse:
    user_repo  = UserRepository(db)
    token_repo = StaffRefreshTokenRepository(db)

    target = await user_repo.get_by_id(user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if actor.role == UserRole.BRANCH_MGR and target.branch_id != actor.branch_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot force-logout users outside your branch",
        )

    revoked = await token_repo.revoke_all_for_user(user_id)
    await db.commit()

    return ForceLogoutResponse(
        user_id=user_id,
        sessions_revoked=revoked,
        message=(
            f"Revoked {revoked} active session(s). "
            "The user will need to log in again after their current "
            "access token expires (≤8h)."
        ),
    )


@router.get(
    "/{user_id}/profile",
    response_model=DoctorProfileOut,
    summary="Get practitioner profile fields",
)
async def get_doctor_profile(
    user_id: UUID,
    db:      AsyncSession = Depends(get_db),
    actor:   User         = Depends(require_roles(UserRole.BRANCH_MGR, UserRole.SUPER_ADMIN)),
) -> DoctorProfileOut:
    user_repo = UserRepository(db)
    target    = await user_repo.get_by_id(user_id)

    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if actor.role == UserRole.BRANCH_MGR and target.branch_id != actor.branch_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Cannot view users outside your branch")

    return DoctorProfileOut(
        user_id          = target.id,
        full_name        = target.full_name,
        role             = target.role.value,
        bio              = target.bio,
        specialization   = target.specialization,
        years_experience = target.years_experience,
        photo_url        = target.photo_url,
        languages        = target.languages,
    )


@router.patch(
    "/{user_id}/profile",
    response_model=DoctorProfileOut,
    summary="Update practitioner profile (bio, photo, specialization)",
)
async def update_doctor_profile(
    user_id: UUID,
    payload: DoctorProfileUpdate,
    db:      AsyncSession = Depends(get_db),
    actor:   User         = Depends(require_roles(UserRole.BRANCH_MGR, UserRole.SUPER_ADMIN)),
) -> DoctorProfileOut:
    """
    PATCH — only fields included in the request body are updated.
    Pass ``null`` to clear a field.
    """
    user_repo = UserRepository(db)
    target    = await user_repo.get_by_id(user_id)

    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if actor.role == UserRole.BRANCH_MGR and target.branch_id != actor.branch_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Cannot update users outside your branch")

    # Apply only the fields that were explicitly supplied in the request.
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(target, field, value)

    await db.commit()
    await db.refresh(target)

    return DoctorProfileOut(
        user_id          = target.id,
        full_name        = target.full_name,
        role             = target.role.value,
        bio              = target.bio,
        specialization   = target.specialization,
        years_experience = target.years_experience,
        photo_url        = target.photo_url,
        languages        = target.languages,
    )


# ─── S23: staff lifecycle (create / list / update / reset password) ──────────

from app.services.staff_admin_service import StaffAdminService

_STAFF_ADMIN = require_roles(UserRole.BRANCH_MGR, UserRole.SUPER_ADMIN)


def _staff_svc(session: AsyncSession = Depends(get_db)) -> StaffAdminService:
    return StaffAdminService(session)


@router.get("", response_model=list[StaffOut], summary="List staff")
async def list_staff(
    actor: User = Depends(_STAFF_ADMIN),
    svc:   StaffAdminService = Depends(_staff_svc),
):
    """SUPER_ADMIN sees all staff; BRANCH_MGR sees only their own branch."""
    return await svc.list_staff(actor)


@router.post("", response_model=StaffCreatedOut, status_code=status.HTTP_201_CREATED,
             summary="Create a staff member")
async def create_staff(
    body:  StaffCreateIn,
    actor: User = Depends(_STAFF_ADMIN),
    svc:   StaffAdminService = Depends(_staff_svc),
):
    """
    Create a staff account. Returns a one-time system-generated temporary
    password — relay it to the new staff member; they must change it on first
    login. BRANCH_MGR is scoped to their own branch and cannot create a
    SUPER_ADMIN.
    """
    user, temp = await svc.create_staff(
        actor,
        email=body.email, full_name=body.full_name, role=body.role,
        phone=body.phone, branch_id=body.branch_id,
    )
    return StaffCreatedOut(user=StaffOut.model_validate(user), temporary_password=temp)


@router.patch("/{user_id}", response_model=StaffOut, summary="Update a staff member")
async def update_staff(
    user_id: UUID,
    body:    StaffUpdateIn,
    actor:   User = Depends(_STAFF_ADMIN),
    svc:     StaffAdminService = Depends(_staff_svc),
):
    """Edit name / phone / email / role / branch / active. Role & branch changes
    and self-deactivation are guarded (see StaffAdminService)."""
    user = await svc.update_staff(
        actor, user_id,
        full_name=body.full_name, phone=body.phone, email=body.email,
        role=body.role, branch_id=body.branch_id, is_active=body.is_active,
    )
    return StaffOut.model_validate(user)


@router.post("/{user_id}/reset-password", response_model=TempPasswordOut,
             summary="Admin reset of a staff member's password")
async def reset_staff_password(
    user_id: UUID,
    actor:   User = Depends(_STAFF_ADMIN),
    svc:     StaffAdminService = Depends(_staff_svc),
):
    """Issue a new one-time temporary password and force a change on next login."""
    user, temp = await svc.reset_password(actor, user_id)
    return TempPasswordOut(user_id=user.id, temporary_password=temp)
