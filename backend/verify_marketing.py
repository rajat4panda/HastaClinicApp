#!/usr/bin/env python3
"""
S16 marketing automation — post-deploy verification harness.

Exercises the static parts of the engine that don't need a DB connection.
Run after pulling a snapshot to confirm imports + structure are intact.

Usage:
  cd backend && python verify_marketing.py
"""
from __future__ import annotations

import sys
import uuid

SUCCESS = "✅"
FAIL    = "❌"
WARN    = "⚠ "

passed = 0
failed = 0
warnings = 0


def check(name: str, fn):
    global passed, failed
    try:
        fn()
        print(f"  {SUCCESS} {name}")
        passed += 1
    except AssertionError as e:
        print(f"  {FAIL} {name}: {e}")
        failed += 1
    except Exception as e:
        print(f"  {FAIL} {name}: {type(e).__name__}: {e}")
        failed += 1


def warn(msg: str):
    global warnings
    print(f"  {WARN} {msg}")
    warnings += 1


# ── 1. Migration file exists ────────────────────────────────────────────────
print("\n── Migration 071 ──────────────────────────────")
def _mig_present():
    import pathlib
    p = pathlib.Path("alembic/versions/071_marketing_automation.py")
    assert p.exists(), "migration file missing"
    text = p.read_text()
    for tbl in [
        "marketing_segments", "marketing_static_lists",
        "marketing_static_list_members", "marketing_campaigns",
        "campaign_enrollments", "campaign_sends",
        "campaign_engagement", "campaign_conversions",
    ]:
        assert tbl in text, f"missing table: {tbl}"
    for col in ["marketing_campaigns_enabled", "marketing_email_opted_out",
                "marketing_sms_opted_out"]:
        assert col in text, f"missing column: {col}"
check("migration 071 defines all 8 tables + 3 toggle columns", _mig_present)


# ── 2. Models import ───────────────────────────────────────────────────────
print("\n── SQLAlchemy models ──────────────────────────")
def _models():
    from app.db.models import (
        MarketingSegment, MarketingStaticList, MarketingStaticListMember,
        MarketingCampaign, CampaignEnrollment, CampaignSend,
        CampaignEngagement, CampaignConversion,
    )
    assert all([
        MarketingSegment.__tablename__ == "marketing_segments",
        MarketingStaticList.__tablename__ == "marketing_static_lists",
        MarketingCampaign.__tablename__ == "marketing_campaigns",
        CampaignEnrollment.__tablename__ == "campaign_enrollments",
        CampaignSend.__tablename__ == "campaign_sends",
        CampaignConversion.__tablename__ == "campaign_conversions",
    ])
check("models import + tablenames match migration", _models)

def _enums():
    from app.db.models import (
        CampaignStatus, AudienceKind, TriggerKind,
        EnrollmentStatus, EnrollmentSource,
        SendChannel, SendStatus, EngagementKind, ConversionKind,
    )
    assert SendChannel.SMS.value == "sms"
    assert "REPLIED" in {e.value for e in EngagementKind}
    assert {e.value for e in CampaignStatus} == {"DRAFT", "ACTIVE", "PAUSED", "ARCHIVED"}
check("enum values match migration CHECK constraints", _enums)


# ── 3. Pydantic schemas ────────────────────────────────────────────────────
print("\n── Pydantic schemas ───────────────────────────")
def _schemas():
    from app.schemas.marketing import CampaignCreate
    payload = {
        "name": "Test", "audience_kind": "TRIGGER_ONLY",
        "trigger_kind": "EVENT",
        "trigger_config": {"event_name": "lead.score_bucket_crossed"},
        "steps": [
            {"step_index": 0, "delay_hours": 0, "channel": "whatsapp",
             "variants": [{"variant_id": "_", "template_key": "lead_nurture_warm_1"}],
             "sms_fallback": True},
            {"step_index": 1, "delay_hours": 72, "channel": "whatsapp",
             "variants": [
                 {"variant_id": "A", "template_key": "lead_nurture_warm_2", "weight": 1},
                 {"variant_id": "B", "template_key": "lead_nurture_warm_3", "weight": 1},
             ],
             "skip_if_engaged": True},
        ],
    }
    c = CampaignCreate(**payload)
    assert len(c.steps) == 2
    assert len(c.steps[1].variants) == 2
