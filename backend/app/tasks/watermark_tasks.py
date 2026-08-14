"""
Watermark tasks — P3-02 Turn 2.

Two tasks, one queue.

``watermark_photo(photo_id)``
    Called by ``ClinicalService.upload_photo`` immediately after a row is
    written. Opens the source bytes via the storage adapter, stamps the
    clinic / patient / timestamp footer onto the image via Pillow, writes
    the watermarked variant under a derivative key, and updates the row
    with ``watermark_status = COMPLETED``, ``watermark_key``, ``sha256``,
    and ``size_bytes``.

    Idempotent: the task early-returns if ``watermark_status`` is not
    ``PENDING``, so retries that race with a successful prior run don't
    produce two watermarked files and don't corrupt the row.

``sweep_pending_watermarks(limit)``
    Catch-up task run every 15 minutes from Celery Beat. Re-enqueues
    photos whose ``.delay()`` failed (broker down during upload, worker
    crashed mid-watermark) or whose direct call was never made (the
    Turn 1 backfill set backfilled rows to ``SKIPPED``; Ops can flip
    a batch to ``PENDING`` to trigger the retrofit).

The watermark itself is deliberately simple — clinic name + HAC code +
ISO timestamp + a short photo-id prefix, painted in the bottom-right
corner. The goal is audit evidence ("this photo came from our clinic
for this patient on this date"), not branding. A full design pass on
the visual treatment can come later without any schema change.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import select, update

from app.worker import celery_app


logger = logging.getLogger(__name__)


# ── Helpers ──────────────────────────────────────────────────────────────────


def _run(coro):
    """Run an async coroutine from a sync Celery task."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _derive_watermark_key(source_key: str) -> str:
    """Turn ``clinical/<b>/<e>/<uuid>.png`` into
    ``clinical/<b>/<e>/<uuid>.wm.jpg``.

    We always write watermarked images as JPEG — they render faster in
    the UI gallery, the watermark itself is lossy-friendly, and keeping
    the extension stable means the gallery UI doesn't need a
    per-photo content-type lookup.
    """
    if "." in source_key.rsplit("/", 1)[-1]:
        stem, _ = source_key.rsplit(".", 1)
    else:
        stem = source_key
    return f"{stem}.wm.jpg"


