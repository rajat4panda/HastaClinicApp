"""Integration test: ``NoShowFeeService.process_no_show`` round-trip (P5-03).

Scenarios pinned
----------------
1. **Captured deposit + 50% policy** — splits 50/50, status PENDING.
2. **No deposit captured** — forfeiture row is still created (audit
   trail), money is zero, status NOT_REQUIRED, no refund task.
3. **100% forfeit** — status NOT_REQUIRED, no refund task. Critical:
   we still create a row so reporting can count "rules applied".
4. **Idempotent re-call** — second invocation returns the same row,
   ``is_new=False``.

Why SQLite in-memory
--------------------
Same convention as ``tests/integration/test_webhook_idempotency.py``
and ``tests/integration/test_event_bus_e2e.py``: the patch-authoring
environment doesn't have Postgres, and the behaviours we're verifying
(money math, idempotency via UNIQUE) are honoured identically by
SQLite. The Postgres-specific migration runs in CI's
``migrate-check`` job.
"""
from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
from typing import AsyncIterator

import pytest
from sqlalchemy import (
    Column, DateTime, ForeignKey, Integer, Numeric, String, Text,
    create_engine, func,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncSession, async_sessionmaker, create_async_engine,
)
from sqlalchemy.orm import declarative_base, relationship


# ── Mirror tables ───────────────────────────────────────────────────────────
# As in the P5-01 test, we mirror the production schema with portable
# column types so the test runs on SQLite. The shape matches what the
# service queries.

TestBase = declarative_base()


class _Branch(TestBase):
    __tablename__ = "branches"
    id   = Column(String, primary_key=True)
    name = Column(String, default="Test Branch")
    deposit_forfeiture_pct = Column(Numeric(5, 2), nullable=True)


class _Patient(TestBase):
    __tablename__ = "patients"
    id        = Column(String, primary_key=True)
    full_name = Column(String, default="Test Patient")
    phone     = Column(String, nullable=True)
    email     = Column(String, nullable=True)


class _Appointment(TestBase):
    __tablename__ = "appointments"
    id         = Column(String, primary_key=True)
    branch_id  = Column(String, ForeignKey("branches.id"))
    patient_id = Column(String, ForeignKey("patients.id"))


class _PaymentIntent(TestBase):
    __tablename__ = "payment_intents"
    id                 = Column(String, primary_key=True)
    branch_id          = Column(String, nullable=False)
    purpose            = Column(String, nullable=False)
    appointment_id     = Column(String, nullable=True)
    invoice_id         = Column(String, nullable=True)
    customer_id        = Column(String, nullable=True)
    patient_id         = Column(String, nullable=True)
    amount             = Column(Numeric(14, 2), nullable=False)
    amount_paise       = Column(Integer, nullable=False, default=0)
    currency           = Column(String(3), nullable=False, default="INR")
    gateway_order_id   = Column(String(100), nullable=True)
    gateway_payment_id = Column(String(100), nullable=True)
    status             = Column(String, nullable=False)
    created_at         = Column(DateTime, default=datetime.utcnow)


class _Forfeiture(TestBase):
    __tablename__ = "appointment_deposit_forfeitures"
    id                  = Column(String, primary_key=True)
    appointment_id      = Column(String, ForeignKey("appointments.id"),
                                 nullable=False, unique=True)
    payment_intent_id   = Column(String, nullable=True)
    branch_id           = Column(String, nullable=False)
    patient_id          = Column(String, nullable=False)
    forfeit_pct_applied = Column(Numeric(5, 2), nullable=False)
    policy_source       = Column(String(20), nullable=False)
    deposit_amount      = Column(Numeric(10, 2), nullable=False)
    forfeited_amount    = Column(Numeric(10, 2), nullable=False)
    refundable_amount   = Column(Numeric(10, 2), nullable=False)
    refund_status       = Column(String, nullable=False)
    gateway_refund_id   = Column(String(100), nullable=True)
    refund_attempted_at = Column(DateTime, nullable=True)
    refund_completed_at = Column(DateTime, nullable=True)
    refund_error        = Column(Text, nullable=True)
    retry_count         = Column(Integer, nullable=False, default=0)
    created_at          = Column(DateTime, default=datetime.utcnow)
    updated_at          = Column(DateTime, default=datetime.utcnow)


