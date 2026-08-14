"""
Unit tests for LeadService (S4.7).

Approach: same stub-Session pattern used for test_gdpr_service.py — these
tests cover the service's policy logic without spinning up Postgres.
A separate integration test (deferred) exercises the full ORM + migration
stack.
"""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.db.models.lead import (
    LeadActivityType,
    LeadLostReason,
    LeadStage,
)
from app.services.lead_service import (
    ALLOWED_TRANSITIONS,
    LeadError,
    LeadService,
)


# ─── Fixtures ──────────────────────────────────────────────────────────────


@pytest.fixture
def db_stub():
    """Async session stub. add() captures; flush/commit/refresh are no-ops."""
    db = MagicMock()
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    db.execute = AsyncMock()
    db.get = AsyncMock()
    return db


def _fake_lead(stage=LeadStage.NEW, **overrides):
    base = dict(
        id=uuid4(),
        branch_id=uuid4(),
        full_name="Test Lead",
        phone="+919999999999",
        email=None,
        stage=stage,
        owner_id=None,
        source="walk_in",
        utm_source=None, utm_medium=None, utm_campaign=None,
        interested_service_ids=None,
        notes=None,
        first_contacted_at=None,
        last_contacted_at=None,
        qualified_at=None,
        consulted_at=None,
        won_at=None,
        lost_at=None,
        lost_reason=None,
        lost_notes=None,
        converted_patient_id=None,
        source_callback_request_id=None,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    base.update(overrides)
    return SimpleNamespace(**base)


# ─── State machine ─────────────────────────────────────────────────────────


def test_transition_table_is_consistent():
    """WON and LOST are terminal; NEW has the most outbound edges."""
    assert ALLOWED_TRANSITIONS[LeadStage.WON] == set()
    assert ALLOWED_TRANSITIONS[LeadStage.LOST] == set()
    # No stage can transition to itself.
    for stage, allowed in ALLOWED_TRANSITIONS.items():
        assert stage not in allowed


@pytest.mark.asyncio
async def test_transition_same_stage_is_noop(db_stub):
    lead = _fake_lead(stage=LeadStage.CONTACTED)
    db_stub.get.return_value = lead

    svc = LeadService(db_stub)
    out = await svc.transition_stage(
        lead.id,
        new_stage=LeadStage.CONTACTED,
        actor_user_id=None,
    )
    assert out is lead
    # No commit because no work.
    assert db_stub.commit.await_count == 0


@pytest.mark.asyncio
async def test_transition_to_win_is_blocked_by_dedicated_endpoint(db_stub):
    lead = _fake_lead(stage=LeadStage.CONSULTED)
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    with pytest.raises(LeadError, match="POST /leads/.+/convert"):
        await svc.transition_stage(lead.id, new_stage=LeadStage.WON, actor_user_id=None)


@pytest.mark.asyncio
async def test_transition_to_lost_is_blocked_by_dedicated_endpoint(db_stub):
    lead = _fake_lead(stage=LeadStage.NEW)
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    with pytest.raises(LeadError, match="POST /leads/.+/lost"):
        await svc.transition_stage(lead.id, new_stage=LeadStage.LOST, actor_user_id=None)


@pytest.mark.asyncio
async def test_invalid_transition_rejected(db_stub):
    # NEW → CONSULTED is not allowed (must go through CONTACTED → QUALIFIED).
    lead = _fake_lead(stage=LeadStage.NEW)
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    with pytest.raises(LeadError, match="not allowed"):
        await svc.transition_stage(lead.id, new_stage=LeadStage.CONSULTED, actor_user_id=None)


@pytest.mark.asyncio
async def test_transition_qualified_to_contacted_allowed(db_stub):
    """Mistake correction — staff moved too fast, can step back one."""
    lead = _fake_lead(stage=LeadStage.QUALIFIED)
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    out = await svc.transition_stage(
        lead.id, new_stage=LeadStage.CONTACTED, actor_user_id=uuid4(),
    )
    assert out.stage == LeadStage.CONTACTED


@pytest.mark.asyncio
async def test_transition_stamps_qualified_at(db_stub):
    lead = _fake_lead(stage=LeadStage.CONTACTED)
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    out = await svc.transition_stage(
        lead.id, new_stage=LeadStage.QUALIFIED, actor_user_id=uuid4(),
    )
    assert out.qualified_at is not None


# ─── Lost ──────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_mark_lost_requires_valid_reason(db_stub):
    lead = _fake_lead(stage=LeadStage.CONTACTED)
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    with pytest.raises(LeadError, match="invalid lost reason"):
        await svc.mark_lost(lead.id, reason="WHATEVER", actor_user_id=None)


@pytest.mark.asyncio
async def test_mark_lost_sets_fields_and_stage(db_stub):
    lead = _fake_lead(stage=LeadStage.CONTACTED)
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    out = await svc.mark_lost(
        lead.id, reason=LeadLostReason.PRICE, notes="went competitor",
        actor_user_id=uuid4(),
    )
    assert out.stage == LeadStage.LOST
    assert out.lost_reason == LeadLostReason.PRICE
    assert out.lost_notes == "went competitor"
    assert out.lost_at is not None


@pytest.mark.asyncio
async def test_mark_lost_won_lead_rejected(db_stub):
    lead = _fake_lead(stage=LeadStage.WON)
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    with pytest.raises(LeadError, match="cannot mark WON"):
        await svc.mark_lost(lead.id, reason=LeadLostReason.OTHER, actor_user_id=None)


@pytest.mark.asyncio
async def test_mark_lost_idempotent(db_stub):
    lead = _fake_lead(stage=LeadStage.LOST,
                     lost_reason=LeadLostReason.PRICE)
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    out = await svc.mark_lost(lead.id, reason=LeadLostReason.OTHER, actor_user_id=None)
    # Did NOT change the reason — already LOST.
    assert out.lost_reason == LeadLostReason.PRICE


# ─── Activity ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_contacted_activity_updates_timestamps_and_auto_promotes(db_stub):
    lead = _fake_lead(stage=LeadStage.NEW)
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    await svc.add_activity(
        lead.id,
        activity_type=LeadActivityType.CONTACTED,
        channel="whatsapp",
        summary="Sent intro message",
        actor_user_id=uuid4(),
    )
    assert lead.stage == LeadStage.CONTACTED
    assert lead.first_contacted_at is not None
    assert lead.last_contacted_at is not None


@pytest.mark.asyncio
async def test_note_activity_does_not_change_stage(db_stub):
    lead = _fake_lead(stage=LeadStage.QUALIFIED)
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    await svc.add_activity(
        lead.id,
        activity_type=LeadActivityType.NOTE,
        channel=None,
        summary="Mentioned they have a wedding in 3 months",
        actor_user_id=uuid4(),
    )
    assert lead.stage == LeadStage.QUALIFIED


@pytest.mark.asyncio
async def test_invalid_activity_type_rejected(db_stub):
    lead = _fake_lead()
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    with pytest.raises(LeadError, match="invalid activity_type"):
        await svc.add_activity(lead.id, activity_type="WHATEVER", channel=None, summary=None, actor_user_id=None)


# ─── Update ────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_update_owner_records_activity(db_stub):
    old_owner = uuid4()
    new_owner = uuid4()
    lead = _fake_lead(owner_id=old_owner)
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    await svc.update_lead(
        lead.id,
        actor_user_id=uuid4(),
        owner_id=new_owner,
    )
    # New owner persisted.
    assert lead.owner_id == new_owner
    # An activity row was added (db.add was called for at least one LeadActivity).
    added = [c.args[0] for c in db_stub.add.call_args_list]
    activity_types = [getattr(a, "activity_type", None) for a in added]
    assert LeadActivityType.ASSIGNED in activity_types


@pytest.mark.asyncio
async def test_update_skips_none_values(db_stub):
    """PATCH semantics: None means 'do not change', not 'set to NULL'."""
    lead = _fake_lead(full_name="Original Name", email="orig@example.com")
    db_stub.get.return_value = lead
    svc = LeadService(db_stub)
    await svc.update_lead(
        lead.id,
        actor_user_id=uuid4(),
        full_name=None,
        email="new@example.com",
    )
    assert lead.full_name == "Original Name"
    assert lead.email == "new@example.com"
