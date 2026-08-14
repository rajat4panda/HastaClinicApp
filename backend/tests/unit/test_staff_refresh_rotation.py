"""Unit tests for P1-08: staff refresh-token rotation + force-logout."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.core.security import (
    create_refresh_token,
    hash_password,
    token_fingerprint,
)
from app.db.models.user import StaffRefreshToken, UserRole
from app.schemas.auth import LoginRequest
from app.services.auth_service import AuthService


def _make_user(*, is_active: bool = True, role: UserRole = UserRole.FRONT_DESK) -> MagicMock:
    user = MagicMock()
    user.id = uuid4()
    user.email = "test@hasta.in"
    user.hashed_password = hash_password("CorrectPass@1")
    user.full_name = "Test User"
    user.role = role
    user.branch_id = uuid4()
    user.is_active = is_active
    return user


def _make_token_record(
    user_id: UUID, token_hash: str,
    *, is_revoked: bool = False, expires_at: datetime | None = None,
    device_info: str | None = "Chrome on macOS",
) -> StaffRefreshToken:
    rec = StaffRefreshToken()
    rec.id = uuid4()
    rec.user_id = user_id
    rec.token_hash = token_hash
    rec.is_revoked = is_revoked
    rec.expires_at = expires_at or (datetime.now(timezone.utc) + timedelta(days=7))
    rec.device_info = device_info
    rec.created_at = datetime.now(timezone.utc)
    return rec


@pytest.fixture
def db_session() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def redis() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def svc(db_session: AsyncMock, redis: AsyncMock) -> AuthService:
    service = AuthService(db=db_session, redis=redis)
    service.user_repo = AsyncMock()
    service.token_repo = AsyncMock()
    return service


@pytest.mark.asyncio
async def test_login_persists_refresh_token_hash(svc: AuthService):
    user = _make_user()
    svc.user_repo.get_by_email.return_value = user
    svc.user_repo.update.return_value = user

    payload = LoginRequest(
        email="test@hasta.in", password="CorrectPass@1",
        device_info="Chrome on Windows",
    )
    response = await svc.login(payload)

    svc.token_repo.create.assert_awaited_once()
    create_kwargs = svc.token_repo.create.await_args.kwargs
    assert create_kwargs["user_id"] == user.id
    assert create_kwargs["device_info"] == "Chrome on Windows"

    issued_refresh = response.tokens.refresh_token
    assert create_kwargs["token_hash"] == token_fingerprint(issued_refresh)

    expected = datetime.now(timezone.utc) + timedelta(days=7)
    drift = abs((create_kwargs["expires_at"] - expected).total_seconds())
    assert drift < 5


@pytest.mark.asyncio
async def test_login_wrong_password_401(svc: AuthService):
    user = _make_user()
    svc.user_repo.get_by_email.return_value = user

    with pytest.raises(HTTPException) as exc:
        await svc.login(LoginRequest(email="test@hasta.in", password="wrong"))

    assert exc.value.status_code == 401
    svc.token_repo.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_inactive_user_403(svc: AuthService):
    user = _make_user(is_active=False)
    svc.user_repo.get_by_email.return_value = user

    with pytest.raises(HTTPException) as exc:
        await svc.login(LoginRequest(email="test@hasta.in", password="CorrectPass@1"))

    assert exc.value.status_code == 403
    svc.token_repo.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_rotates_and_revokes_old_row(svc: AuthService):
    """Rotation guarantees revoke + new row, NOT hash uniqueness."""
    user = _make_user()
    raw_refresh = create_refresh_token(str(user.id))
    old_record = _make_token_record(user.id, token_fingerprint(raw_refresh))

    svc.token_repo.get_active_by_hash.return_value = old_record
    svc.user_repo.get_by_id.return_value = user

    response = await svc.refresh(raw_refresh)

    svc.token_repo.update.assert_awaited_once()
    updated_record = svc.token_repo.update.await_args.args[0]
    update_kwargs  = svc.token_repo.update.await_args.kwargs
    assert updated_record is old_record
    assert update_kwargs == {"is_revoked": True}

    svc.token_repo.create.assert_awaited_once()
    create_kwargs = svc.token_repo.create.await_args.kwargs
    assert create_kwargs["user_id"] == user.id

    returned_refresh = response.refresh_token
    assert create_kwargs["token_hash"] == token_fingerprint(returned_refresh)
    assert create_kwargs["device_info"] == old_record.device_info


@pytest.mark.asyncio
async def test_refresh_rejects_token_with_no_db_row(svc: AuthService):
    orphan = create_refresh_token(str(uuid4()))
    svc.token_repo.get_active_by_hash.return_value = None

    with pytest.raises(HTTPException) as exc:
        await svc.refresh(orphan)

    assert exc.value.status_code == 401
    svc.token_repo.update.assert_not_awaited()
    svc.token_repo.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_rejects_replay_of_revoked_token(svc: AuthService):
    user = _make_user()
    raw = create_refresh_token(str(user.id))
    svc.token_repo.get_active_by_hash.return_value = None

    with pytest.raises(HTTPException) as exc:
        await svc.refresh(raw)

    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_refresh_rejects_garbage_jwt(svc: AuthService):
    with pytest.raises(HTTPException) as exc:
        await svc.refresh("this.is.not.a.jwt")
    assert exc.value.status_code == 401
    svc.token_repo.get_active_by_hash.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_rejects_if_user_deactivated(svc: AuthService):
    user = _make_user(is_active=False)
    raw = create_refresh_token(str(user.id))
    rec = _make_token_record(user.id, token_fingerprint(raw))
    svc.token_repo.get_active_by_hash.return_value = rec
    svc.user_repo.get_by_id.return_value = user

    with pytest.raises(HTTPException) as exc:
        await svc.refresh(raw)

    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_refresh_row(svc: AuthService, redis: AsyncMock):
    user_id = uuid4()
    raw = create_refresh_token(str(user_id))
    rec = _make_token_record(user_id, token_fingerprint(raw))
    svc.token_repo.get_active_by_hash.return_value = rec

    from app.core.security import create_access_token
    access = create_access_token(str(user_id), "FRONT_DESK", None)

    await svc.logout(access_token=access, refresh_token=raw)

    svc.token_repo.update.assert_awaited_once_with(rec, is_revoked=True)
    redis.setex.assert_awaited_once()
    key = redis.setex.await_args.args[0]
    assert key.startswith("blocklist:")


@pytest.mark.asyncio
async def test_logout_is_silent_on_unknown_refresh(svc: AuthService):
    svc.token_repo.get_active_by_hash.return_value = None
    raw = create_refresh_token(str(uuid4()))
    await svc.logout(access_token="", refresh_token=raw)
    svc.token_repo.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_revoke_all_for_user_returns_count():
    returned_ids = [uuid4(), uuid4()]
    scalars_mock = MagicMock()
    scalars_mock.all.return_value = returned_ids
    result_mock = MagicMock()
    result_mock.scalars.return_value = scalars_mock

    session = AsyncMock()
    session.execute.return_value = result_mock

    from app.db.repositories.staff_refresh_token_repo import StaffRefreshTokenRepository
    repo = StaffRefreshTokenRepository(session)

    count = await repo.revoke_all_for_user(uuid4())
    assert count == 2
    session.execute.assert_awaited_once()
    session.flush.assert_awaited_once()


@pytest.mark.asyncio
async def test_revoke_all_for_user_with_no_sessions_returns_zero():
    scalars_mock = MagicMock()
    scalars_mock.all.return_value = []
    result_mock = MagicMock()
    result_mock.scalars.return_value = scalars_mock

    session = AsyncMock()
    session.execute.return_value = result_mock

    from app.db.repositories.staff_refresh_token_repo import StaffRefreshTokenRepository
    repo = StaffRefreshTokenRepository(session)

    assert await repo.revoke_all_for_user(uuid4()) == 0
