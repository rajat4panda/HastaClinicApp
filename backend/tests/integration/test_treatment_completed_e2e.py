"""Integration test: ``TreatmentCompletedService.process_completion`` (P5-04).

Scenarios pinned
----------------
1. **Fresh completion** schedules four rows with correct due_at offsets.
2. **Idempotent re-call** finds existing rows; ``is_new=False``;
   ``scheduled_count=0``, ``skipped_count=4``.
3. **Partial state** — three of four rows already exist (pre-P5-04
   manual scheduling, or a crash mid-fan-out). The handler completes
   the missing kind, leaving the others alone.
4. **Non-COMPLETED appointment** raises rather than scheduling.
5. **Missing appointment** raises with a clear message.

SQLite in-memory follows the convention from ``test_no_show_e2e.py``
and the earlier P5-01 / P5-03 tests.
"""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import (
    Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func,
)
from sqlalchemy.ext.asyncio import (
    AsyncSession, async_sessionmaker, create_async_engine,
)
from sqlalchemy.orm import declarative_base


# ── Mirror tables ───────────────────────────────────────────────────────────
# Same pattern used in the P5-01 and P5-03 integration tests: portable
# column types so the test runs on SQLite. The Postgres-specific
# migration is exercised by CI's migrate-check job.

TestBase = declarative_base()


class _Branch(TestBase):
    __tablename__ = "branches"
    id   = Column(String, primary_key=True)
    name = Column(String, default="Test Branch")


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
    status     = Column(String, default="COMPLETED")     # the service guards on this


class _Followup(TestBase):
    __tablename__ = "appointment_followups"
    id              = Column(String, primary_key=True)
    appointment_id  = Column(String, ForeignKey("appointments.id"), nullable=False)
    patient_id      = Column(String, nullable=False)
    branch_id       = Column(String, nullable=False)
    kind            = Column(String, nullable=False)     # ENUM stored as string
    due_at          = Column(DateTime, nullable=False)
    status          = Column(String, nullable=False, default="PENDING")
    sent_at         = Column(DateTime, nullable=True)
    delivery_channel = Column(String, nullable=True)
    delivery_error  = Column(Text, nullable=True)
    retry_count     = Column(Integer, nullable=False, default=0)
    created_at      = Column(DateTime, default=datetime.utcnow)
    updated_at      = Column(DateTime, default=datetime.utcnow)
    __table_args__  = (
        UniqueConstraint("appointment_id", "kind", name="uq_appt_kind"),
    )


# ── Fixtures ────────────────────────────────────────────────────────────────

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
    """Swap the service's model imports for the SQLite-friendly mirrors.

    We also patch the AppointmentStatus enum the service compares against
    for the "is this actually COMPLETED?" guard.
    """
    import app.services.treatment_completed_service as svc_mod

    monkeypatch.setattr(svc_mod, "Appointment",         _Appointment)
    monkeypatch.setattr(svc_mod, "AppointmentFollowup", _Followup)

    # The service compares appt.status against AppointmentStatus.COMPLETED.value
    # — patch that enum-like object with one whose .COMPLETED.value is the
    # string we store.
    class _AppointmentStatus:
        class COMPLETED:
            value = "COMPLETED"
    monkeypatch.setattr(svc_mod, "AppointmentStatus", _AppointmentStatus)

    from app.services.treatment_completed_service import TreatmentCompletedService
    return TreatmentCompletedService


# ── Seed helper ─────────────────────────────────────────────────────────────

async def _seed(factory, status: str = "COMPLETED"):
    branch_id, patient_id, appt_id = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    async with factory() as s:
        s.add(_Branch(id=branch_id))
        s.add(_Patient(id=patient_id))
        s.add(_Appointment(
            id=appt_id, branch_id=branch_id, patient_id=patient_id, status=status,
        ))
        await s.commit()
    return branch_id, patient_id, appt_id


async def _count_followups(factory, appointment_id: str) -> int:
    from sqlalchemy import select
    async with factory() as s:
        result = await s.execute(
            select(func.count()).select_from(_Followup).where(
                _Followup.appointment_id == appointment_id,
            )
        )
        return int(result.scalar() or 0)


async def _kinds_present(factory, appointment_id: str) -> set[str]:
    from sqlalchemy import select
    async with factory() as s:
        result = await s.execute(
            select(_Followup.kind).where(
                _Followup.appointment_id == appointment_id,
            )
        )
        return {row[0] for row in result.all()}


# ── 1. Fresh completion ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fresh_completion_schedules_four_rows(session_factory, patched_service):
    _, _, appt_id = await _seed(session_factory)

    # Pin the completion timestamp so we can assert exact due_at offsets.
    completed_at = datetime(2026, 4, 26, 10, 0, 0, tzinfo=timezone.utc)

    async with session_factory() as session:
        svc = patched_service(session)
        result = await svc.process_completion(
            uuid.UUID(appt_id), completed_at=completed_at,
        )
        await session.commit()

    assert result.is_new           is True
    assert result.scheduled_count  == 4
    assert result.skipped_count    == 0

    # All four kinds present.
    assert await _kinds_present(session_factory, appt_id) == {
        "AFTERCARE_NOW", "REVIEW_PROMPT",
        "FOLLOWUP_DAY_7", "FOLLOWUP_DAY_30",
    }


