"""
Photo dual-write + audit helpers — P3-02 Turn 2.

Lifted out of ``ClinicalService`` so the edits to ``service.py`` stay
tiny and reviewable. These functions implement:

* ``record_photo_row``      — insert a ``ClinicalPhoto`` row alongside
                              the existing JSONB append + disk write,
                              and enqueue the watermark task.
* ``soft_delete_photo_row`` — mark the matching row deleted and remove
                              the watermark derivative.
* ``audit_photo_url_mint``  — append an ``AuditLog`` entry when a
                              signed URL is minted so we have a
                              per-read trail of who saw what.

Tests import these directly; the service just calls through.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.audit import AuditLog
from app.db.models.clinical_photo import (
    ClinicalPhoto,
    PhotoType,
    StorageBackendName,
    WatermarkStatus,
)
from app.db.models.user import User


logger = logging.getLogger(__name__)


async def record_photo_row(
    session: AsyncSession,
    *,
    branch_id:    UUID,
    encounter_id: UUID,
    patient_id:   UUID,
    clinical_note_id: Optional[UUID],
    storage_key:  str,
    storage_backend: StorageBackendName,
    content_type: str,
    size_bytes:   int,
    original_filename: Optional[str],
    photo_type:   PhotoType,
    uploaded_by:  Optional[User],
) -> ClinicalPhoto:
    """INSERT a ``ClinicalPhoto`` row for an upload that has already been
    written to storage and appended to the JSONB array.

    The Celery ``watermark_photo`` task is enqueued by the caller —
    keeping it out of this helper means unit tests can exercise the
    DB write without a broker.
    """
    now   = datetime.now(timezone.utc)
    photo = ClinicalPhoto(
        id                 = uuid4(),
        branch_id          = branch_id,
        encounter_id       = encounter_id,
        patient_id         = patient_id,
        clinical_note_id   = clinical_note_id,
        photo_type         = photo_type.value,
        storage_key        = storage_key,
        storage_backend    = storage_backend.value,
        content_type       = content_type,
        size_bytes         = size_bytes,
        original_filename  = original_filename,
        sha256             = None,     # populated by watermark task
        watermark_status   = WatermarkStatus.PENDING.value,
        watermark_key      = None,
        watermark_error    = None,
        uploaded_by_id     = uploaded_by.id if uploaded_by else None,
        uploaded_at        = now,
        deleted_at         = None,
    )
    session.add(photo)
    await session.flush()
    return photo


async def soft_delete_photo_row_by_key(
    session: AsyncSession,
    *,
    branch_id:   UUID,
    storage_key: str,
) -> Optional[ClinicalPhoto]:
    """Look up the row matching ``storage_key`` and flag it deleted.

    Returns the matched row (now soft-deleted) so the caller can also
    delete the watermark derivative, or ``None`` if no live row was
    found — e.g. a pre-backfill photo the JSONB still references,
    which we can just drop from JSONB without a DB trace.
    """
    q = select(ClinicalPhoto).where(
        ClinicalPhoto.storage_key == storage_key,
        ClinicalPhoto.branch_id   == branch_id,
        ClinicalPhoto.deleted_at.is_(None),
    )
    row = (await session.execute(q)).scalar_one_or_none()
    if row is None:
        return None
    row.deleted_at = datetime.now(timezone.utc)
    await session.flush()
    return row


async def audit_photo_url_mint(
    session: AsyncSession,
    *,
    user:       Optional[User],
    branch_id:  UUID,
    photo:      ClinicalPhoto,
    variant:    str,
    ttl_seconds: int,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    http_path:  Optional[str] = None,
) -> None:
    """Append an immutable audit row recording that ``user`` minted a
    signed URL for ``photo``. Audit at mint (once per request), not at
    serve (would flood on browser image prefetch).
    """
    entry = AuditLog(
        user_id     = user.id        if user else None,
        user_email  = user.email     if user else None,
        user_role   = user.role.value if user and user.role else None,
        branch_id   = branch_id,
        ip_address  = ip_address,
        user_agent  = (user_agent or "")[:500] or None,
        action      = "READ_SIGNED_URL",
        entity_type = "ClinicalPhoto",
        entity_id   = str(photo.id),
        new_values  = {
            "variant":     variant,
            "ttl_seconds": ttl_seconds,
            "storage_key": photo.storage_key if variant == "original" else photo.watermark_key,
            "patient_id":  str(photo.patient_id),
            "encounter_id": str(photo.encounter_id),
        },
        http_method = "GET",
        http_path   = http_path,
    )
    session.add(entry)
    await session.flush()
