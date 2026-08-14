"""
Tests for ConsentService (P3-16) — focus on the input-validation and
signature-decoding logic that can be exercised without a live DB.

The DB-touching paths (create_consent, list_by_patient, signature_path,
pdf_path) are covered by integration tests once Postgres is available;
those tests belong in tests/integration/ and are not part of this file.
"""
from __future__ import annotations

import base64
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.consents.schemas import ConsentKind, CreateConsentRequest
from app.consents.service import ConsentService


# ── Helpers ────────────────────────────────────────────────────────────────────

# Minimum valid PNG (8-byte signature + IHDR + IDAT + IEND). 67 bytes total.
# Hand-crafted so tests don't need PIL.
_PNG_1x1_TRANSPARENT = bytes.fromhex(
    "89504e470d0a1a0a"                  # PNG signature
    "0000000d"                          # IHDR length 13
    "49484452"                          # "IHDR"
    "00000001000000010806000000"        # 1x1 RGBA, 8-bit
    "1f15c489"                          # IHDR CRC
    "0000000d"                          # IDAT length
    "49444154"                          # "IDAT"
    "789c626001000000ffff030000060005"  # minimal deflate stream
    "57bfabd4"                          # IDAT CRC
    "00000000"                          # IEND length 0
    "49454e44"                          # "IEND"
    "ae426082"                          # IEND CRC
)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _service() -> ConsentService:
    # MagicMock rather than AsyncMock for the session — these tests
    # only exercise the synchronous static/instance helpers. Any test
    # that hits the DB will fail fast with a clear attribute error
    # instead of silently returning a MagicMock coroutine.
    return ConsentService(session=MagicMock())


def _base_payload(**overrides) -> CreateConsentRequest:
    defaults = {
        "patient_id":             "00000000-0000-0000-0000-000000000001",
        "kind":                   ConsentKind.LASER,
        "treatment_label":        "Diode laser · full face",
        "template_code":          "LASER_V1",
        "patient_name_at_signing": "Priya Menon",
        "signature_image_base64": _b64(_PNG_1x1_TRANSPARENT),
    }
    defaults.update(overrides)
    return CreateConsentRequest(**defaults)


# ── Signature decoding ────────────────────────────────────────────────────────


class TestDecodeSignature:
    def test_accepts_raw_base64_png(self) -> None:
        out = ConsentService._decode_signature(_b64(_PNG_1x1_TRANSPARENT))
        assert out == _PNG_1x1_TRANSPARENT

    def test_accepts_data_url_prefixed_png(self) -> None:
        data_url = "data:image/png;base64," + _b64(_PNG_1x1_TRANSPARENT)
        assert ConsentService._decode_signature(data_url) == _PNG_1x1_TRANSPARENT

    def test_rejects_garbage_base64(self) -> None:
        with pytest.raises(HTTPException) as exc:
            ConsentService._decode_signature("not_base64!@#$%")
        assert exc.value.status_code == 422
        assert "valid base64" in exc.value.detail

    def test_rejects_non_png(self) -> None:
        jpeg_magic = b"\xff\xd8\xff\xe0" + b"\x00" * 60
        with pytest.raises(HTTPException) as exc:
            ConsentService._decode_signature(_b64(jpeg_magic))
        assert exc.value.status_code == 422
        assert "PNG" in exc.value.detail

    def test_rejects_oversize_payload(self) -> None:
        # 3 MB of bytes, well above the 2 MB cap. Prefix has valid PNG
        # magic so we get past that check and trip the size check
        # specifically — that's the failure mode we want to assert.
        payload = _PNG_1x1_TRANSPARENT + b"\x00" * (3 * 1024 * 1024)
        with pytest.raises(HTTPException) as exc:
            ConsentService._decode_signature(_b64(payload))
        assert exc.value.status_code == 413


# ── Body resolution (template vs inline) ──────────────────────────────────────