@pytest.mark.asyncio
async def test_due_at_offsets_match_lead_time_hours(session_factory, patched_service):
    """Pin the four offsets explicitly so a refactor of LEAD_TIME_HOURS
    breaks here, not at the customer's screen."""
    from sqlalchemy import select
    _, _, appt_id = await _seed(session_factory)

    completed_at = datetime(2026, 4, 26, 10, 0, 0, tzinfo=timezone.utc)

    async with session_factory() as session:
        svc = patched_service(session)
        await svc.process_completion(uuid.UUID(appt_id), completed_at=completed_at)
        await session.commit()

    async with session_factory() as session:
        result = await session.execute(
            select(_Followup).where(_Followup.appointment_id == appt_id)
        )
        rows = {r.kind: r for r in result.scalars().all()}

    # SQLite stores DateTime as naive — strip tzinfo on the expected for comparison.
    def _expect(hours: int) -> datetime:
        return (completed_at + timedelta(hours=hours)).replace(tzinfo=None)

    assert rows["AFTERCARE_NOW"].due_at   == _expect(0)
    assert rows["REVIEW_PROMPT"].due_at   == _expect(48)
    assert rows["FOLLOWUP_DAY_7"].due_at  == _expect(24 * 7)
    assert rows["FOLLOWUP_DAY_30"].due_at == _expect(24 * 30)


# ── 2. Idempotent re-call ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_second_call_is_idempotent(session_factory, patched_service):
    _, _, appt_id = await _seed(session_factory)
    completed_at = datetime(2026, 4, 26, 10, 0, 0, tzinfo=timezone.utc)

    async with session_factory() as session:
        svc = patched_service(session)
        first = await svc.process_completion(
            uuid.UUID(appt_id), completed_at=completed_at,
        )
        await session.commit()

    async with session_factory() as session:
        svc = patched_service(session)
        second = await svc.process_completion(
            uuid.UUID(appt_id), completed_at=completed_at,
        )
        await session.commit()

    assert first.is_new           is True
    assert first.scheduled_count  == 4
    assert second.is_new          is False
    assert second.scheduled_count == 0
    assert second.skipped_count   == 4

    # Still exactly four rows total — no duplicates.
    assert await _count_followups(session_factory, appt_id) == 4


# ── 3. Partial state ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_partial_completion_fills_only_the_missing_kinds(
    session_factory, patched_service,
):
    """Three of four already exist; the service inserts the missing one.

    Models the case where the handler crashed mid-fan-out (after
    inserting 3 rows but before committing the 4th — a real possibility
    if the worker OOM-killed). Re-running must complete the picture
    without breaking the existing rows.
    """
    _, _, appt_id = await _seed(session_factory)

    branch_id  = (await _kinds_present(session_factory, appt_id))   # noqa
    completed_at = datetime(2026, 4, 26, 10, 0, 0, tzinfo=timezone.utc)

    # Fetch branch_id + patient_id from the seeded appointment.
    from sqlalchemy import select
    async with session_factory() as s:
        appt_row = (await s.execute(
            select(_Appointment).where(_Appointment.id == appt_id)
        )).scalars().first()
        branch_id, patient_id = appt_row.branch_id, appt_row.patient_id

    # Pre-insert three of four kinds with a fixed due_at.
    async with session_factory() as s:
        for kind in ("AFTERCARE_NOW", "REVIEW_PROMPT", "FOLLOWUP_DAY_7"):
            s.add(_Followup(
                id              = str(uuid.uuid4()),
                appointment_id  = appt_id,
                patient_id      = patient_id,
                branch_id       = branch_id,
                kind            = kind,
                due_at          = completed_at.replace(tzinfo=None),
                status          = "PENDING",
            ))
        await s.commit()

    # Re-run the handler.
    async with session_factory() as session:
        svc = patched_service(session)
        result = await svc.process_completion(
            uuid.UUID(appt_id), completed_at=completed_at,
        )
        await session.commit()

    # One new row, three skipped.
    assert result.scheduled_count == 1
    assert result.skipped_count   == 3

    # Now all four kinds present.
    assert await _kinds_present(session_factory, appt_id) == {
        "AFTERCARE_NOW", "REVIEW_PROMPT",
        "FOLLOWUP_DAY_7", "FOLLOWUP_DAY_30",
    }
    assert await _count_followups(session_factory, appt_id) == 4


# ── 4. Defensive guards ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_non_completed_appointment_raises(session_factory, patched_service):
    """Service refuses to schedule for an appointment that's not COMPLETED.

    Catches a future bug where a caller wires the handler to the wrong
    event name — would otherwise quietly schedule follow-ups for, say,
    a CANCELLED appointment.
    """
    _, _, appt_id = await _seed(session_factory, status="CANCELLED")

    async with session_factory() as session:
        svc = patched_service(session)
        with pytest.raises(ValueError) as exc:
            await svc.process_completion(uuid.UUID(appt_id))
    assert "not COMPLETED" in str(exc.value)


@pytest.mark.asyncio
async def test_missing_appointment_raises(session_factory, patched_service):
    fake_id = uuid.uuid4()
    async with session_factory() as session:
        svc = patched_service(session)
        with pytest.raises(ValueError) as exc:
            await svc.process_completion(fake_id)
    assert "not found" in str(exc.value)


# ── 5. Consumable deduction stub ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_deduct_consumables_returns_false_today(
    session_factory, patched_service,
):
    """The stub returns False (no kit defined). When P5-04b lands, this
    test will need updating to reflect the new data model. Failing
    here intentionally is the signal."""
    _, _, appt_id = await _seed(session_factory)

    async with session_factory() as session:
        svc = patched_service(session)
        result = await svc.process_completion(uuid.UUID(appt_id))
        await session.commit()

    assert result.consumables_deducted is False
