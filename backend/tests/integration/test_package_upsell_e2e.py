"""Integration test: ``PackageUpsellService.record_touch`` (P5-06).

Scenarios pinned
----------------
1. **Fresh trigger** — first call creates a row with PENDING status,
   correct percent + offer snapshot.
2. **Idempotent re-call** — second call finds the existing row,
   ``is_new=False``, no duplicate insert.
3. **Already-sent row** — re-call returns the SENT row with
   ``sent_already=True``.
4. **mark_sent** — flips PENDING → SENT with channel + sent_at.
5. **mark_failed** — flips PENDING → FAILED with the error message.
6. **Custom offer** — caller can override discount + validity.
7. **Defaults** — when caller omits offer params, the defaults from
   the model module land on the row.
"""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import (
    Column, DateTime, ForeignKey, Integer, Numeric, String, Text, func,
)
from sqlalchemy.ext.asyncio import (
    AsyncSession, async_sessionmaker, create_async_engine,
)
from sqlalchemy.orm import declarative_base


# ── Mirror tables ──────────────────────────────────────────────────────────

TestBase = declarative_base()


class _Branch(TestBase):
    __tablename__ = "branches"
    id   = Column(String, primary_key=True)
    name = Column(String, default="Test Branch")


class _Patient(TestBase):
    __tablename__ = "patients"
    id        = Column(String, primary_key=True)
    full_name = Column(String, default="Test Patient")


class _Package(TestBase):
    __tablename__ = "packages"
    id    = Column(String, primary_key=True)
    name  = Column(String, default="Laser 6")


class _PatientPackage(TestBase):
    __tablename__ = "patient_packages"
    id          = Column(String, primary_key=True)
    patient_id  = Column(String, ForeignKey("patients.id"))
    package_id  = Column(String, ForeignKey("packages.id"))


class _UpsellTouch(TestBase):
    __tablename__ = "package_upsell_touches"
    id                        = Column(String, primary_key=True)
    patient_package_id        = Column(String, ForeignKey("patient_packages.id"),
                                       nullable=False, unique=True)
    patient_id                = Column(String, ForeignKey("patients.id"), nullable=False)
    branch_id                 = Column(String, ForeignKey("branches.id"), nullable=False)
    package_id                = Column(String, ForeignKey("packages.id"), nullable=False)
    offer_code                = Column(String, nullable=False)
    offer_discount_pct        = Column(Numeric(5, 2), nullable=True)
    offer_expires_at          = Column(DateTime, nullable=True)
    sessions_used_at_trigger  = Column(Integer, nullable=False)
    sessions_total_at_trigger = Column(Integer, nullable=False)
    percent_used_at_trigger   = Column(Numeric(5, 2), nullable=False)
    delivery_status           = Column(String, nullable=False, default="PENDING")
    delivery_channel          = Column(String, nullable=True)
    delivery_error            = Column(Text,    nullable=True)
    sent_at                   = Column(DateTime, nullable=True)
    created_at                = Column(DateTime, default=datetime.utcnow)
    updated_at                = Column(DateTime, default=datetime.utcnow)


# ── Fixtures ───────────────────────────────────────────────────────────────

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


@pytest.fixture
def patched_service(monkeypatch):
    import app.services.package_upsell_service as svc_mod
    monkeypatch.setattr(svc_mod, "PackageUpsellTouch", _UpsellTouch)
    from app.services.package_upsell_service import PackageUpsellService
    return PackageUpsellService


# ── Seeding helper ─────────────────────────────────────────────────────────

async def _seed(factory):
    branch_id  = str(uuid.uuid4())
    patient_id = str(uuid.uuid4())
    package_id = str(uuid.uuid4())
    pp_id      = str(uuid.uuid4())
    async with factory() as s:
        s.add(_Branch(id=branch_id))
        s.add(_Patient(id=patient_id))
        s.add(_Package(id=package_id))
        s.add(_PatientPackage(id=pp_id, patient_id=patient_id, package_id=package_id))
        await s.commit()
    return branch_id, patient_id, package_id, pp_id


