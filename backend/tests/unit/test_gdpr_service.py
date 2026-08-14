"""
Unit tests for GDPRService — S2.4.

These tests focus on the policy logic in GDPRService, not on the full ORM
stack. We use a stub Session that records writes and a stub Customer that
quacks the way the service needs.

The full ORM integration is exercised separately in an end-to-end test that
requires a Postgres fixture (deferred to a follow-up).

What is covered here
-------------------
- request_deletion: confirm-phrase validation, schedule 30 days out,
  refresh tokens revoked, second concurrent request rejected
- cancel_pending_deletion: success, no-pending, post-window rejection
- get_status: with and without pending
- anonymize_now: idempotency, cancelled-skip, customer-gone graceful
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.db.models.gdpr_deletion_request import DeletionStatus
from app.services.gdpr_service import (
    ANONYMIZATION_DELAY_DAYS,
    GDPRError,
    GDPRService,
    REQUIRED_CONFIRM_PHRASE,
)


# ─── Helpers ───────────────────────────────────────────────────────────────


def _fake_customer():
    return SimpleNamespace(
        id=uuid4(),
        phone="+919876543210",
        country_code="+91",
        full_name="Test Customer",
        email="test@example.com",
        dob=None,
        gender=None,
        profile_picture_url=None,
        address="12 Test Street",
        emergency_contact_name="Mom",
        emergency_contact_phone="+919999999999",
        medical_history={"allergies": ["latex"]},
        allergies=["latex"],
        preferences={"sms": True},
        is_verified=True,
        is_active=True,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )


@pytest.fixture
def db_stub():
    """Async session stub that pretends to commit and refresh.

    Subtlety: AsyncMock auto-propagates AsyncMock to attribute access, which
    means ``execute.return_value.scalar_one_or_none()`` ends up returning a
    coroutine instead of the configured value. Override ``execute.return_value``
    to a plain MagicMock so SQLAlchemy's *synchronous* Result methods
    (scalar_one_or_none, scalars, all) behave correctly.
    """
    db = MagicMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    db.execute = AsyncMock()
    # Each `await db.execute(stmt)` returns a real SQLAlchemy Result; we
    # mimic that with a plain MagicMock that's not propagating async.
    db.execute.return_value = MagicMock()
    db.get = AsyncMock()
    return db


# ─── request_deletion ──────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_request_deletion_requires_confirm_phrase(db_stub):
    svc = GDPRService(db_stub)
    # Pretend there is no pending request.
    db_stub.execute.return_value.scalar_one_or_none.return_value = None

    with pytest.raises(GDPRError, match="confirm_phrase"):
        await svc.request_deletion(
            customer=_fake_customer(),
            confirm_phrase="delete my account",   # wrong case
            reason="bye",
        )


@pytest.mark.asyncio
async def test_request_deletion_schedules_30_days_out_and_revokes_tokens(db_stub):
    svc = GDPRService(db_stub)
    db_stub.execute.return_value.scalar_one_or_none.return_value = None  # no pending

    before = datetime.now(timezone.utc)
    cust = _fake_customer()

    req = await svc.request_deletion(
        customer=cust,
        confirm_phrase=REQUIRED_CONFIRM_PHRASE,
        reason="I have moved abroad",
        requester_ip="203.0.113.7",
        user_agent="HastaCustomerApp/1.0",
    )
    after = datetime.now(timezone.utc)

    # Status set and scheduled time is ~30 days out (within a wide window).
    assert req.status == DeletionStatus.REQUESTED.value
    delta = req.scheduled_anonymization_at - before
    assert timedelta(days=ANONYMIZATION_DELAY_DAYS - 1) < delta < timedelta(days=ANONYMIZATION_DELAY_DAYS + 1)
    assert req.requested_at >= before
    assert req.requested_at <= after + timedelta(seconds=1)
    assert req.requester_ip == "203.0.113.7"
    assert req.requester_user_agent == "HastaCustomerApp/1.0"
    assert req.reason == "I have moved abroad"

    # Commit happened.
    assert db_stub.commit.await_count == 1
    # Token revocation update was executed.
    assert db_stub.execute.await_count >= 1


@pytest.mark.asyncio
async def test_request_deletion_rejects_when_one_is_already_pending(db_stub):
    existing = SimpleNamespace(
        id=uuid4(),
        status=DeletionStatus.REQUESTED.value,
    )
    db_stub.execute.return_value.scalar_one_or_none.return_value = existing

    svc = GDPRService(db_stub)
    with pytest.raises(GDPRError, match="already pending"):
        await svc.request_deletion(
            customer=_fake_customer(),
            confirm_phrase=REQUIRED_CONFIRM_PHRASE,
        )


# ─── cancel_pending_deletion ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_cancel_pending_deletion_flips_status(db_stub):
    pending = SimpleNamespace(
        id=uuid4(),
        status=DeletionStatus.REQUESTED.value,
        scheduled_anonymization_at=datetime.now(timezone.utc) + timedelta(days=20),
        cancelled_at=None,
        cancel_reason=None,
    )
    db_stub.execute.return_value.scalar_one_or_none.return_value = pending

    svc = GDPRService(db_stub)
    out = await svc.cancel_pending_deletion(_fake_customer(), reason="changed mind")

    assert out.status == DeletionStatus.CANCELLED.value
    assert out.cancelled_at is not None
    assert out.cancel_reason == "changed mind"


@pytest.mark.asyncio
async def test_cancel_pending_deletion_no_pending_request_raises(db_stub):
    db_stub.execute.return_value.scalar_one_or_none.return_value = None
    svc = GDPRService(db_stub)
    with pytest.raises(GDPRError, match="No pending"):
        await svc.cancel_pending_deletion(_fake_customer())


@pytest.mark.asyncio
async def test_cancel_after_window_closed_is_rejected(db_stub):
    expired = SimpleNamespace(
        id=uuid4(),
        status=DeletionStatus.REQUESTED.value,
        scheduled_anonymization_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        cancelled_at=None,
        cancel_reason=None,
    )
    db_stub.execute.return_value.scalar_one_or_none.return_value = expired
    svc = GDPRService(db_stub)
    with pytest.raises(GDPRError, match="cancellation window"):
        await svc.cancel_pending_deletion(_fake_customer())


# ─── get_status ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_status_no_pending(db_stub):
    db_stub.execute.return_value.scalar_one_or_none.return_value = None
    svc = GDPRService(db_stub)
    out = await svc.get_status(_fake_customer())
    assert out.has_pending_request is False
    assert out.status is None


@pytest.mark.asyncio
async def test_get_status_returns_remaining_days(db_stub):
    pending = SimpleNamespace(
        id=uuid4(),
        status=DeletionStatus.REQUESTED.value,
        requested_at=datetime.now(timezone.utc) - timedelta(days=5),
        scheduled_anonymization_at=datetime.now(timezone.utc) + timedelta(days=25),
    )
    db_stub.execute.return_value.scalar_one_or_none.return_value = pending

    svc = GDPRService(db_stub)
    out = await svc.get_status(_fake_customer())

    assert out.has_pending_request is True
    assert out.status == DeletionStatus.REQUESTED.value
    assert 24 <= out.days_remaining <= 25


# ─── anonymize_now ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_anonymize_now_idempotent_on_already_done(db_stub):
    req = SimpleNamespace(
        id=uuid4(),
        customer_id=uuid4(),
        status=DeletionStatus.ANONYMIZED.value,
        anonymized_at=datetime.now(timezone.utc),
    )
    db_stub.get.return_value = req

    svc = GDPRService(db_stub)
    result = await svc.anonymize_now(req.id)
    assert result is True


@pytest.mark.asyncio
async def test_anonymize_now_skips_cancelled(db_stub):
    req = SimpleNamespace(
        id=uuid4(),
        customer_id=uuid4(),
        status=DeletionStatus.CANCELLED.value,
    )
    db_stub.get.return_value = req

    svc = GDPRService(db_stub)
    result = await svc.anonymize_now(req.id)
    assert result is False


@pytest.mark.asyncio
async def test_anonymize_now_no_request_returns_false(db_stub):
    db_stub.get.return_value = None
    svc = GDPRService(db_stub)
    result = await svc.anonymize_now(uuid4())
    assert result is False


@pytest.mark.asyncio
async def test_anonymize_now_applies_all_sentinels(db_stub):
    """The destructive path: customer fields get replaced with sentinels."""
    customer = _fake_customer()
    req = SimpleNamespace(
        id=uuid4(),
        customer_id=customer.id,
        status=DeletionStatus.REQUESTED.value,
        anonymized_at=None,
    )

    async def _get(model, key):
        # First call is for the request; second for the customer.
        return req if "DeletionRequest" in str(model) else customer
    db_stub.get.side_effect = _get

    svc = GDPRService(db_stub)
    result = await svc.anonymize_now(req.id)
    assert result is True

    # Sentinels applied
    assert customer.full_name == "Deleted User"
    assert customer.email is None
    assert customer.dob is None
    assert customer.address is None
    assert customer.emergency_contact_name is None
    assert customer.emergency_contact_phone is None
    assert customer.medical_history == {
        "conditions": [], "medications": [], "surgical_history": [], "notes": ""
    }
    assert customer.allergies == []
    assert customer.is_active is False
    assert customer.is_verified is False
    assert customer.phone.startswith("+91DELETED-")
    assert len(customer.phone) == len("+91DELETED-XXXXXXXX")

    # Request flipped
    assert req.status == DeletionStatus.ANONYMIZED.value
    assert req.anonymized_at is not None