class TestResolveBody:
    def test_renders_template_when_code_given(self) -> None:
        payload = _base_payload()
        out = _service()._resolve_body(
            payload       = payload,
            patient_name  = "Priya Menon",
            clinic_name   = "HASTA Kochi",
        )
        assert "Priya Menon" in out
        assert "HASTA Kochi" in out
        assert "Diode laser" in out
        # Renders today's date — just confirm it's a non-empty formatted string
        assert "{{ today }}" not in out

    def test_uses_inline_body_when_supplied(self) -> None:
        payload = _base_payload(
            template_code = None,
            body_html     = "<p>Custom inline consent body.</p>",
        )
        out = _service()._resolve_body(
            payload       = payload,
            patient_name  = "X",
            clinic_name   = "Y",
        )
        assert out == "<p>Custom inline consent body.</p>"

    def test_prefers_inline_body_over_template_code(self) -> None:
        payload = _base_payload(body_html="<p>Override</p>")
        out = _service()._resolve_body(
            payload=payload, patient_name="X", clinic_name="Y",
        )
        assert out == "<p>Override</p>"

    def test_rejects_when_neither_code_nor_body_provided(self) -> None:
        payload = _base_payload(template_code=None, body_html=None)
        with pytest.raises(HTTPException) as exc:
            _service()._resolve_body(
                payload=payload, patient_name="X", clinic_name="Y",
            )
        assert exc.value.status_code == 422
        assert "template_code or body_html" in exc.value.detail

    def test_rejects_unknown_template_code(self) -> None:
        payload = _base_payload(template_code="NOT_REAL_V9")
        with pytest.raises(HTTPException) as exc:
            _service()._resolve_body(
                payload=payload, patient_name="X", clinic_name="Y",
            )
        assert exc.value.status_code == 422
        assert "Unknown consent template" in exc.value.detail

    def test_rejects_template_kind_mismatch(self) -> None:
        # LASER_V1 is kind=LASER; requesting kind=DENTAL must fail fast
        # rather than silently store a mismatched record.
        payload = _base_payload(template_code="LASER_V1", kind=ConsentKind.DENTAL)
        with pytest.raises(HTTPException) as exc:
            _service()._resolve_body(
                payload=payload, patient_name="X", clinic_name="Y",
            )
        assert exc.value.status_code == 422
        assert "kind" in exc.value.detail.lower()

    def test_rejects_blank_inline_body(self) -> None:
        payload = _base_payload(template_code=None, body_html="   \n  ")
        with pytest.raises(HTTPException) as exc:
            _service()._resolve_body(
                payload=payload, patient_name="X", clinic_name="Y",
            )
        assert exc.value.status_code == 422
        assert "blank" in exc.value.detail.lower()


# ── Response mapper ───────────────────────────────────────────────────────────


class TestToResponse:
    def test_pdf_ready_flag_follows_pdf_url_presence(self) -> None:
        import datetime
        from uuid import UUID

        # Use real UUIDs — Pydantic v2 validates the id/branch_id/patient_id
        # fields on ConsentResponse and rejects placeholder strings.
        ID_A      = UUID("00000000-0000-0000-0000-00000000000a")
        ID_BRANCH = UUID("00000000-0000-0000-0000-0000000000b0")
        ID_PAT    = UUID("00000000-0000-0000-0000-0000000000c0")

        def _mk(pdf_url):
            return MagicMock(
                id=ID_A, branch_id=ID_BRANCH, patient_id=ID_PAT,
                appointment_id=None, kind="LASER",
                treatment_label="x", patient_name_at_signing="y",
                signature_image_url="/sig", signed_by_user_id=None,
                signed_at=datetime.datetime(2026, 4, 20, tzinfo=datetime.timezone.utc),
                ip_address=None, pdf_url=pdf_url, pdf_rendered_at=None,
            )

        assert ConsentService._to_response(_mk(None)).pdf_ready  is False
        assert ConsentService._to_response(_mk("/pdf")).pdf_ready is True
