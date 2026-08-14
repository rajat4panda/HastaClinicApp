"""Unit tests for appointment booking conflict detection — P2-15.

Tests the doctor / room / equipment / slot-lock conflict branches in
AppointmentService.book() using a mocked repository so no DB is touched.
"""
from __future__ import annotations

import datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.appointments.service import AppointmentService
from app.patients.schemas import (
    PatientCreateRequest,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────


def _fake_appointment(**overrides):
    """
    Build a SimpleNamespace shaped exactly like the production Appointment
    model so AppointmentResponse.model_validate(appt) succeeds without a
    DB round-trip. Every test that pokes `repo.create.return_value` or
    `repo.get_by_id.return_value` should funnel through this so the
    attribute set stays in sync with AppointmentResponse.
    """
    from types import SimpleNamespace
    now = datetime.datetime.now(datetime.timezone.utc)
    today = datetime.date.today()
    defaults = dict(
        id                       = uuid4(),
        branch_id                = uuid4(),
        patient_id               = uuid4(),
        doctor_id                = None,
        room_id                  = None,
        equipment_id             = None,
        appointment_date         = today,
        start_time               = datetime.time(10, 0),
        end_time                 = datetime.time(10, 30),
        duration_minutes         = 30,
        queue_token              = None,
        queue_date               = None,
        treatment_type           = None,
        department               = None,
        channel                  = "WALK_IN",
        status                   = "BOOKED",
        notes                    = None,
        arrival_notes            = None,
        deposit_amount           = None,
        deposit_paid             = False,
        deposit_paid_at          = None,
        checked_in_at            = None,
        checked_in_by            = None,
        consultation_started_at  = None,
        consultation_started_by  = None,
        cancellation_reason      = None,
        rescheduled_from         = None,
        created_at               = now,
        updated_at               = now,
        patient                  = None,
        doctor                   = None,
        room                     = None,
        equipment                = None,
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


BRANCH_ID = uuid4()
DOCTOR_ID = uuid4()
ROOM_ID   = uuid4()
EQUIP_ID  = uuid4()


def _request(**overrides):
    """Build a minimal AppointmentCreateRequest-like namespace."""
    from types import SimpleNamespace
    base = dict(
        patient_id       = uuid4(),
        doctor_id        = DOCTOR_ID,
        room_id          = None,
        equipment_id     = None,
        appointment_date = datetime.date(2026, 5, 20),
        start_time       = datetime.time(10, 0),
        duration_minutes = 30,
        treatment_type   = "Laser",
        department       = None,
        channel          = "online",
        notes            = None,
        deposit_amount   = "0.00",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _make_svc(*, has_conflict=False, has_room=False, has_equip=False, locked=True):
    """Return an AppointmentService with a fully-mocked repository."""
    repo = AsyncMock()
    repo.has_conflict.return_value        = has_conflict
    repo.has_room_conflict.return_value   = has_room
    repo.has_equipment_conflict.return_value = has_equip
    repo.acquire_slot_lock.return_value   = locked
    repo.release_slot_lock.return_value   = None

    # Successful create path
    fake = _fake_appointment()

    repo.create.return_value   = fake

    repo.get_by_id.return_value = fake

    session = AsyncMock()
    svc = AppointmentService(session=session, redis=AsyncMock())
    svc._repo = repo
    return svc, repo


# ── Doctor conflict ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_doctor_conflict_raises_409():
    svc, _ = _make_svc(has_conflict=True)
    with pytest.raises(HTTPException) as exc:
        await svc.book(branch_id=BRANCH_ID, data=_request())
    assert exc.value.status_code == 409
    assert exc.value.detail["code"] == "DOCTOR_CONFLICT"


@pytest.mark.asyncio
async def test_doctor_conflict_not_checked_when_no_doctor():
    svc, repo = _make_svc(has_conflict=True)
    # has_conflict is True but doctor_id is None → no check → proceeds to lock check
    repo.acquire_slot_lock.return_value = True

    fake = _fake_appointment()


    repo.create.return_value   = fake


    repo.get_by_id.return_value = fake

    # Should NOT raise DOCTOR_CONFLICT (doctor_id guard is skipped)
    try:
        await svc.book(branch_id=BRANCH_ID, data=_request(doctor_id=None))
    except HTTPException as e:
        assert e.detail.get("code") != "DOCTOR_CONFLICT", \
            "Should not raise doctor conflict when doctor_id is None"


# ── Room conflict ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_room_conflict_raises_409():
    svc, _ = _make_svc(has_room=True)
    with pytest.raises(HTTPException) as exc:
        await svc.book(
            branch_id=BRANCH_ID,
            data=_request(room_id=ROOM_ID),
        )
    assert exc.value.status_code == 409
    assert exc.value.detail["code"] == "ROOM_CONFLICT"


@pytest.mark.asyncio
async def test_room_conflict_not_checked_when_no_room():
    svc, repo = _make_svc(has_conflict=False, has_room=True)
    repo.acquire_slot_lock.return_value = True

    fake = _fake_appointment()


    repo.create.return_value   = fake


    repo.get_by_id.return_value = fake

    # room_id=None → room check skipped → should not raise ROOM_CONFLICT
    try:
        await svc.book(branch_id=BRANCH_ID, data=_request(room_id=None))
    except HTTPException as e:
        assert e.detail.get("code") != "ROOM_CONFLICT"


# ── Equipment conflict ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_equipment_conflict_raises_409():
    svc, _ = _make_svc(has_equip=True)
    with pytest.raises(HTTPException) as exc:
        await svc.book(
            branch_id=BRANCH_ID,
            data=_request(doctor_id=None, equipment_id=EQUIP_ID),
        )
    assert exc.value.status_code == 409
    assert exc.value.detail["code"] == "EQUIPMENT_CONFLICT"


# ── Slot lock ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_slot_lock_failure_raises_409():
    svc, _ = _make_svc(locked=False)
    with pytest.raises(HTTPException) as exc:
        await svc.book(branch_id=BRANCH_ID, data=_request())
    assert exc.value.status_code == 409
    assert exc.value.detail["code"] == "SLOT_LOCKED"


@pytest.mark.asyncio
async def test_slot_lock_acquired_on_success():
    svc, repo = _make_svc(locked=True)
    fake = _fake_appointment()

    repo.create.return_value   = fake

    repo.get_by_id.return_value = fake

    # Should not raise — lock is acquired and DB create succeeds
    result = await svc.book(branch_id=BRANCH_ID, data=_request())
    repo.acquire_slot_lock.assert_awaited()


@pytest.mark.asyncio
async def test_slot_lock_released_on_db_error():
    """If repo.create raises, the slot lock must be released."""
    svc, repo = _make_svc(locked=True)
    repo.create.side_effect = RuntimeError("db down")

    with pytest.raises(RuntimeError):
        await svc.book(branch_id=BRANCH_ID, data=_request())

    repo.release_slot_lock.assert_awaited()


# ── Happy path ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_successful_booking_calls_repo_create():
    svc, repo = _make_svc(locked=True)
    fake = _fake_appointment()

    repo.create.return_value   = fake

    repo.get_by_id.return_value = fake

    await svc.book(branch_id=BRANCH_ID, data=_request())

    repo.create.assert_awaited_once()
    svc._session.commit.assert_awaited_once()
