"""
tests/test_patients.py — unit tests for the Patient module (Step 5).

Runs against a real async Postgres DB spun up by pytest-asyncio + the
test fixtures defined in conftest.py (session, auth tokens, seeded branch).

Run:  pytest tests/test_patients.py -v
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

PATIENT_PAYLOAD = {
    "first_name": "Priya",
    "last_name": "Sharma",
    "phone": "+919876543210",
    "email": "priya.sharma@example.com",
    "dob": "1990-05-20",
    "gender": "FEMALE",
    "address": "12, Rose Garden, Pune 411001",
    "medical_history": {
        "allergies": ["penicillin"],
        "conditions": ["mild hypertension"],
        "medications": [],
        "surgical_history": [],
        "notes": "No major concerns",
    },
}


# ─────────────────────────────────────────────────────────────────────────────
# Registration
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_register_patient_success(client: AsyncClient, front_desk_token: str):
    resp = await client.post(
        "/api/v1/patients/",
        json=PATIENT_PAYLOAD,
        headers={"Authorization": f"Bearer {front_desk_token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["hac_code"].startswith("HAC-")
    assert data["full_name"] == "Priya Sharma"
    assert data["phone"] == "+919876543210"
    assert data["email"] == "priya.sharma@example.com"
    assert data["medical_history"]["allergies"] == ["penicillin"]


@pytest.mark.asyncio
async def test_register_patient_duplicate_phone(client: AsyncClient, front_desk_token: str):
    """Second registration with same phone must return 409."""
    headers = {"Authorization": f"Bearer {front_desk_token}"}
    await client.post("/api/v1/patients/", json=PATIENT_PAYLOAD, headers=headers)

    resp = await client.post(
        "/api/v1/patients/",
        json={**PATIENT_PAYLOAD, "email": "different@example.com"},
        headers=headers,
    )
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert detail["code"] == "PATIENT_DUPLICATE"
    assert "existing_hac" in detail


@pytest.mark.asyncio
async def test_register_patient_invalid_phone(client: AsyncClient, front_desk_token: str):
    resp = await client.post(
        "/api/v1/patients/",
        json={**PATIENT_PAYLOAD, "phone": "abc"},
        headers={"Authorization": f"Bearer {front_desk_token}"},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_register_patient_unauthenticated(client: AsyncClient):
    resp = await client.post("/api/v1/patients/", json=PATIENT_PAYLOAD)
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_register_patient_wrong_role(client: AsyncClient, cashier_token: str):
    """CASHIER must not be able to register patients."""
    resp = await client.post(
        "/api/v1/patients/",
        json=PATIENT_PAYLOAD,
        headers={"Authorization": f"Bearer {cashier_token}"},
    )
    assert resp.status_code == 403


# ─────────────────────────────────────────────────────────────────────────────
# Duplicate check
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_duplicate_check_no_match(client: AsyncClient, front_desk_token: str):
    resp = await client.get(
        "/api/v1/patients/duplicate-check",
        params={"phone": "+910000000001"},
        headers={"Authorization": f"Bearer {front_desk_token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["has_duplicate"] is False


@pytest.mark.asyncio
async def test_duplicate_check_match(client: AsyncClient, front_desk_token: str):
    headers = {"Authorization": f"Bearer {front_desk_token}"}
    await client.post("/api/v1/patients/", json=PATIENT_PAYLOAD, headers=headers)

    resp = await client.get(
        "/api/v1/patients/duplicate-check",
        params={"phone": PATIENT_PAYLOAD["phone"]},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["has_duplicate"] is True
    assert len(body["matches"]) >= 1


# ─────────────────────────────────────────────────────────────────────────────
# List & search
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_list_patients_empty(client: AsyncClient, front_desk_token: str):
    resp = await client.get(
        "/api/v1/patients/",
        headers={"Authorization": f"Bearer {front_desk_token}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "items" in body
    assert "total" in body


@pytest.mark.asyncio
async def test_search_patients_by_name(client: AsyncClient, front_desk_token: str):
    headers = {"Authorization": f"Bearer {front_desk_token}"}
    await client.post("/api/v1/patients/", json=PATIENT_PAYLOAD, headers=headers)

    resp = await client.get(
        "/api/v1/patients/",
        params={"search": "Priya"},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    names = [p["full_name"] for p in body["items"]]
    assert any("Priya" in n for n in names)


@pytest.mark.asyncio
async def test_search_by_hac_code(client: AsyncClient, front_desk_token: str):
    headers = {"Authorization": f"Bearer {front_desk_token}"}
    create_resp = await client.post("/api/v1/patients/", json=PATIENT_PAYLOAD, headers=headers)
    hac = create_resp.json()["hac_code"]

    resp = await client.get(
        "/api/v1/patients/",
        params={"search": hac},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["total"] == 1


# ─────────────────────────────────────────────────────────────────────────────
# Consent
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_record_consent(client: AsyncClient, front_desk_token: str):
    headers = {"Authorization": f"Bearer {front_desk_token}"}
    patient = (await client.post("/api/v1/patients/", json=PATIENT_PAYLOAD, headers=headers)).json()

    resp = await client.post(
        f"/api/v1/patients/{patient['id']}/consent",
        json={"signature_url": "https://cdn.hasta.in/consent/sig_test.png"},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["consent_signature_url"] == "https://cdn.hasta.in/consent/sig_test.png"
    assert body["consent_signed_at"] is not None


# ─────────────────────────────────────────────────────────────────────────────
# Medical history
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_update_medical_history(client: AsyncClient, doctor_token: str, front_desk_token: str):
    fd_headers = {"Authorization": f"Bearer {front_desk_token}"}
    patient = (await client.post("/api/v1/patients/", json=PATIENT_PAYLOAD, headers=fd_headers)).json()

    doc_headers = {"Authorization": f"Bearer {doctor_token}"}
    resp = await client.put(
        f"/api/v1/patients/{patient['id']}/medical-history",
        json={
            "allergies": ["aspirin"],
            "conditions": ["diabetes type 2"],
            "medications": ["metformin 500mg"],
            "surgical_history": ["appendectomy 2015"],
            "notes": "Under endocrinologist supervision",
        },
        headers=doc_headers,
    )
    assert resp.status_code == 200
    mh = resp.json()["medical_history"]
    assert "aspirin" in mh["allergies"]
    assert "diabetes type 2" in mh["conditions"]


@pytest.mark.asyncio
async def test_medical_history_requires_doctor_role(client: AsyncClient, cashier_token: str, front_desk_token: str):
    fd_headers = {"Authorization": f"Bearer {front_desk_token}"}
    patient = (await client.post("/api/v1/patients/", json=PATIENT_PAYLOAD, headers=fd_headers)).json()

    resp = await client.put(
        f"/api/v1/patients/{patient['id']}/medical-history",
        json={"allergies": [], "conditions": [], "medications": [], "surgical_history": [], "notes": ""},
        headers={"Authorization": f"Bearer {cashier_token}"},
    )
    assert resp.status_code == 403


# ─────────────────────────────────────────────────────────────────────────────
# Status toggle
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_deactivate_patient(client: AsyncClient, front_desk_token: str, branch_mgr_token: str):
    fd_headers = {"Authorization": f"Bearer {front_desk_token}"}
    patient = (await client.post("/api/v1/patients/", json=PATIENT_PAYLOAD, headers=fd_headers)).json()

    resp = await client.patch(
        f"/api/v1/patients/{patient['id']}/status",
        params={"is_active": "false"},
        headers={"Authorization": f"Bearer {branch_mgr_token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False