# ── Session factory fixture ─────────────────────────────────────────────────

@pytest.fixture
async def session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(TestBase.metadata.create_all)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    @asynccontextmanager
    async def factory():
        async with SessionLocal() as s:
            yield s
    yield factory
    await engine.dispose()


# ── Seed helper ─────────────────────────────────────────────────────────────

async def _seed(
    factory,
    *,
    branch_pct: Decimal | None,
    deposit_amount: Decimal | None,           # None ⇒ no PaymentIntent
    intent_status: str = "CAPTURED",
):
    """Returns (branch_id, patient_id, appointment_id, intent_id)."""
    branch_id      = str(uuid.uuid4())
    patient_id     = str(uuid.uuid4())
    appointment_id = str(uuid.uuid4())
    intent_id      = str(uuid.uuid4()) if deposit_amount is not None else None

    async with factory() as session:
        session.add(_Branch(id=branch_id, deposit_forfeiture_pct=branch_pct))
        session.add(_Patient(id=patient_id))
        session.add(_Appointment(
            id=appointment_id, branch_id=branch_id, patient_id=patient_id,
        ))
        if deposit_amount is not None:
            session.add(_PaymentIntent(
                id=intent_id,
                branch_id=branch_id,
                purpose="APPOINTMENT_DEPOSIT",
                appointment_id=appointment_id,
                patient_id=patient_id,
                amount=deposit_amount,
                amount_paise=int(deposit_amount * 100),
                gateway_payment_id="pay_test_xyz",
                status=intent_status,
            ))
        await session.commit()

    return branch_id, patient_id, appointment_id, intent_id


# ── Service factory ─────────────────────────────────────────────────────────
# Build a service whose model imports point at our mirror classes.
# The simplest hook is monkeypatching the model module-level imports.

@pytest.fixture
def patched_service(monkeypatch):
    """Make the service use the mirror tables.

    The service imports models at module load. We swap them with the
    mirror classes here, then yield a factory that constructs a
    service against an open session.
    """
    import app.services.no_show_fee_service as svc_mod

    monkeypatch.setattr(svc_mod, "Appointment",   _Appointment)
    monkeypatch.setattr(svc_mod, "Branch",        _Branch)
    monkeypatch.setattr(svc_mod, "PaymentIntent", _PaymentIntent)
    monkeypatch.setattr(
        svc_mod, "AppointmentDepositForfeiture", _Forfeiture,
    )

    # The service compares PaymentIntent.purpose / .status against the
    # production enums. Our mirror stores plain strings. Patch the enum
    # references the service uses for comparison.
    class _PIPurpose:
        APPOINTMENT_DEPOSIT = "APPOINTMENT_DEPOSIT"
    class _PIStatus:
        CAPTURED = "CAPTURED"
    monkeypatch.setattr(svc_mod, "PaymentIntentPurpose", _PIPurpose)
    monkeypatch.setattr(svc_mod, "PaymentIntentStatus",  _PIStatus)

    from app.services.no_show_fee_service import NoShowFeeService
    return NoShowFeeService


# ── 1. Captured deposit + 50% policy ───────────────────────────────────────

