"""
Super Admin — Branch CRUD (closes the gap noted in the v1.0 TDD §5.1).

Endpoints (all SUPER_ADMIN only):
  GET    /admin/branches                   list (?include_inactive=1 to include disabled)
  GET    /admin/branches/{id}              detail
  POST   /admin/branches                   create
  PATCH  /admin/branches/{id}              partial update
  POST   /admin/branches/{id}/deactivate   soft-disable (sets is_active=false)
  POST   /admin/branches/{id}/reactivate   re-enable

This is also the endpoint the existing top-bar `BranchSwitcher` calls
(`GET /admin/branches`), which was previously a 404.

Why soft-deactivate and not DELETE: the branches table is referenced by 30+
child tables with `ondelete='RESTRICT'`, so a physical delete is impossible
once a branch has any data. Deactivation is the right semantic — it preserves
audit trail and historical patient/invoice records while removing the branch
from active operation.

Safeguards:
  - `code` uniqueness handled via IntegrityError → 409
  - Cannot deactivate the last remaining active branch (would lock the platform)
"""
from __future__ import annotations

from typing import Sequence
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.db.models.branch import Branch
from app.db.models.user import User, UserRole
from app.schemas.branch import BranchCreate, BranchOut, BranchUpdate

router = APIRouter(prefix="/admin/branches", tags=["Admin — Branches"])

# Convenience: one dependency for "must be SUPER_ADMIN".
_super_admin = require_roles(UserRole.SUPER_ADMIN)


# ─── Helpers ──────────────────────────────────────────────────────────────────

async def _get_or_404(db: AsyncSession, branch_id: UUID) -> Branch:
    branch = await db.get(Branch, branch_id)
    if branch is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Branch not found")
    return branch


async def _count_active(db: AsyncSession) -> int:
    """Number of branches with is_active=true. Used by the last-active guard."""
    result = await db.execute(
        select(func.count(Branch.id)).where(Branch.is_active.is_(True))
    )
    return int(result.scalar_one())


# ─── Read ─────────────────────────────────────────────────────────────────────

@router.get(
    "",
    response_model=list[BranchOut],
    summary="List branches",
)
async def list_branches(
    include_inactive: bool = Query(
        default=False,
        description="If true, returns deactivated branches as well",
    ),
    db: AsyncSession = Depends(get_db),
    _:  User         = Depends(_super_admin),
) -> Sequence[Branch]:
    stmt = select(Branch).order_by(Branch.is_active.desc(), Branch.code.asc())
    if not include_inactive:
        stmt = stmt.where(Branch.is_active.is_(True))
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get(
    "/{branch_id}",
    response_model=BranchOut,
    summary="Get one branch by ID",
)
async def get_branch(
    branch_id: UUID,
    db: AsyncSession = Depends(get_db),
    _:  User         = Depends(_super_admin),
) -> Branch:
    return await _get_or_404(db, branch_id)


# ─── Create ───────────────────────────────────────────────────────────────────

@router.post(
    "",
    response_model=BranchOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new branch",
)
async def create_branch(
    payload: BranchCreate,
    db: AsyncSession = Depends(get_db),
    _:  User         = Depends(_super_admin),
) -> Branch:
    # Pre-flight uniqueness check for a cleaner error than the DB IntegrityError.
    existing = await db.execute(
        select(Branch.id).where(Branch.code == payload.code)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"A branch with code '{payload.code}' already exists",
        )

    branch = Branch(**payload.model_dump())
    db.add(branch)

    try:
        await db.commit()
    except IntegrityError as exc:
        # Race condition: another request inserted the same code between the
        # SELECT above and our INSERT. Rollback and surface a clean 409.
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"A branch with code '{payload.code}' already exists",
        ) from exc

    await db.refresh(branch)
    return branch


# ─── Update ───────────────────────────────────────────────────────────────────

@router.patch(
    "/{branch_id}",
    response_model=BranchOut,
    summary="Update a branch (partial)",
)
async def update_branch(
    branch_id: UUID,
    payload:   BranchUpdate,
    db: AsyncSession = Depends(get_db),
    _:  User         = Depends(_super_admin),
) -> Branch:
    branch = await _get_or_404(db, branch_id)

    update_data = payload.model_dump(exclude_unset=True)

    # If code is changing, check uniqueness against other rows.
    new_code = update_data.get("code")
    if new_code and new_code != branch.code:
        clash = await db.execute(
            select(Branch.id).where(
                Branch.code == new_code,
                Branch.id != branch_id,
            )
        )
        if clash.scalar_one_or_none() is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Another branch already uses code '{new_code}'",
            )

    for field, value in update_data.items():
        setattr(branch, field, value)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Update would violate a uniqueness constraint",
        ) from exc

    await db.refresh(branch)
    return branch


# ─── Deactivate / Reactivate ──────────────────────────────────────────────────

@router.post(
    "/{branch_id}/deactivate",
    response_model=BranchOut,
    summary="Disable a branch (soft delete)",
)
async def deactivate_branch(
    branch_id: UUID,
    db: AsyncSession = Depends(get_db),
    _:  User         = Depends(_super_admin),
) -> Branch:
    branch = await _get_or_404(db, branch_id)

    if not branch.is_active:
        # Idempotent — already disabled, just return current state.
        return branch

    # Safety: don't allow the last active branch to be disabled.
    if await _count_active(db) <= 1:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Cannot deactivate the last active branch. "
            "Create a new branch first or reactivate another one.",
        )

    branch.is_active = False
    await db.commit()
    await db.refresh(branch)
    return branch


@router.post(
    "/{branch_id}/reactivate",
    response_model=BranchOut,
    summary="Re-enable a previously deactivated branch",
)
async def reactivate_branch(
    branch_id: UUID,
    db: AsyncSession = Depends(get_db),
    _:  User         = Depends(_super_admin),
) -> Branch:
    branch = await _get_or_404(db, branch_id)
    if branch.is_active:
        return branch  # idempotent
    branch.is_active = True
    await db.commit()
    await db.refresh(branch)
    return branch
