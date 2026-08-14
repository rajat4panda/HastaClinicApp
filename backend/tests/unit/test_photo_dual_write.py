"""
Tests for the photo dual-write + audit helpers (P3-02 Turn 2 / P4-14).

The helpers in ``app/clinical/photo_dual_write.py`` do three things:
build a ``ClinicalPhoto`` row with the right defaults, soft-delete a
row by storage key, and write an ``AuditLog`` entry when a signed URL
is minted. All three are small enough to test with a mocked session
without losing fidelity — we assert on the objects added to the
session, not on the SQL.

These tests matter for two reasons. First, the audit shape is a
compliance surface — every field on the row is either used by the
compliance export or is a legal disclosure. Second, the row defaults
(watermark_status=PENDING, storage_backend=LOCAL, sha256=None) have
to match the migration's CHECK constraints or rows fail to insert in
production with nothing to catch them in CI.
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from app.clinical.photo_dual_write import (
    audit_photo_url_mint,
    record_photo_row,
    soft_delete_photo_row_by_key,
)
from app.db.models.clinical_photo import (
    PhotoType,
    StorageBackendName,
    WatermarkStatus,
)


# ── Fixtures ─────────────────────────────────────────────────────────────────


def _session() -> MagicMock:
    """Mocked AsyncSession — add/flush/execute tracked, no real I/O."""
    s = MagicMock()
    s.add     = MagicMock()
    s.flush   = AsyncMock()
    s.execute = AsyncMock()
    return s


BRANCH    = UUID("00000000-0000-0000-0000-0000000000b0")
ENCOUNTER = UUID("00000000-0000-0000-0000-0000000000e0")
PATIENT   = UUID("00000000-0000-0000-0000-0000000000c0")
NOTE      = UUID("00000000-0000-0000-0000-0000000000d0")


def _fake_user() -> MagicMock:
    u = MagicMock()
    u.id    = UUID("00000000-0000-0000-0000-0000000000a0")
    u.email = "doctor@hasta.in"
    u.role  = MagicMock()
    u.role.value = "DOCTOR"
    return u


# ── record_photo_row ─────────────────────────────────────────────────────────


class TestRecordPhotoRow:
    @pytest.mark.asyncio
    async def test_creates_row_with_pending_watermark(self):
        session = _session()
        user    = _fake_user()

        photo = await record_photo_row(
            session,
            branch_id         = BRANCH,
            encounter_id      = ENCOUNTER,
            patient_id        = PATIENT,
            clinical_note_id  = NOTE,
            storage_key       = "clinical/b/e/photo.png",
            storage_backend   = StorageBackendName.LOCAL,
            content_type      = "image/png",
            size_bytes        = 12345,
            original_filename = "IMG_0001.png",
            photo_type        = PhotoType.BEFORE,
            uploaded_by       = user,
        )

        session.add.assert_called_once_with(photo)
        session.flush.assert_awaited_once()

        # Pin every default the watermark task depends on.
        assert photo.watermark_status == WatermarkStatus.PENDING.value, (
            "New uploads MUST start in PENDING. Any other state and the "
            "watermark sweep will skip them forever."
        )
        assert photo.watermark_key   is None
        assert photo.watermark_error is None
        assert photo.sha256          is None      # populated by the task
        assert photo.deleted_at      is None

        # Correct scope.
        assert photo.branch_id        == BRANCH
        assert photo.encounter_id     == ENCOUNTER
        assert photo.patient_id       == PATIENT
        assert photo.clinical_note_id == NOTE
        assert photo.uploaded_by_id   == user.id

        # Metadata preserved.
        assert photo.storage_key       == "clinical/b/e/photo.png"
        assert photo.storage_backend   == StorageBackendName.LOCAL.value
        assert photo.content_type      == "image/png"
        assert photo.size_bytes        == 12345
        assert photo.original_filename == "IMG_0001.png"
        assert photo.photo_type        == PhotoType.BEFORE.value

        # uploaded_at must be timezone-aware UTC — the migration's
        # TIMESTAMPTZ column will silently convert naive datetimes and
        # introduce a timezone bug that only surfaces at DST boundaries.
        assert photo.uploaded_at.tzinfo is not None

    @pytest.mark.asyncio
    async def test_works_without_uploaded_by(self):
        # Backfilled rows have uploaded_by_id=None. The helper should
        # accept None rather than insisting on a user.
        session = _session()
        photo = await record_photo_row(
            session,
            branch_id         = BRANCH,
            encounter_id      = ENCOUNTER,
            patient_id        = PATIENT,
            clinical_note_id  = None,       # also accepted
            storage_key       = "x.png",
            storage_backend   = StorageBackendName.LOCAL,
            content_type      = "image/jpeg",
            size_bytes        = 100,
            original_filename = None,
            photo_type        = PhotoType.AFTER,
            uploaded_by       = None,
        )
        assert photo.uploaded_by_id   is None
        assert photo.clinical_note_id is None
        assert photo.original_filename is None

    @pytest.mark.asyncio
    async def test_after_photo_type_persists_correctly(self):
        session = _session()
        photo = await record_photo_row(
            session,
            branch_id=BRANCH, encounter_id=ENCOUNTER, patient_id=PATIENT,
            clinical_note_id=None, storage_key="k", storage_backend=StorageBackendName.LOCAL,
            content_type="image/jpeg", size_bytes=1, original_filename=None,
            photo_type=PhotoType.AFTER, uploaded_by=None,
        )
        assert photo.photo_type == "AFTER"

    @pytest.mark.asyncio
    async def test_s3_backend_persists_correctly(self):
        session = _session()
        photo = await record_photo_row(
            session,
            branch_id=BRANCH, encounter_id=ENCOUNTER, patient_id=PATIENT,
            clinical_note_id=None, storage_key="k", storage_backend=StorageBackendName.S3,
            content_type="image/jpeg", size_bytes=1, original_filename=None,
            photo_type=PhotoType.BEFORE, uploaded_by=None,
        )
        assert photo.storage_backend == "S3"


# ── soft_delete_photo_row_by_key ─────────────────────────────────────────────


class TestSoftDeletePhotoRowByKey:
    @pytest.mark.asyncio
    async def test_returns_none_when_no_match(self):
        # Missing row → None, no exception. Pre-backfill photos that
        # live only in JSONB come through this path.
        session = _session()
        result = MagicMock()
        result.scalar_one_or_none = MagicMock(return_value=None)
        session.execute.return_value = result

        out = await soft_delete_photo_row_by_key(
            session, branch_id=BRANCH, storage_key="clinical/missing.png",
        )
        assert out is None
        session.flush.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_sets_deleted_at_on_match(self):
        session = _session()
        fake_row = MagicMock()
        fake_row.deleted_at = None
        result = MagicMock()
        result.scalar_one_or_none = MagicMock(return_value=fake_row)
        session.execute.return_value = result

        out = await soft_delete_photo_row_by_key(
            session, branch_id=BRANCH, storage_key="clinical/b/e/x.png",
        )

        assert out is fake_row
        assert fake_row.deleted_at is not None
        assert fake_row.deleted_at.tzinfo is not None, (
            "deleted_at must be timezone-aware UTC for consistency with uploaded_at"
        )
        session.flush.assert_awaited_once()


# ── audit_photo_url_mint ─────────────────────────────────────────────────────


class TestAuditPhotoUrlMint:
    def _fake_photo(self, variant: str = "watermark") -> MagicMock:
        p = MagicMock()
        p.id            = uuid4()
        p.storage_key   = "clinical/b/e/photo.png"
        p.watermark_key = "clinical/b/e/photo.wm.jpg"
        p.patient_id    = PATIENT
        p.encounter_id  = ENCOUNTER
        return p

    @pytest.mark.asyncio
    async def test_writes_audit_with_READ_SIGNED_URL_action(self):
        session = _session()
        photo = self._fake_photo()
        user  = _fake_user()

        await audit_photo_url_mint(
            session,
            user       = user,
            branch_id  = BRANCH,
            photo      = photo,
            variant    = "watermark",
            ttl_seconds = 300,
            ip_address = "10.0.0.5",
            user_agent = "Mozilla/5.0 (tests)",
            http_path  = "/api/v1/clinical/photos/x/signed-url",
        )

        session.add.assert_called_once()
        entry = session.add.call_args.args[0]
        assert entry.action      == "READ_SIGNED_URL"
        assert entry.entity_type == "ClinicalPhoto"
        assert entry.entity_id   == str(photo.id)
        assert entry.user_id     == user.id
        assert entry.user_email  == "doctor@hasta.in"
        assert entry.user_role   == "DOCTOR"
        assert entry.branch_id   == BRANCH
        assert entry.ip_address  == "10.0.0.5"
        assert entry.http_method == "GET"
        assert entry.http_path   == "/api/v1/clinical/photos/x/signed-url"

    @pytest.mark.asyncio
    async def test_records_which_variant_was_served(self):
        session = _session()
        photo = self._fake_photo()

        # Watermark variant → new_values.storage_key is the watermark key.
        await audit_photo_url_mint(
            session, user=_fake_user(), branch_id=BRANCH, photo=photo,
            variant="watermark", ttl_seconds=300,
        )
        entry = session.add.call_args.args[0]
        assert entry.new_values["variant"]     == "watermark"
        assert entry.new_values["storage_key"] == photo.watermark_key
        assert entry.new_values["ttl_seconds"] == 300

        # Fresh session — original variant → storage_key is the source.
        session2 = _session()
        await audit_photo_url_mint(
            session2, user=_fake_user(), branch_id=BRANCH, photo=photo,
            variant="original", ttl_seconds=60,
        )
        entry2 = session2.add.call_args.args[0]
        assert entry2.new_values["variant"]     == "original"
        assert entry2.new_values["storage_key"] == photo.storage_key
        assert entry2.new_values["ttl_seconds"] == 60

    @pytest.mark.asyncio
    async def test_anonymous_user_produces_null_user_fields(self):
        # If the ``user`` kwarg is None (system-minted URL, not a real
        # staff mint), the audit row must still be writable — NULL user
        # fields are valid on the AuditLog schema.
        session = _session()
        photo = self._fake_photo()
        await audit_photo_url_mint(
            session, user=None, branch_id=BRANCH, photo=photo,
            variant="watermark", ttl_seconds=300,
        )
        entry = session.add.call_args.args[0]
        assert entry.user_id    is None
        assert entry.user_email is None
        assert entry.user_role  is None

    @pytest.mark.asyncio
    async def test_user_agent_truncated_to_500(self):
        # AuditLog.user_agent is String(500); a long UA must be truncated
        # not rejected, or a browser-fingerprint-library UA will 500 the
        # whole signed-URL request.
        session = _session()
        photo = self._fake_photo()
        long_ua = "X" * 1000
        await audit_photo_url_mint(
            session, user=_fake_user(), branch_id=BRANCH, photo=photo,
            variant="watermark", ttl_seconds=300, user_agent=long_ua,
        )
        entry = session.add.call_args.args[0]
        assert len(entry.user_agent) == 500
