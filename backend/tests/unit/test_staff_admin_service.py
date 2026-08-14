"""Unit tests for StaffAdminService — S23.

Focus on the authorization guards (no privilege escalation, branch scoping,
self-protection), credential handling, and the change-password flow. The DB
session and UserRepository are mocked.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.security import hash_password, verify_password
from app.db.models.user import User, UserRole
from app.services.staff_admin_service import StaffAdminService, _generate_temp_password

BR_A = uuid4()
BR_B = uuid4()


def _svc(*, email_exists=False, target=None):
    s = MagicMock()
    s.add     = MagicMock()
    s.commit  = AsyncMock()
    s.refresh = AsyncMock()
    svc = StaffAdminService(s)
    svc._users = MagicMock()
    svc._users.email_exists = AsyncMock(return_value=email_exists)
    svc._users.get_by_id    = AsyncMock(return_value=target)
    return svc, s


def _user(role, branch_id, *, uid=None, active=True, pw="oldpass123"):
    return User(id=uid or uuid4(), role=role, branch_id=branch_id, is_active=active,
                email=f"{uuid4().hex[:6]}@x.io", full_name="X",
                hashed_password=hash_password(pw))


def test_temp_password_is_complex():
    for _ in range(20):
        pw = _generate_temp_password()
        assert len(pw) >= 12
        assert any(c.isupper() for c in pw)
        assert any(c.islower() for c in pw)
        assert any(c.isdigit() for c in pw)


@pytest.mark.asyncio
async def test_branch_mgr_cannot_create_super_admin():
    svc, _ = _svc()
    actor = _user(UserRole.BRANCH_MGR, BR_A)
    with pytest.raises(Exception) as e:
        await svc.create_staff(actor, email="x@y.io", full_name="New",
                               role=UserRole.SUPER_ADMIN)
    assert getattr(e.value, "status_code", None) == 403


@pytest.mark.asyncio
async def test_branch_mgr_create_is_forced_into_own_branch():
    svc, s = _svc()
    actor = _user(UserRole.BRANCH_MGR, BR_A)
    # Try to plant the user in another branch — must be overridden to BR_A.
    user, temp = await svc.create_staff(
        actor, email="new@y.io", full_name="New", role=UserRole.FRONT_DESK,
        branch_id=BR_B,
    )
    assert user.branch_id == BR_A
    assert user.must_change_password is True
    # Password stored hashed, not plaintext, and the temp verifies.
    assert user.hashed_password != temp
    assert verify_password(temp, user.hashed_password)
    s.add.assert_called_once()


@pytest.mark.asyncio
async def test_create_duplicate_email_conflicts():
    svc, _ = _svc(email_exists=True)
    actor = _user(UserRole.SUPER_ADMIN, None)
    with pytest.raises(Exception) as e:
        await svc.create_staff(actor, email="dup@y.io", full_name="Dup",
                               role=UserRole.CASHIER, branch_id=BR_A)
    assert getattr(e.value, "status_code", None) == 409


@pytest.mark.asyncio
async def test_branch_mgr_cannot_edit_other_branch():
    target = _user(UserRole.CASHIER, BR_B)
    svc, _ = _svc(target=target)
    actor = _user(UserRole.BRANCH_MGR, BR_A)
    with pytest.raises(Exception) as e:
        await svc.update_staff(actor, target.id, full_name="Nope")
    assert getattr(e.value, "status_code", None) == 403


@pytest.mark.asyncio
async def test_cannot_deactivate_self():
    actor = _user(UserRole.BRANCH_MGR, BR_A)
    svc, _ = _svc(target=actor)
    with pytest.raises(Exception) as e:
        await svc.update_staff(actor, actor.id, is_active=False)
    assert getattr(e.value, "status_code", None) == 403


@pytest.mark.asyncio
async def test_branch_mgr_cannot_promote_to_super_admin():
    target = _user(UserRole.CASHIER, BR_A)
    svc, _ = _svc(target=target)
    actor = _user(UserRole.BRANCH_MGR, BR_A)
    with pytest.raises(Exception) as e:
        await svc.update_staff(actor, target.id, role=UserRole.SUPER_ADMIN)
    assert getattr(e.value, "status_code", None) == 403


@pytest.mark.asyncio
async def test_super_admin_can_update_role_and_branch():
    target = _user(UserRole.CASHIER, BR_A)
    svc, _ = _svc(target=target)
    actor = _user(UserRole.SUPER_ADMIN, None)
    updated = await svc.update_staff(actor, target.id, role=UserRole.DOCTOR, branch_id=BR_B)
    assert updated.role == UserRole.DOCTOR
    assert updated.branch_id == BR_B


@pytest.mark.asyncio
async def test_change_own_password_flow():
    user = _user(UserRole.DOCTOR, BR_A, pw="oldpass123")
    user.must_change_password = True
    svc, _ = _svc()

    # wrong current
    with pytest.raises(Exception) as e:
        await svc.change_own_password(user, "WRONG", "newpass123")
    assert getattr(e.value, "status_code", None) == 400

    # too short
    with pytest.raises(Exception) as e:
        await svc.change_own_password(user, "oldpass123", "short")
    assert getattr(e.value, "status_code", None) == 422

    # success clears the forced-change flag
    await svc.change_own_password(user, "oldpass123", "newpass123")
    assert user.must_change_password is False
    assert verify_password("newpass123", user.hashed_password)
