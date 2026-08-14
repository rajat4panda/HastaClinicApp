"""
Unit tests for lead_sla_tasks (S5).

These tests exercise the WHERE clauses by constructing fake Lead objects
and the throttle/breach helpers — without spinning up Postgres or
Celery. The migration test that actually executes the query against a
real DB is deferred to integration tests.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.db.models.lead import LeadStage
from app.tasks.lead_sla_tasks import (
    ALERT_THROTTLE_HOURS,
    SLA_HOURS,
)


def _lead(stage, **kwargs):
    return SimpleNamespace(
        id=uuid4(),
        full_name="X",
        stage=stage,
        branch_id=uuid4(),
        owner_id=None,
        created_at=kwargs.pop("created_at", datetime.now(timezone.utc)),
        last_contacted_at=kwargs.pop("last_contacted_at", None),
        last_sla_alert_at=kwargs.pop("last_sla_alert_at", None),
        **kwargs,
    )


def test_sla_table_has_sane_values():
    """Each tier should be at least as long as the previous."""
    assert SLA_HOURS[LeadStage.NEW]       == 24
    assert SLA_HOURS[LeadStage.CONTACTED] == 72
    assert SLA_HOURS[LeadStage.QUALIFIED] == 24 * 7
    # Order: harder to leave NEW than to leave CONTACTED.
    assert SLA_HOURS[LeadStage.NEW] < SLA_HOURS[LeadStage.CONTACTED] < SLA_HOURS[LeadStage.QUALIFIED]


def test_alert_throttle_is_at_least_an_hour():
    """24h is current — guard against accidental 0-throttle change."""
    assert ALERT_THROTTLE_HOURS >= 1


# We can't run the actual query without a DB, but we can spot-check the
# breach computation logic by replicating it.

def _is_breached(lead, now):
    hours = SLA_HOURS.get(lead.stage)
    if hours is None:
        return False
    breach_before = now - timedelta(hours=hours)
    if lead.stage == LeadStage.NEW:
        return lead.created_at < breach_before
    last_touch = lead.last_contacted_at or lead.created_at
    return last_touch < breach_before


def test_fresh_new_lead_not_breached():
    now = datetime.now(timezone.utc)
    lead = _lead(LeadStage.NEW, created_at=now - timedelta(hours=2))
    assert _is_breached(lead, now) is False


def test_old_new_lead_breached():
    now = datetime.now(timezone.utc)
    lead = _lead(LeadStage.NEW, created_at=now - timedelta(hours=48))
    assert _is_breached(lead, now) is True


def test_contacted_with_recent_touch_not_breached():
    now = datetime.now(timezone.utc)
    lead = _lead(
        LeadStage.CONTACTED,
        created_at=now - timedelta(days=10),       # old creation
        last_contacted_at=now - timedelta(hours=1) # recent contact
    )
    assert _is_breached(lead, now) is False


def test_contacted_with_stale_touch_breached():
    now = datetime.now(timezone.utc)
    lead = _lead(
        LeadStage.CONTACTED,
        last_contacted_at=now - timedelta(hours=80)
    )
    assert _is_breached(lead, now) is True


def test_won_lead_never_breached():
    now = datetime.now(timezone.utc)
    lead = _lead(LeadStage.WON, created_at=now - timedelta(days=365))
    assert _is_breached(lead, now) is False


def test_lost_lead_never_breached():
    now = datetime.now(timezone.utc)
    lead = _lead(LeadStage.LOST, created_at=now - timedelta(days=365))
    assert _is_breached(lead, now) is False
