"""S16.6 — Plug-the-gaps unit tests.

Covers:
  * SegmentPreviewRequest schema validation
  * preview_adhoc_rules invalid-rules behaviour (returns 0, not raise)
  * clone_campaign field-level copy semantics
  * TestSendRequest/Response schema parsing
"""
from __future__ import annotations

import datetime as _dt
import uuid
from types import SimpleNamespace

import pytest

from app.schemas.marketing import SegmentPreview, SegmentPreviewRequest


# ── Ad-hoc segment preview ──────────────────────────────────────────────────


def test_preview_request_empty_rules_legal():
    """Empty rules is a legal request — means "match every active
    patient", same as the GET path."""
    payload = SegmentPreviewRequest(rules=[])
    assert payload.rules == []
    assert payload.sample_size == 10  # default


def test_preview_request_sample_size_bounds():
    SegmentPreviewRequest(rules=[], sample_size=0)   # zero = count only
    SegmentPreviewRequest(rules=[], sample_size=25)  # max
    with pytest.raises(Exception):
        SegmentPreviewRequest(rules=[], sample_size=-1)
    with pytest.raises(Exception):
        SegmentPreviewRequest(rules=[], sample_size=26)


def test_preview_response_segment_id_optional():
    """For the POST (ad-hoc) flow there's no segment to point at."""
    p = SegmentPreview(member_count=42, sample=[])
    assert p.segment_id is None
    assert p.member_count == 42


# ── preview_adhoc_rules error handling ─────────────────────────────────────


@pytest.mark.asyncio
async def test_preview_adhoc_invalid_rules_returns_zero():
    """A malformed rule (unknown field) should NOT raise — the UI sends
    many requests as the user types and a 500 mid-edit would be noisy.
    Instead return a quiet zero count."""
    from app.services import marketing_campaigns as mc_svc

    # Session isn't touched because the validator catches the error
    # before any DB call. We can pass None as a sentinel.
    result = await mc_svc.preview_adhoc_rules(
        session=None,  # type: ignore[arg-type]
        branch_id=uuid.uuid4(),
        rules=[{"field": "made_up_field", "op": "eq", "value": 1}],
    )
    assert result == {"segment_id": None, "member_count": 0, "sample": []}


# ── clone_campaign field copy ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_clone_campaign_copies_editable_fields_resets_status():
    """The clone is a DRAFT, has cleared dates, but otherwise mirrors
    the source. Verified without a DB by stubbing the session."""
    from app.db.models.marketing import MarketingCampaign
    from app.services import marketing_campaigns as mc_svc

    captured: dict = {}

    class _Session:
        def add(self, obj):
            captured["obj"] = obj
        async def flush(self):
            captured["flushed"] = True

    src = MarketingCampaign(
        branch_id          = uuid.uuid4(),
        name               = "Lead nurture warm",
        description        = "intro funnel",
        status             = "ACTIVE",
        audience_kind      = "TRIGGER_ONLY",
        audience_ref_id    = None,
        trigger_kind       = "EVENT",
        trigger_config     = {"event_name": "lead.score_bucket_crossed"},
        steps              = [{"step_index": 0, "channel": "whatsapp"}],
        max_per_day        = 200,
        quiet_hours_start  = 9,
        quiet_hours_end    = 21,
        throttle_days      = 14,
        start_at           = _dt.datetime(2026, 1, 1, tzinfo=_dt.timezone.utc),
        end_at             = _dt.datetime(2026, 6, 30, tzinfo=_dt.timezone.utc),
        sent_today_count   = 42,
    )

    new_user = uuid.uuid4()
    clone = await mc_svc.clone_campaign(
        _Session(),  # type: ignore[arg-type]
        src,
        created_by=new_user,
    )

    assert clone is captured["obj"]
    assert clone.name == "Lead nurture warm (copy)"
    assert clone.status == "DRAFT"
    assert clone.start_at is None
    assert clone.end_at is None
    assert clone.branch_id == src.branch_id
    assert clone.created_by == new_user
    assert clone.steps == src.steps
    assert clone.steps is not src.steps           # shallow copy of list
    assert clone.steps[0] is not src.steps[0]     # and of each dict
    assert clone.trigger_config == src.trigger_config
    assert clone.trigger_config is not src.trigger_config


@pytest.mark.asyncio
async def test_clone_campaign_custom_name():
    from app.db.models.marketing import MarketingCampaign
    from app.services import marketing_campaigns as mc_svc

    class _Session:
        def add(self, _): pass
        async def flush(self): pass

    src = MarketingCampaign(
        branch_id     = uuid.uuid4(),
        name          = "Original",
        status        = "ACTIVE",
        audience_kind = "TRIGGER_ONLY",
        trigger_kind  = "EVENT",
        trigger_config = {},
        steps         = [],
        max_per_day   = 100,
        quiet_hours_start = 9,
        quiet_hours_end   = 21,
        throttle_days = 7,
    )
    clone = await mc_svc.clone_campaign(
        _Session(),  # type: ignore[arg-type]
        src,
        new_name="Q2 push",
    )
    assert clone.name == "Q2 push"


# ── TestSendRequest schema ────────────────────────────────────────────────


def test_test_send_request_step_index_bounds():
    from app.api.v1.marketing import TestSendRequest
    TestSendRequest(step_index=0)
    TestSendRequest(step_index=4)
    with pytest.raises(Exception):
        TestSendRequest(step_index=-1)
    with pytest.raises(Exception):
        TestSendRequest(step_index=5)


def test_test_send_request_defaults():
    from app.api.v1.marketing import TestSendRequest
    r = TestSendRequest(step_index=0)
    assert r.to_user is True
    assert r.variant_id is None
    assert r.to_channel is None
    assert r.to_phone is None
    assert r.to_email is None
