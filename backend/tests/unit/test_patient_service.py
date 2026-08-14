"""Unit tests for PatientService — P2-15.

Covers duplicate detection, not-found handling, and the check_duplicates
helper with a fully-mocked repository (no DB required).
"""
from __future__ import annotations

import datetime
from types import SimpleNamespace
from typing import Optional
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.patients.service import PatientService, _to_summary, _to_detail
from app.patients.schemas import (
    PatientCreateRequest,
    PatientUpdateRequest,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _fake_patient(**overrides) -> MagicMock:
    """Build a Patient-like mock with sensible defaults."""
    p = MagicMock()
    p.id               = overrides.get("id",         uuid4())
    p.hac_code         = overrides.get("hac_code",   "HAC-2026-00001")
    p.first_name       = overrides.get("first_name", "Priya")
    p.last_name        = overrides.get("last_name",  "Nair")
    p.full_name        = overrides.get("full_name",  "Priya Nair")
    p.phone            = overrides.get("phone",      "9876543210")
    p.email            = overrides.get("email",      "priya@test.com")
    p.gender           = overrides.get("gender",     "F")
    p.dob              = overrides.get("dob",         None)
    p.is_active        = overrides.get("is_active",   True)
    p.consent_signed_at     = overrides.get("consent_signed_at", None)
    p.consent_signature_url = overrides.get("consent_signature_url", None)
    p.branch_id        = overrides.get("branch_id",  uuid4())
    p.address          = overrides.get("address",    None)
    p.medical_history  = overrides.get("medical_history", {})
    p.created_by       = overrides.get("created_by",  uuid4())
    p.created_at       = overrides.get("created_at",  datetime.datetime.now())
    p.updated_at       = overrides.get("updated_at",  datetime.datetime.now())
    return p


def _make_svc() -> tuple[PatientService, MagicMock]:
    repo    = AsyncMock()
    session = AsyncMock()
    svc = PatientService(session=session)
    svc._repo    = repo
    svc._session = session
    return svc, repo


def _create_request(**overrides) -> PatientCreateRequest:
    base = dict(
        first_name = "Priya",
        last_name  = "Nair",
        phone      = "9876543210",
        email      = "priya@test.com",
        dob        = None,
        gender     = None,
        address    = None,
        medical_history = None,
    )
    base.update(overrides)
    return PatientCreateRequest(**base)


BRANCH_ID = uuid4()
STAFF_ID  = uuid4()


# ── register_patient — duplicate detection ────────────────────────────────────

@pytest.mark.asyncio
async def test_register_duplicate_phone_raises_409():
    svc, repo = _make_svc()
    existing = _fake_patient(hac_code="HAC-2026-00001")
    repo.find_duplicates.return_value = [existing]

    with pytest.raises(HTTPException) as exc:
        await svc.register_patient(
            branch_id=BRANCH_ID,
            data=_create_request(),
            registered_by=STAFF_ID,
        )
    assert exc.value.status_code == 409
    assert exc.value.detail["code"] == "PATIENT_DUPLICATE"
    assert exc.value.detail["existing_hac"] == "HAC-2026-00001"


@pytest.mark.asyncio
async def test_register_no_duplicate_calls_create():
    svc, repo = _make_svc()
    repo.find_duplicates.return_value = []
    repo.next_hac_code.return_value   = "HAC-2026-00042"

    patient = _fake_patient(hac_code="HAC-2026-00042")
    repo.create.return_value = patient
    svc._session.refresh = AsyncMock()

    await svc.register_patient(
        branch_id=BRANCH_ID,
        data=_create_request(),
        registered_by=STAFF_ID,
    )

    repo.create.assert_awaited_once()
    svc._session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_register_uses_hac_code_from_repo():
    svc, repo = _make_svc()
    repo.find_duplicates.return_value = []
    repo.next_hac_code.return_value   = "HAC-2026-99999"

    patient = _fake_patient(hac_code="HAC-2026-99999")
    repo.create.return_value = patient
    svc._session.refresh = AsyncMock()

    await svc.register_patient(
        branch_id=BRANCH_ID,
        data=_create_request(),
        registered_by=STAFF_ID,
    )

    call_kwargs = repo.create.await_args.kwargs
    assert call_kwargs["hac_code"] == "HAC-2026-99999"


# ── check_duplicates ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_check_duplicates_returns_has_duplicate_true():
    svc, repo = _make_svc()
    repo.find_duplicates.return_value = [_fake_patient()]

    result = await svc.check_duplicates(
        branch_id=BRANCH_ID,
        phone="9876543210",
    )
    assert result.has_duplicate is True
    assert len(result.matches) == 1
    assert "1 potential duplicate" in result.message


@pytest.mark.asyncio
async def test_check_duplicates_returns_has_duplicate_false():
    svc, repo = _make_svc()
    repo.find_duplicates.return_value = []

    result = await svc.check_duplicates(
        branch_id=BRANCH_ID,
        phone="9999999999",
    )
    assert result.has_duplicate is False
    assert result.matches == []
    assert "No duplicates" in result.message


@pytest.mark.asyncio
async def test_check_duplicates_passes_exclude_id():
    svc, repo = _make_svc()
    repo.find_duplicates.return_value = []
    exclude = uuid4()

    await svc.check_duplicates(
        branch_id=BRANCH_ID,
        phone="9876543210",
        exclude_patient_id=exclude,
    )

    repo.find_duplicates.assert_awaited_once_with(
        branch_id=BRANCH_ID,
        phone="9876543210",
        email=None,
        exclude_patient_id=exclude,
    )


# ── get_patient — not found ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_patient_not_found_raises_404():
    svc, repo = _make_svc()
    repo.get_by_id.return_value = None

    with pytest.raises(HTTPException) as exc:
        await svc.get_patient(uuid4(), branch_id=BRANCH_ID)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_get_patient_found_returns_detail():
    svc, repo = _make_svc()
    patient = _fake_patient()
    repo.get_by_id.return_value = patient

    detail = await svc.get_patient(patient.id, branch_id=BRANCH_ID)
    assert detail.phone == "9876543210"


# ── update_patient — not found ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_update_patient_not_found_raises_404():
    svc, repo = _make_svc()
    repo.get_by_id.return_value = None

    with pytest.raises(HTTPException) as exc:
        await svc.update_patient(
            uuid4(), branch_id=BRANCH_ID,
            data=PatientUpdateRequest(first_name="New"),
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_update_patient_no_changes_skips_repo_update():
    """If all fields are None, update() should not be called on the repo."""
    svc, repo = _make_svc()
    patient = _fake_patient()
    repo.get_by_id.return_value = patient
    svc._session.refresh = AsyncMock()

    await svc.update_patient(
        patient.id, branch_id=BRANCH_ID,
        data=PatientUpdateRequest(),   # all-None
    )

    repo.update.assert_not_awaited()
    svc._session.commit.assert_awaited_once()


# ── list_patients — pagination clamping ───────────────────────────────────────

@pytest.mark.asyncio
async def test_list_patients_clamps_page_size_to_100():
    svc, repo = _make_svc()
    repo.list_patients.return_value = ([], 0)

    result = await svc.list_patients(branch_id=BRANCH_ID, page_size=999)

    _, kwargs = repo.list_patients.await_args
    assert kwargs["page_size"] == 100


@pytest.mark.asyncio
async def test_list_patients_clamps_page_to_minimum_1():
    svc, repo = _make_svc()
    repo.list_patients.return_value = ([], 0)

    result = await svc.list_patients(branch_id=BRANCH_ID, page=-5)

    _, kwargs = repo.list_patients.await_args
    assert kwargs["page"] == 1


@pytest.mark.asyncio
async def test_list_patients_calculates_pages_correctly():
    svc, repo = _make_svc()
    patients = [_fake_patient() for _ in range(5)]
    repo.list_patients.return_value = (patients, 50)

    result = await svc.list_patients(branch_id=BRANCH_ID, page_size=20)
    assert result.total == 50
    assert result.pages == 3   # ceil(50/20)