def _stamp_image(
    src_bytes: bytes,
    *,
    clinic_name: str,
    hac_code: str,
    photo_id_short: str,
    taken_at: datetime,
) -> bytes:
    """Render the watermark onto ``src_bytes`` and return JPEG bytes.

    Kept free of DB / storage concerns so the test suite can exercise
    watermark rendering as a pure function — pass bytes in, inspect
    bytes out, no mocks required.
    """
    from PIL import Image, ImageDraw, ImageFont

    with Image.open(io.BytesIO(src_bytes)) as src:
        # Convert to RGB so JPEG output works regardless of the source
        # mode (RGBA PNGs, indexed PNGs, etc.).
        img = src.convert("RGB")

        # Two-line footer overlay, bottom-right corner.
        line_1 = f"{clinic_name} · HAC {hac_code}"
        line_2 = f"{taken_at.astimezone(timezone.utc).strftime('%d %b %Y %H:%M UTC')} · #{photo_id_short}"

        # Pillow's bundled default font scales poorly with image size;
        # we pick a pixel size proportional to the shorter edge so the
        # footer reads on both 800x600 previews and 4032x3024 originals.
        short_edge = min(img.size)
        font_size  = max(11, int(short_edge / 60))
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", font_size)
        except (OSError, IOError):
            # DejaVu may not be present on minimal images; fall back to
            # Pillow's builtin bitmap font (always available, no TTF needed).
            font = ImageFont.load_default()

        draw = ImageDraw.Draw(img)

        # Measure both lines so the translucent background sizes correctly.
        def _size(text: str) -> tuple[int, int]:
            # textbbox returns (left, top, right, bottom)
            box = draw.textbbox((0, 0), text, font=font)
            return box[2] - box[0], box[3] - box[1]

        w1, h1 = _size(line_1)
        w2, h2 = _size(line_2)
        pad = max(4, font_size // 2)
        box_w = max(w1, w2) + 2 * pad
        box_h = h1 + h2 + 3 * pad
        x0    = img.size[0] - box_w - pad
        y0    = img.size[1] - box_h - pad

        # Semi-opaque black rectangle under the text so it's legible on
        # any background. We draw directly onto RGB (no alpha compositing)
        # with a flat colour that works uniformly.
        draw.rectangle(
            [x0, y0, x0 + box_w, y0 + box_h],
            fill=(0, 0, 0),
        )
        draw.text((x0 + pad, y0 + pad),            line_1, fill=(255, 255, 255), font=font)
        draw.text((x0 + pad, y0 + pad * 2 + h1),   line_2, fill=(230, 230, 230), font=font)

        out = io.BytesIO()
        img.save(out, format="JPEG", quality=88, optimize=True)
        return out.getvalue()


# ── watermark_photo ──────────────────────────────────────────────────────────


@celery_app.task(
    name="app.tasks.watermark_tasks.watermark_photo",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    queue="pdf_gen",
)
def watermark_photo(self, photo_id: str) -> Optional[str]:
    """Render + store the watermarked variant of a clinical photo.

    Returns the watermark storage key on success, or ``None`` if the
    row was not in ``PENDING`` state (already processed, or never
    enqueued).
    """
    return _run(_watermark_async(self, photo_id))


async def _watermark_async(task, photo_id: str) -> Optional[str]:
    from app.core.database import AsyncSessionLocal
    from app.db.models.branch import Branch
    from app.db.models.clinical_photo import ClinicalPhoto, WatermarkStatus
    from app.db.models.patient import Patient
    from app.integrations.storage import StorageError, StorageKeyNotFound, get_storage

    try:
        async with AsyncSessionLocal() as session:
            photo = (await session.execute(
                select(ClinicalPhoto).where(ClinicalPhoto.id == UUID(photo_id))
            )).scalar_one_or_none()

            if photo is None:
                logger.error("watermark: photo %s not found — skipping", photo_id)
                return None

            if photo.watermark_status != WatermarkStatus.PENDING.value:
                logger.info(
                    "watermark: photo %s status=%s — skipping (idempotent)",
                    photo_id, photo.watermark_status,
                )
                return None

            patient = (await session.execute(
                select(Patient).where(Patient.id == photo.patient_id)
            )).scalar_one_or_none()
            branch = (await session.execute(
                select(Branch).where(Branch.id == photo.branch_id)
            )).scalar_one_or_none()

            storage = get_storage()

            # 1. Load source bytes.
            try:
                src_bytes = await storage.get(photo.storage_key)
            except StorageKeyNotFound:
                # The file is gone. Mark FAILED with a clear message so
                # the retrofit sweep never picks it up again.
                await session.execute(
                    update(ClinicalPhoto)
                    .where(ClinicalPhoto.id == photo.id)
                    .values(
                        watermark_status = WatermarkStatus.FAILED.value,
                        watermark_error  = "source file missing",
                    )
                )
                await session.commit()
                logger.error("watermark: source missing for %s key=%s",
                             photo_id, photo.storage_key)
                return None

            # 2. Render.
            wm_bytes = _stamp_image(
                src_bytes,
                clinic_name   = branch.name if branch else "HASTA Clinic",
                hac_code      = patient.hac_code if patient else "UNKNOWN",
                photo_id_short = str(photo.id)[:8].upper(),
                taken_at      = photo.uploaded_at,
            )

            # 3. Write the watermarked variant.
            wm_key = _derive_watermark_key(photo.storage_key)
            await storage.put(wm_key, wm_bytes, content_type="image/jpeg")

            # 4. Persist: status + key + metadata the retrofit path also
            #    needs (size_bytes + sha256 of the SOURCE, not the wm).
            sha256 = hashlib.sha256(src_bytes).hexdigest()
            await session.execute(
                update(ClinicalPhoto)
                .where(ClinicalPhoto.id == photo.id)
                .values(
                    watermark_status = WatermarkStatus.COMPLETED.value,
                    watermark_key    = wm_key,
                    watermark_error  = None,
                    sha256           = sha256,
                    # size_bytes may already be set for fresh uploads; only
                    # overwrite if NULL (i.e. backfilled row we're retrofitting).
                    size_bytes       = ClinicalPhoto.size_bytes.op('COALESCE')(len(src_bytes))
                                       if photo.size_bytes is None
                                       else photo.size_bytes,
                )
            )
            await session.commit()

            logger.info(
                "watermark: completed photo=%s src_key=%s wm_key=%s bytes_in=%d bytes_out=%d",
                photo_id, photo.storage_key, wm_key, len(src_bytes), len(wm_bytes),
            )
            return wm_key

    except StorageError as exc:
        logger.exception("watermark: storage error for %s", photo_id)
        # Mark FAILED and stop retrying on storage-layer errors — a retry
        # on a 403/404 rarely recovers and just fills the log.
        try:
            async with AsyncSessionLocal() as session:
                await session.execute(
                    update(ClinicalPhoto)
                    .where(ClinicalPhoto.id == UUID(photo_id))
                    .values(
                        watermark_status = "FAILED",
                        watermark_error  = str(exc)[:500],
                    )
                )
                await session.commit()
        except Exception:
            logger.exception("watermark: secondary failure recording FAILED state")
        return None

    except Exception as exc:
        logger.exception("watermark: error processing %s", photo_id)
        # Soft failures (Pillow decode issue, transient storage glitch)
        # bubble up as a retry. After max_retries the task gives up and
        # the sweep will try again on its next schedule.
        raise task.retry(exc=exc)


# ── sweep_pending_watermarks (catch-up) ──────────────────────────────────────


@celery_app.task(
    name="app.tasks.watermark_tasks.sweep_pending_watermarks",
    queue="default",
)
def sweep_pending_watermarks(limit: int = 100) -> int:
    """Enqueue ``watermark_photo`` for any photo still in ``PENDING``.

    Covers the case where ``upload_photo`` committed the row but the
    ``.delay()`` enqueue failed (broker outage, worker panic). The
    ``watermark_photo`` task is idempotent on status, so a race between
    this sweep and an already-running worker doesn't cause duplicate
    watermarks.

    Returns the number of photos nudged.
    """
    return _run(_sweep_async(limit))


async def _sweep_async(limit: int) -> int:
    from app.core.database import AsyncSessionLocal
    from app.db.models.clinical_photo import ClinicalPhoto, WatermarkStatus

    count = 0
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(
            select(ClinicalPhoto.id)
            .where(
                ClinicalPhoto.watermark_status == WatermarkStatus.PENDING.value,
                ClinicalPhoto.deleted_at.is_(None),
            )
            .order_by(ClinicalPhoto.uploaded_at.asc())
            .limit(limit)
        )).scalars().all()

        for pid in rows:
            try:
                watermark_photo.delay(str(pid))
                count += 1
            except Exception:
                logger.exception("watermark: sweep failed to enqueue %s", pid)

    if count:
        logger.info("watermark: sweep enqueued %d pending photos", count)
    return count