check("CampaignCreate accepts a 2-step drip with A/B on step 1", _schemas)


# ── 4. Templates ───────────────────────────────────────────────────────────
print("\n── Template registry ──────────────────────────")
def _templates():
    from app.services.marketing_templates import (
        list_templates, get_template, template_keys,
    )
    keys = template_keys()
    assert len(keys) == 10, f"expected 10 templates, got {len(keys)}"

    expected = {
        "birthday_greeting",
        "lapsed_winback_intro", "lapsed_winback_followup",
        "lead_nurture_warm_1", "lead_nurture_warm_2", "lead_nurture_warm_3",
        "package_renewal_80pct", "rec_high_confidence",
        "festival_promo", "sms_fallback_generic",
    }
    missing = expected - set(keys)
    assert not missing, f"missing templates: {missing}"
check("10 seed templates registered with expected keys", _templates)


def _template_render():
    from app.services.marketing_templates import get_template
    ctx = {
        "patient_name": "Priya", "clinic_name": "HASTA Cochin",
        "discount_code": "BDAY15", "expiry_date": "31 Dec",
    }
    t = get_template("birthday_greeting")
    for ch in t.channels:
        msg = t.render(ch, ctx)
        assert msg.body, f"empty body on {ch}"
        if ch == "email":
            assert msg.subject, "email missing subject"
check("birthday_greeting renders on all 3 channels", _template_render)


# ── 5. Variant picker ──────────────────────────────────────────────────────
print("\n── Dispatcher variant picker ──────────────────")
def _variant_deterministic():
    from app.services.marketing_dispatcher import _pick_variant
    vs = [
        {"variant_id": "A", "template_key": "a", "weight": 1},
        {"variant_id": "B", "template_key": "b", "weight": 1},
    ]
    eid = uuid.uuid4()
    picks = {_pick_variant(vs, eid, 0)[0] for _ in range(50)}
    assert len(picks) == 1, f"non-deterministic: {picks}"
check("variant picker deterministic per (enrollment, step)", _variant_deterministic)


def _variant_distribution():
    from app.services.marketing_dispatcher import _pick_variant
    vs = [
        {"variant_id": "A", "template_key": "a", "weight": 3},
        {"variant_id": "B", "template_key": "b", "weight": 1},
    ]
    counts = {"A": 0, "B": 0}
    for _ in range(4000):
        counts[_pick_variant(vs, uuid.uuid4(), 0)[0]] += 1
    a_pct = counts["A"] / 4000
    assert 0.72 < a_pct < 0.78, f"3:1 split off: {a_pct:.2f}"
check("weighted 3:1 split ~75/25 over 4000 trials", _variant_distribution)


# ── 6. Segment rule validator ──────────────────────────────────────────────
print("\n── Segment validator ──────────────────────────")
def _segment_validates():
    from app.services.marketing_segments import validate_rules
    validate_rules([
        {"field": "lead_score", "op": "gte", "value": 80},
        {"field": "last_appointment_days_ago", "op": "between", "value": [90, 365]},
        {"field": "service_category_history", "op": "contains",
         "value": ["LASER"]},
    ])
check("validator accepts the canonical HCOS rule set", _segment_validates)


def _segment_rejects():
    from app.services.marketing_segments import (
        SegmentEvaluationError, validate_rules,
    )
    try:
        validate_rules([{"field": "is_active", "op": "gt", "value": True}])
        assert False, "should have raised"
    except SegmentEvaluationError:
        pass
check("validator rejects bool field with numeric op", _segment_rejects)


