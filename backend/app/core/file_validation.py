"""
File upload validation (S2.2 — common pen-test finding).

The endpoints that accept uploads today are:

  POST /api/v1/customer/profile/picture
  POST /api/v1/clinical-photos/upload
  POST /api/v1/consents/.../signature

Each is told "this is an image" or "this is a PDF" via the multipart
Content-Type and the filename extension. Both are attacker-controlled.

This module gives endpoints one place to call:

    validated = await validate_upload(
        file,
        allowed=ALLOWED_IMAGE_TYPES,
        max_bytes=5 * 1024 * 1024,
    )

The validator:

  1. Caps the read at max_bytes + 1 and rejects if the file is larger.
     Streams to memory because max sizes here are small (5-15 MB).
  2. Reads the first 8 bytes of the actual content and matches against a
     hardcoded magic-bytes table. The Content-Type the client claimed is
     completely ignored beyond logging.
  3. Compares the detected type against an allow-list. Refuses anything
     else.
  4. Returns the bytes and the *detected* content type (never trust the
     client claim).

This catches:
  - "image.jpg.exe" tricks (extension renaming)
  - Polyglot files that pretend to be one type via headers but are another
    (we don't fully scan — just enforce the prefix)
  - Massively oversized uploads that would exhaust worker memory
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from fastapi import HTTPException, UploadFile, status


# ─── Magic bytes table ──────────────────────────────────────────────────────

# Source: file(1) magic numbers + Wikipedia. Keep this small and explicit; we
# would rather refuse a weird-but-valid image than silently allow a polyglot.

_MAGIC = [
    (b"\xff\xd8\xff",                 "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n",            "image/png"),
    (b"GIF87a",                       "image/gif"),
    (b"GIF89a",                       "image/gif"),
    (b"RIFF",                         "image/webp"),    # plus "WEBP" at byte 8 — verified separately
    (b"%PDF-",                        "application/pdf"),
]

ALLOWED_IMAGE_TYPES = frozenset({"image/jpeg", "image/png", "image/gif", "image/webp"})
ALLOWED_PDF_TYPES   = frozenset({"application/pdf"})
ALLOWED_IMAGE_PDF   = ALLOWED_IMAGE_TYPES | ALLOWED_PDF_TYPES


@dataclass(frozen=True)
class ValidatedUpload:
    content: bytes
    content_type: str
    size: int
    original_filename: str | None


def _detect(prefix: bytes) -> str | None:
    """Return content type detected from magic bytes, or None."""
    for magic, mime in _MAGIC:
        if prefix.startswith(magic):
            if mime == "image/webp":
                # WEBP magic is RIFF...WEBP — verify the WEBP marker at byte 8.
                if len(prefix) >= 12 and prefix[8:12] == b"WEBP":
                    return mime
                continue
            return mime
    return None


async def validate_upload(
    file: UploadFile,
    *,
    allowed: Iterable[str],
    max_bytes: int,
    require_filename: bool = True,
) -> ValidatedUpload:
    """
    Validate and read an uploaded file. Raises HTTPException with a 4xx on
    any validation failure.

    Parameters
    ----------
    file         the FastAPI UploadFile dependency
    allowed      iterable of allowed MIME types (use the constants above)
    max_bytes    hard upper bound on read size; anything over yields 413
    require_filename
                 if True, refuses uploads with no filename (defence
                 against bot scripts that omit it)
    """
    allowed_set = frozenset(allowed)

    if require_filename and not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="filename is required",
        )

    # Read up to max_bytes + 1 so we can detect oversize without holding two
    # full copies in memory.
    chunk = await file.read(max_bytes + 1)
    if len(chunk) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"file exceeds {max_bytes} bytes",
        )

    detected = _detect(chunk[:16])
    if detected is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="could not identify file type from magic bytes",
        )

    if detected not in allowed_set:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"file type '{detected}' not in allowed set: {sorted(allowed_set)}",
        )

    return ValidatedUpload(
        content=chunk,
        content_type=detected,
        size=len(chunk),
        original_filename=file.filename,
    )