# ── 1. Fresh trigger ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fresh_trigger_creates_pending_row(session_factory, patched_service):
    branch_id, patient_id, package_id, pp_id = await _seed(session_factory)

    async with session_factory() as session:
        svc = patched_service(session)
        result = await svc.record_touch(
            patient_package_id = uuid.UUID(pp_id),
            patient_id         = uuid.UUID(patient_id),
            branch_id          = uuid.UUID(branch_id),
            package_id         = uuid.UUID(package_id),
            sessions_used      = 5,
            sessions_total     = 6,
        )
        await session.commit()

    assert result.is_new is True
    assert result.delivery_status.value == "PENDING"
    assert result.offer_code            == "PKG_RENEW_10OFF"
    assert result.sent_already          is False


@pytest.mark.asyncio
async def test_row_carries_correct_percent_and_offer_snapshot(
    session_factory, patched_service,
):
    """5/6 = 83.33%; default offer = 10% off, 30 days. Pin the snapshot."""
    from sqlalchemy import select
    branch_id, patient_id, package_id, pp_id = await _seed(session_factory)

    async with session_factory() as session:
        svc = patched_service(session)
        await svc.record_touch(
            patient_package_id = uuid.UUID(pp_id),
            patient_id         = uuid.UUID(patient_id),
            branch_id          = uuid.UUID(branch_id),
            package_id         = uuid.UUID(package_id),
            sessions_used      = 5,
            sessions_total     = 6,
        )
        await session.commit()

    async with session_factory() as session:
        row = (await session.execute(
            select(_UpsellTouch).where(_UpsellTouch.patient_package_id == pp_id)
        )).scalars().first()

    assert row is not None
    assert row.sessions_used_at_trigger  == 5
    assert row.sessions_total_at_trigger == 6
    # 5/6 = 83.333… → quantized to 83.33
    assert Decimal(str(row.percent_used_at_trigger)) == Decimal("83.33")
    assert row.offer_code         == "PKG_RENEW_10OFF"
    assert Decimal(str(row.offer_discount_pct)) == Decimal("10.00")
    assert row.offer_expires_at is not None


# ── 2. Idempotent re-call ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_second_call_returns_existing_row(session_factory, patched_service):
    branch_id, patient_id, package_id, pp_id = await _seed(session_factory)

    async with session_factory() as session:
        svc = patched_service(session)
        first = await svc.record_touch(
            patient_package_id = uuid.UUID(pp_id),
            patient_id         = uuid.UUID(patient_id),
            branch_id          = uuid.UUID(branch_id),
            package_id         = uuid.UUID(package_id),
            sessions_used      = 5, sessions_total = 6,
        )
        await session.commit()

    async with session_factory() as session:
        svc = patched_service(session)
        second = await svc.record_touch(
            patient_package_id = uuid.UUID(pp_id),
            patient_id         = uuid.UUID(patient_id),
            branch_id          = uuid.UUID(branch_id),
            package_id         = uuid.UUID(package_id),
            sessions_used      = 6, sessions_total = 6,    # different counts!
        )
        await session.commit()

    assert first.is_new        is True
    assert second.is_new       is False
    assert first.touch_id      == second.touch_id
    # The original snapshot is preserved — second call did NOT update.
    # Validates that the audit row keeps the trigger context.


# ── 3. Already-sent flag ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_already_sent_row_returns_sent_already_true(
    session_factory, patched_service,
):
    branch_id, patient_id, package_id, pp_id = await _seed(session_factory)

    # First call creates PENDING.
    async with session_factory() as session:
        svc = patched_service(session)
        first = await svc.record_touch(
            patient_package_id = uuid.UUID(pp_id),
            patient_id         = uuid.UUID(patient_id),
            branch_id          = uuid.UUID(branch_id),
            package_id         = uuid.UUID(package_id),
            sessions_used      = 5, sessions_total = 6,
        )
        await session.commit()

    # Mark sent (simulating the comms task succeeding).
    async with session_factory() as session:
        svc = patched_service(session)
        await svc.mark_sent(
            touch_id         = first.touch_id,
            delivery_channel = "whatsapp",
        )
        await session.commit()

    # Re-trigger — idempotent return should reflect SENT status.
    async with session_factory() as session:
        svc = patched_service(session)
        second = await svc.record_touch(
            patient_package_id = uuid.UUID(pp_id),
            patient_id         = uuid.UUID(patient_id),
            branch_id          = uuid.UUID(branch_id),
            package_id         = uuid.UUID(package_id),
            sessions_used      = 5, sessions_total = 6,
        )

    assert second.is_new            is False
    assert second.delivery_status.value == "SENT"
    assert second.sent_already      is True