# ── 7. Event handler registration ──────────────────────────────────────────
print("\n── Event handlers registered ──────────────────")
def _handlers():
    from unittest.mock import MagicMock
    from app.automation.event_handlers import register as register_all
    from app.events.types import EventName

    dispatcher = MagicMock()
    register_all(dispatcher)
    calls = dispatcher.subscribe.call_args_list

    # campaign_enroller must subscribe to three events
    enroller_names = {
        c.args[1].__name__ for c in calls
        if c.args[1].__module__ == "app.automation.campaign_enroller"
    }
    expected_enroller = {
        "handle_lead_score_crossed",
        "handle_package_80_used",
        "handle_recommendation_generated",
    }
    missing = expected_enroller - enroller_names
    assert not missing, f"missing enroller handlers: {missing}"

    # campaign_conversion must subscribe to invoice.finalized
    conv_subs = [
        c for c in calls
        if c.args[0] == EventName.INVOICE_FINALIZED
        and c.args[1].__module__ == "app.automation.campaign_conversion"
    ]
    assert conv_subs, "conversion handler not subscribed to INVOICE_FINALIZED"
check("campaign_enroller wired to 3 events + conversion wired to INVOICE_FINALIZED",
      _handlers)


# ── 8. API router mounted ──────────────────────────────────────────────────
print("\n── HTTP router ────────────────────────────────")
def _api_router():
    # Importing app.main pulls in every router (and every third-party
    # client). Instead, import only the marketing routers and check
    # their declared routes — that's what we actually shipped in S16.
    from app.api.v1.marketing import router, branch_router
    main_paths   = {r.path for r in router.routes}
    branch_paths = {r.path for r in branch_router.routes}

    expected_main = {
        "/marketing/segments/{segment_id}",
        "/marketing/segments/{segment_id}/preview",
        "/marketing/lists/{list_id}/members",
        "/marketing/campaigns/{campaign_id}",
        "/marketing/campaigns/{campaign_id}/activate",
        "/marketing/campaigns/{campaign_id}/pause",
        "/marketing/campaigns/{campaign_id}/archive",
        "/marketing/campaigns/{campaign_id}/performance",
        "/marketing/templates",
    }
    expected_branch = {
        "/branches/{branch_id}/marketing/segments",
        "/branches/{branch_id}/marketing/lists",
        "/branches/{branch_id}/marketing/campaigns",
    }
    missing_main   = expected_main   - main_paths
    missing_branch = expected_branch - branch_paths
    assert not missing_main,   f"missing on /marketing router: {missing_main}"
    assert not missing_branch, f"missing on /branches router: {missing_branch}"
check("router exposes all S16 endpoints under /api/v1", _api_router)


# ── 9. SendGrid + WABA webhook handlers ────────────────────────────────────
print("\n── Webhook handlers ───────────────────────────")
def _webhooks():
    from app.comms.router import (
        _waba_to_engagement_kind, _sendgrid_event_to_kind,
    )
    assert _waba_to_engagement_kind("read") == "READ"
    assert _waba_to_engagement_kind("delivered") == "DELIVERED"
    assert _sendgrid_event_to_kind("open") == "READ"
    assert _sendgrid_event_to_kind("click") == "CLICKED"
    assert _sendgrid_event_to_kind("bounce") == "BOUNCED"
    assert _sendgrid_event_to_kind("processed") is None  # not engagement
check("WABA + SendGrid event mapping wired", _webhooks)


# ── 10. Beat schedule ──────────────────────────────────────────────────────
print("\n── Beat schedule ──────────────────────────────")
def _beat():
    from app.worker import celery_app
    sched = celery_app.conf.beat_schedule
    expected = {
        "marketing-process-due-steps",
        "marketing-scan-birthdays",
        "marketing-cron-segment-refresh",
    }
    missing = expected - set(sched.keys())
    assert not missing, f"missing Beat entries: {missing}"
check("3 Beat schedules registered (process_due, birthdays, cron_refresh)", _beat)


# ── Summary ────────────────────────────────────────────────────────────────
print()
print(f"━━━ {passed} passed · {failed} failed · {warnings} warnings ━━━")
sys.exit(0 if failed == 0 else 1)
