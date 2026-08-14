"""
StaffAdminService — S23.

Admin-facing staff (user) lifecycle: create, edit, deactivate, admin password
reset, and self-service password change. Centralises the authorization rules so
every entry point enforces them identically.

Authorization model
--------------------
Only SUPER_ADMIN and BRANCH_MGR reach these methods (enforced by the router).
On top of that:

  • SUPER_ADMIN — unrestricted (any role, any branch).
  • BRANCH_MGR  — scoped to their own branch and may NOT create/assign the
    SUPER_ADMIN role, nor move a user to another branch. (No privilege
    escalation, no cross-branch reach.)
  • Self-protection — an actor cannot deactivate their own account or change
    their own role (prevents accidental self-lockout).

Credentials
-----------
New staff and password resets get a system-generated strong temporary password,
returned to the admin exactly once (we only ever store the hash) with
``must_change_password=True``; the staff member is forced to set their own
password on first login via POST /auth/change-password.
"""
from __future__ import annotations

import secrets
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password
from app.db.models.user import User, UserRole
from app.db.repositories.user_repo import UserRepository

# Unambiguous alphabet (no 0/O/1/l/I) for a temp password an admin may read aloud.
_TEMP_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
_MIN_PASSWORD_LEN = 8


def _generate_temp_password(length: int = 14) -> str:
    """Strong random temp password, guaranteed to include upper/lower/digit."""
    while True:
        pw = "".join(secrets.choice(_TEMP_ALPHABET) for _ in range(length))
        if (any(c.isupper() for c in pw)
                and any(c.islower() for c in pw)
                and any(c.isdigit() for c in pw)):
            return pw


class StaffAdminService:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session
        self._users = UserRepository(session)

    # ── Guards ────────────────────────────────────────────────────────────────

    @staticmethod
    def _is_super(actor: User) -> bool:
        return actor.role == UserRole.SUPER_ADMIN

    def _assert_can_target_branch(self, actor: User, branch_id: Optional[UUID]) -> None:
        if self._is_super(actor):
            return
        # BRANCH_MGR: target must be their own branch.
        if branch_id != actor.branch_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only manage staff within your own branch.",
            )

    def _assert_role_assignable(self, actor: User, role: UserRole) -> None:
        if self._is_super(actor):
            return
        if role == UserRole.SUPER_ADMIN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only a Super Admin can assign the Super Admin role.",
            )

    # ── Create ──────────────────────────────────────────────────────────────────

    async def create_staff(
        self,
        actor: User,
        *,
        email: str,
        full_name: str,
        role: UserRole,
        phone: Optional[str] = None,
        branch_id: Optional[UUID] = None,
    ) -> tuple[User, str]:
        email = (email or "").strip().lower()
        if not email or "@" not in email:
            raise HTTPException(status_code=422, detail="A valid email is required.")
        if not (full_name or "").strip():
            raise HTTPException(status_code=422, detail="Full name is required.")

        self._assert_role_assignable(actor, role)

        # BRANCH_MGR can only create within their own branch — force it.
        if not self._is_super(actor):
            branch_id = actor.branch_id
        # Non–super-admin roles must belong to a branch.
        if role != UserRole.SUPER_ADMIN and branch_id is None:
            raise HTTPException(status_code=422, detail="A branch is required for this role.")

        if await self._users.email_exists(email):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="A user with that email already exists.")

        temp_password = _generate_temp_password()
        user = User(
            email=email,
            hashed_password=hash_password(temp_password),
            full_name=full_name.strip(),
            phone=(phone or "").strip() or None,
            role=role,
            branch_id=branch_id,
            is_active=True,
            must_change_password=True,
        )
        self._s.add(user)
        await self._s.commit()
        await self._s.refresh(user)
        return user, temp_password

    # ── Update ──────────────────────────────────────────────────────────────────

    async def update_staff(
        self,
        actor: User,
        user_id: UUID,
        *,
        full_name: Optional[str] = None,
        phone: Optional[str] = None,
        email: Optional[str] = None,
        role: Optional[UserRole] = None,
        branch_id: Optional[UUID] = None,
        is_active: Optional[bool] = None,
    ) -> User:
        target = await self._users.get_by_id(user_id)
        if not target:
            raise HTTPException(status_code=404, detail="Staff member not found.")

        # Branch scope on the *existing* record.
        self._assert_can_target_branch(actor, target.branch_id)

        is_self = target.id == actor.id

        if role is not None and role != target.role:
            if is_self:
                raise HTTPException(status_code=403, detail="You cannot change your own role.")
            self._assert_role_assignable(actor, role)
            target.role = role

        if branch_id is not None and branch_id != target.branch_id:
            if not self._is_super(actor):
                raise HTTPException(status_code=403,
                                    detail="Only a Super Admin can move staff between branches.")
            target.branch_id = branch_id

        if is_active is not None and is_active != target.is_active:
            if is_self and is_active is False:
                raise HTTPException(status_code=403,
                                    detail="You cannot deactivate your own account.")
            target.is_active = is_active

        if email is not None:
            new_email = email.strip().lower()
            if new_email and new_email != target.email:
                if "@" not in new_email:
                    raise HTTPException(status_code=422, detail="A valid email is required.")
                if await self._users.email_exists(new_email):
                    raise HTTPException(status_code=409,
                                        detail="A user with that email already exists.")
                target.email = new_email

        if full_name is not None and full_name.strip():
            target.full_name = full_name.strip()
        if phone is not None:
            target.phone = phone.strip() or None

        await self._s.commit()
        await self._s.refresh(target)
        return target

    # ── Admin password reset ──────────────────────────────────────────────────

    async def reset_password(self, actor: User, user_id: UUID) -> tuple[User, str]:
        target = await self._users.get_by_id(user_id)
        if not target:
            raise HTTPException(status_code=404, detail="Staff member not found.")
        self._assert_can_target_branch(actor, target.branch_id)

        temp_password = _generate_temp_password()
        target.hashed_password = hash_password(temp_password)
        target.must_change_password = True
        await self._s.commit()
        await self._s.refresh(target)
        return target, temp_password

    # ── Self-service password change ────────────────────────────────────────────

    async def change_own_password(self, user: User, old_password: str, new_password: str) -> None:
        if not verify_password(old_password, user.hashed_password):
            raise HTTPException(status_code=400, detail="Current password is incorrect.")
        if len(new_password or "") < _MIN_PASSWORD_LEN:
            raise HTTPException(status_code=422,
                                detail=f"New password must be at least {_MIN_PASSWORD_LEN} characters.")
        if verify_password(new_password, user.hashed_password):
            raise HTTPException(status_code=422,
                                detail="New password must differ from the current one.")
        user.hashed_password = hash_password(new_password)
        user.must_change_password = False
        await self._s.commit()

    # ── List ──────────────────────────────────────────────────────────────────

    async def list_staff(self, actor: User) -> list[User]:
        q = select(User).order_by(User.full_name)
        if not self._is_super(actor):
            q = q.where(User.branch_id == actor.branch_id)
        return list((await self._s.execute(q)).scalars().all())