# ── retrofit_backfilled_photos (manual Ops trigger) ───────────────────────────


@celery_app.task(
    name="app.tasks.watermark_tasks.retrofit_backfilled_photos",
    queue="default",
)
def retrofit_backfilled_photos(limit: int = 100) -> int:
    """Flip SKIPPED rows to PENDING so ``sweep_pending_watermarks`` picks
    them up. Intended to be invoked manually by Ops (via a management
    endpoint or ``celery call``), not from Beat, so clinics choose when
    to pay the retrofit cost.

    Only rows whose source file is still present in storage are flipped.
    Rows whose file is gone stay SKIPPED and are logged for triage.
    """
    return _run(_retrofit_async(limit))


async def _retrofit_async(limit: int) -> int:
    from app.core.database import AsyncSessionLocal
    from app.db.models.clinical_photo import ClinicalPhoto, WatermarkStatus
    from app.integrations.storage import get_storage

    storage  = get_storage()
    flipped  = 0
    missing  = 0

    async with AsyncSessionLocal() as session:
        rows = (await session.execute(
            select(ClinicalPhoto)
            .where(
                ClinicalPhoto.watermark_status == WatermarkStatus.SKIPPED.value,
                ClinicalPhoto.deleted_at.is_(None),
            )
            .order_by(ClinicalPhoto.uploaded_at.asc())
            .limit(limit)
        )).scalars().all()

        for photo in rows:
            if await storage.exists(photo.storage_key):
                await session.execute(
                    update(ClinicalPhoto)
                    .where(ClinicalPhoto.id == photo.id)
                    .values(watermark_status = WatermarkStatus.PENDING.value)
                )
                flipped += 1
            else:
                missing += 1

        await session.commit()

    logger.info(
        "watermark: retrofit scanned=%d flipped=%d missing=%d",
        flipped + missing, flipped, missing,
    )
    return flipped
