"""Unit tests for waitlist — P3-17.

Tests the pure helper _to_response(), the WaitlistStatus enum contract,
and the duplicate-guard logic embedded in add_to_waitlist via a mocked DB.
"""
from __future__ import annotations

import datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.db.models.waitlist import WaitlistStatus
from app.appointments.waitlist import _to_response, WaitlistEntryResponse


# ── Helpers ───────────────────────────────────────────────────────────────────

def _entry(**kw) -> MagicMock:
    e = MagicMock()
    e.id             = kw.get("id",             uuid4())
    e.branch_id      = kw.get("branch_id",      uuid4())
    e.patient_id     = kw.get("patient_id",     uuid4())
    e.doctor_id      = kw.get("doctor_id",      None)
    e.preferred_date = kw.get("preferred_date", datetime.date(2026, 6, 1))
    e.preferred_time = kw.get("preferred_time", None)
    e.treatment_type = kw.get("treatment_type", "Laser")
    e.notes          = kw.get("notes",          None)
    e.status         = kw.get("status",         WaitlistStatus.WAITING)
    e.notified_at    = kw.get("notified_at",    None)
    e.expires_at     = kw.get("expires_at",     datetime.datetime(2026, 7, 1, tzinfo=datetime.timezone.utc))
    e.created_at     = kw.get("created_at",     datetime.datetime(2026, 5, 1, tzinfo=datetime.timezone.utc))
    # patient / doctor relationships
    patient          = MagicMock()
    patient.full_name  = kw.get("patient_name",  "Priya Nair")
    patient.first_name = "Priya"
    patient.last_name  = "Nair"
    e.patient        = patient
    if kw.get("doctor_name"):
        doctor           = MagicMock()
        doctor.full_name = kw.get("doctor_name")
        e.doctor         = doctor
    else:
        e.doctor = None
    return e


# ── _to_response ──────────────────────────────────────────────────────────────

class TestToResponse:
    def test_basic_fields(self):
        pid = uuid4()
        e   = _entry(patient_id=pid, status=WaitlistStatus.WAITING)
        r   = _to_response(e)
        assert isinstance(r, WaitlistEntryResponse)
        assert r.patient_id   == pid
        assert r.status       == WaitlistStatus.WAITING
        assert r.patient_name == "Priya Nair"

    def test_preferred_date_is_iso_string(self):
        e = _entry(preferred_date=datetime.date(2026, 6, 15))
        r = _to_response(e)
        assert r.preferred_date == "2026-06-15"

    def test_preferred_time_formatted(self):
        e = _entry(preferred_time=datetime.time(10, 30))
        r = _to_response(e)
        assert r.preferred_time == "10:30"

    def test_preferred_time_none(self):
        e = _entry(preferred_time=None)
        r = _to_response(e)
        assert r.preferred_time is None

    def test_doctor_name_populated(self):
        e = _entry(doctor_name="Aisha Sharma", doctor_id=uuid4())
        r = _to_response(e)
        assert r.doctor_name == "Aisha Sharma"

    def test_doctor_name_none_when_no_doctor(self):
        e = _entry()   # doctor is None
        r = _to_response(e)
        assert r.doctor_name is None

    def test_notified_at_propagated(self):
        ts = datetime.datetime(2026, 6, 1, 12, 0, tzinfo=datetime.timezone.utc)
        e  = _entry(notified_at=ts, status=WaitlistStatus.NOTIFIED)
        r  = _to_response(e)
        assert r.notified_at == ts


# ── WaitlistStatus enum ───────────────────────────────────────────────────────

class TestWaitlistStatus:
    def test_all_values_present(self):
        values = {s.value for s in WaitlistStatus}
        assert values == {"WAITING", "NOTIFIED", "BOOKED", "EXPIRED", "CANCELLED"}

    def test_string_coercion(self):
        assert WaitlistStatus("WAITING")   == WaitlistStatus.WAITING
        assert WaitlistStatus("CANCELLED") == WaitlistStatus.CANCELLED

    def test_terminal_states(self):
        terminal = {WaitlistStatus.BOOKED, WaitlistStatus.EXPIRED, WaitlistStatus.CANCELLED}
        # Every terminal state is distinct from the initial WAITING state
        for state in terminal:
            assert state != WaitlistStatus.WAITING


# ── add_to_waitlist — duplicate guard ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_add_waitlist_duplicate_raises_409():
    """
    If a WAITING entry already exists for patient + branch + date,
    add_to_waitlist must raise 409 WAITLIST_DUPLICATE.
    """
    from app.appointments.waitlist import add_to_waitlist, WaitlistCreateRequest

    branch_id  = uuid4()
    patient_id = uuid4()

    # DB returns an existing entry on the dup check
    existing = _entry(
        branch_id=branch_id,
        patient_id=patient_id,
        preferred_date=datetime.date(2026, 6, 1),
        status=WaitlistStatus.WAITING,
    )

    mock_db     = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalars.return_value.first.return_value = existing
    mock_db.execute.return_value = mock_result

    body = WaitlistCreateRequest(
        patient_id     = patient_id,
        preferred_date = "2026-06-01",
    )

    with pytest.raises(HTTPException) as exc:
        await add_to_waitlist(
            body      = body,
            branch_id = branch_id,   # injected directly — no Request object
            db        = mock_db,
            _         = MagicMock(),
        )
    assert exc.value.status_code == 409
    assert exc.value.detail["code"] == "WAITLIST_DUPLICATE"
    assert "entry_id" in exc.value.detail


@pytest.mark.asyncio
async def test_add_waitlist_no_duplicate_creates_entry():
    """
    When no existing WAITING entry exists, the function should add the
    entry to the DB, commit, and return a response object.
    """
    from app.appointments.waitlist import add_to_waitlist, WaitlistCreateRequest

    branch_id  = uuid4()
    patient_id = uuid4()

    new_entry   = _entry(branch_id=branch_id, patient_id=patient_id)
    mock_db     = AsyncMock()

    # First execute(): dup check → None (no duplicate)
    # Second execute(): re-load with relationships
    dup_result  = MagicMock()
    dup_result.scalars.return_value.first.return_value = None

    load_result = MagicMock()
    load_result.scalars.return_value.first.return_value = new_entry

    mock_db.execute.side_effect = [dup_result, load_result]
    mock_db.refresh = AsyncMock()

    body = WaitlistCreateRequest(
        patient_id     = patient_id,
        preferred_date = "2026-06-01",
    )

    result = await add_to_waitlist(
        body      = body,
        branch_id = branch_id,
        db        = mock_db,
        _         = MagicMock(),
    )

    mock_db.add.assert_called_once()
    mock_db.commit.assert_awaited_once()
    assert isinstance(result, WaitlistEntryResponse)