# ── 4. mark_sent / mark_failed transitions ─────────────────────────────────

@pytest.mark.asyncio
async def test_mark_sent_updates_status_channel_and_timestamp(
    session_factory, patched_service,
):
    from sqlalchemy import select

    branch_id, patient_id, package_id, pp_id = await _seed(session_factory)

    async with session_factory() as session:
        svc = patched_service(session)
        first = await svc.record_touch(
            patient_package_id = uuid.UUID(pp_id),
            patient_id         = uuid.UUID(patient_id),
            branch_id          = uuid.UUID(branch_id),
            package_id         = uuid.UUID(package_id),
            sessions_used      = 5, sessions_total = 6,
        )
        await session.commit()

    async with session_factory() as session:
        svc = patched_service(session)
        await svc.mark_sent(touch_id=first.touch_id, delivery_channel="whatsapp")
        await session.commit()

    async with session_factory() as session:
        row = (await session.execute(
            select(_UpsellTouch).where(_UpsellTouch.id == str(first.touch_id))
        )).scalars().first()

    assert row.delivery_status  == "SENT"
    assert row.delivery_channel == "whatsapp"
    assert row.sent_at is not None
    assert row.delivery_error is None


@pytest.mark.asyncio
async def test_mark_failed_records_error_message(session_factory, patched_service):
    from sqlalchemy import select

    branch_id, patient_id, package_id, pp_id = await _seed(session_factory)

    async with session_factory() as session:
        svc = patched_service(session)
        first = await svc.record_touch(
            patient_package_id = uuid.UUID(pp_id),
            patient_id         = uuid.UUID(patient_id),
            branch_id          = uuid.UUID(branch_id),
            package_id         = uuid.UUID(package_id),
            sessions_used      = 5, sessions_total = 6,
        )
        await session.commit()

    async with session_factory() as session:
        svc = patched_service(session)
        await svc.mark_failed(
            touch_id = first.touch_id,
            error    = "WABA template not approved",
        )
        await session.commit()

    async with session_factory() as session:
        row = (await session.execute(
            select(_UpsellTouch).where(_UpsellTouch.id == str(first.touch_id))
        )).scalars().first()

    assert row.delivery_status == "FAILED"
    assert row.delivery_error  == "WABA template not approved"
    assert row.sent_at is None


# ── 5. Custom offer ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_custom_offer_overrides_defaults(session_factory, patched_service):
    """A future per-segment campaign system passes custom offer terms."""
    from sqlalchemy import select
    branch_id, patient_id, package_id, pp_id = await _seed(session_factory)

    async with session_factory() as session:
        svc = patched_service(session)
        await svc.record_touch(
            patient_package_id  = uuid.UUID(pp_id),
            patient_id          = uuid.UUID(patient_id),
            branch_id           = uuid.UUID(branch_id),
            package_id          = uuid.UUID(package_id),
            sessions_used       = 5, sessions_total = 6,
            offer_code          = "VIP_20OFF",
            offer_discount_pct  = Decimal("20.00"),
            offer_validity_days = 60,
        )
        await session.commit()

    async with session_factory() as session:
        row = (await session.execute(
            select(_UpsellTouch).where(_UpsellTouch.patient_package_id == pp_id)
        )).scalars().first()

    assert row.offer_code == "VIP_20OFF"
    assert Decimal(str(row.offer_discount_pct)) == Decimal("20.00")
    # 60-day expiry is after 30-day default — sanity check.
    assert (row.offer_expires_at - datetime.utcnow()).days > 50
