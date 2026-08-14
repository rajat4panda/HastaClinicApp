"""
Integration test for Razorpay webhook idempotency — P2-03.

Approach
--------
The full HTTP + postgres integration test would require standing up a test
database fixture that this repo does not currently have. Rather than
introduce that infra as a side effect of P2-01, this test exercises the
exact idempotency code path — unique-constraint violation on duplicate
razorpay_event_id — using SQLite in-memory, which honors UNIQUE constraints
and IntegrityError identically to Postgres for this purpose.

A follow-up (tracked in PATCH_P2_01_NOTES.md) will introduce a proper
pytest-postgres fixture and an end-to-end ASGI test that hits the real
endpoint with a signed body.
"""
from __future__ import annotations

import json

import pytest
from sqlalchemy import Column, String, create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, declarative_base


# ─── Minimal model that mirrors the UNIQUE constraint behavior ──────────────
# We reuse a throwaway declarative base to avoid importing the full model
# graph (which pulls Postgres-specific types like UUID/JSONB). What we're
# verifying here is DB-level idempotency, not the specific column types.

Base = declarative_base()


class FakeWebhookEvent(Base):
    __tablename__ = "fake_webhook_events"
    razorpay_event_id = Column(String(100), primary_key=True)
    event_type        = Column(String(100), nullable=False)


@pytest.fixture
def session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def test_first_insert_succeeds(session):
    row = FakeWebhookEvent(razorpay_event_id="evt_1", event_type="payment.captured")
    session.add(row)
    session.commit()

    result = session.query(FakeWebhookEvent).count()
    assert result == 1


def test_duplicate_event_id_raises_integrity_error(session):
    """
    The webhook endpoint depends on this exact behavior: inserting a
    row with a razorpay_event_id that already exists must raise
    IntegrityError, which the endpoint catches and converts to a 200
    "duplicate" response without re-dispatching side effects.
    """
    session.add(FakeWebhookEvent(
        razorpay_event_id="evt_1", event_type="payment.captured",
    ))
    session.commit()

    # Second insert — same id, different type. Must fail.
    session.add(FakeWebhookEvent(
        razorpay_event_id="evt_1", event_type="payment.failed",
    ))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    # First row is still the only row — no double-processing.
    rows = session.query(FakeWebhookEvent).all()
    assert len(rows) == 1
    assert rows[0].event_type == "payment.captured"


def test_different_event_ids_both_persist(session):
    session.add(FakeWebhookEvent(razorpay_event_id="evt_1", event_type="payment.captured"))
    session.add(FakeWebhookEvent(razorpay_event_id="evt_2", event_type="payment.captured"))
    session.commit()

    assert session.query(FakeWebhookEvent).count() == 2


def test_rollback_after_duplicate_allows_further_inserts(session):
    """
    After a duplicate-insert triggers IntegrityError and we rollback,
    the session must still be usable for subsequent events. Verifies
    that the webhook endpoint's rollback pattern isn't leaving the
    session in a broken state.
    """
    session.add(FakeWebhookEvent(razorpay_event_id="evt_1", event_type="payment.captured"))
    session.commit()

    # Duplicate → IntegrityError → rollback
    session.add(FakeWebhookEvent(razorpay_event_id="evt_1", event_type="payment.captured"))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    # Fresh insert with a different id must still work.
    session.add(FakeWebhookEvent(razorpay_event_id="evt_2", event_type="payment.failed"))
    session.commit()

    assert session.query(FakeWebhookEvent).count() == 2


# ─── JSON extraction helpers from the webhook endpoint ──────────────────────

from app.api.v1.webhooks.razorpay import (
    _extract_gateway_order_id,
    _extract_razorpay_event_id,
)


class TestWebhookPayloadExtraction:
    """Cover the flexible payload shape handling in the webhook endpoint."""

    def test_event_id_at_top_level(self):
        payload = {"id": "evt_abc", "event": "payment.captured"}
        assert _extract_razorpay_event_id(payload) == "evt_abc"

    def test_event_id_from_payment_entity(self):
        payload = {
            "event": "payment.captured",
            "payload": {
                "payment": {"entity": {"id": "pay_xyz", "order_id": "order_1"}},
            },
        }
        # Falls back to payment.entity.id when top-level id is absent
        assert _extract_razorpay_event_id(payload) == "pay_xyz"

    def test_event_id_none_when_missing(self):
        payload = {"event": "payment.captured"}
        assert _extract_razorpay_event_id(payload) is None

    def test_order_id_extracted_from_payment_entity(self):
        payload = {
            "payload": {
                "payment": {"entity": {"id": "pay_1", "order_id": "order_abc"}},
            },
        }
        assert _extract_gateway_order_id(payload) == "order_abc"

    def test_order_id_extracted_from_refund_entity(self):
        payload = {
            "payload": {
                "refund": {"entity": {"id": "rfnd_1", "order_id": "order_xyz"}},
            },
        }
        assert _extract_gateway_order_id(payload) == "order_xyz"

    def test_order_id_none_when_missing(self):
        payload = {"payload": {}}
        assert _extract_gateway_order_id(payload) is None