@pytest.mark.asyncio
async def test_50pct_policy_with_captured_deposit(session_factory, patched_service):
    branch_id, patient_id, appt_id, intent_id = await _seed(
        session_factory,
        branch_pct=Decimal("50"),
        deposit_amount=Decimal("500.00"),
    )

    async with session_factory() as session:
        svc = patched_service(session)
        decision = await svc.process_no_show(uuid.UUID(appt_id))
        await session.commit()

    assert decision.is_new                is True
    assert decision.deposit_paid          is True
    assert decision.deposit_amount        == Decimal("500.00")
    assert decision.forfeited_amount      == Decimal("250.00")
    assert decision.refundable_amount     == Decimal("250.00")
    # Round-trip from str-back-to-Decimal — value preserved
    assert decision.forfeit_pct_applied   == Decimal("50")
    assert decision.refund_status.value   == "PENDING"
    assert decision.payment_intent_id     is not None


# ── 2. No deposit captured ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_no_deposit_still_creates_audit_row(session_factory, patched_service):
    """Patient was a walk-in / no deposit collected — we still record
    the no-show, just with zero money. Reporting needs the row."""
    _, _, appt_id, _ = await _seed(
        session_factory,
        branch_pct=Decimal("50"),
        deposit_amount=None,           # no PaymentIntent at all
    )

    async with session_factory() as session:
        svc = patched_service(session)
        decision = await svc.process_no_show(uuid.UUID(appt_id))
        await session.commit()

    assert decision.is_new              is True
    assert decision.deposit_paid        is False
    assert decision.deposit_amount      == Decimal("0.00")
    assert decision.forfeited_amount    == Decimal("0.00")
    assert decision.refundable_amount   == Decimal("0.00")
    assert decision.refund_status.value == "NOT_REQUIRED"
    assert decision.payment_intent_id   is None


# ── 3. 100% forfeit ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_full_forfeit_records_zero_refundable(session_factory, patched_service):
    _, _, appt_id, _ = await _seed(
        session_factory,
        branch_pct=Decimal("100"),
        deposit_amount=Decimal("750.00"),
    )

    async with session_factory() as session:
        svc = patched_service(session)
        decision = await svc.process_no_show(uuid.UUID(appt_id))
        await session.commit()

    assert decision.deposit_amount      == Decimal("750.00")
    assert decision.forfeited_amount    == Decimal("750.00")
    assert decision.refundable_amount   == Decimal("0.00")
    # Refund pipeline correctly stays NOT_REQUIRED for 100% forfeit.
    assert decision.refund_status.value == "NOT_REQUIRED"


# ── 4. Idempotency on re-call ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_second_call_returns_same_row_with_is_new_false(
    session_factory, patched_service,
):
    _, _, appt_id, _ = await _seed(
        session_factory,
        branch_pct=Decimal("50"),
        deposit_amount=Decimal("400.00"),
    )

    async with session_factory() as session:
        svc      = patched_service(session)
        first    = await svc.process_no_show(uuid.UUID(appt_id))
        await session.commit()

    async with session_factory() as session:
        svc      = patched_service(session)
        second   = await svc.process_no_show(uuid.UUID(appt_id))
        await session.commit()

    assert first.is_new           is True
    assert second.is_new          is False
    # Same row identity — UUID matches.
    assert first.forfeiture_id    == second.forfeiture_id
    # Money figures unchanged across the second call.
    assert second.forfeited_amount  == first.forfeited_amount
    assert second.refundable_amount == first.refundable_amount


# ── 5. Branch-builtin fallback ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_branch_with_null_pct_uses_builtin_fallback(
    session_factory, patched_service,
):
    """No branch policy set → 50% built-in. Sanity check the integration."""
    _, _, appt_id, _ = await _seed(
        session_factory,
        branch_pct=None,                 # no branch policy
        deposit_amount=Decimal("1000.00"),
    )

    async with session_factory() as session:
        svc = patched_service(session)
        decision = await svc.process_no_show(uuid.UUID(appt_id))
        await session.commit()

    assert decision.policy_source.value == "BUILTIN"
    assert decision.forfeit_pct_applied  == Decimal("50.00")
    assert decision.forfeited_amount     == Decimal("500.00")
    assert decision.refundable_amount    == Decimal("500.00")
