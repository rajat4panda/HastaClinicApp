"""
Storage adapter — P3-02 Turn 1.

A thin async interface for putting/getting/deleting binary blobs
(photos, PDFs, signature images) with two concrete backends:

* ``LocalDiskStorage``   — writes to ``UPLOADS_DIR`` on the shared volume.
                           This is what the platform uses today.
* ``S3Storage``          — writes to an S3-compatible bucket via boto3.
                           Works against AWS S3, MinIO, DigitalOcean Spaces,
                           Wasabi — anything that speaks the S3 API.

Selection is driven by ``settings.STORAGE_BACKEND`` (``local`` or ``s3``).
The module exports ``get_storage()`` which returns a singleton for the
configured backend.

Design choices worth knowing
----------------------------
1. **Bytes in, bytes out.** Not streams. The photo sizes we handle
   (≤10 MB) fit comfortably in memory, and bytes-based APIs are trivial
   to unit-test. If we ever start handling multi-GB assets, swap this
   for streaming — the consumer side is the only code that will need
   to change.

2. **Async wraps sync.** boto3 is synchronous; rather than adopt
   ``aioboto3`` (another heavy dep), we wrap boto3 calls in
   ``asyncio.to_thread()``. Local-disk calls use the same wrapping so
   both backends share an identical contract.

3. **Signed URLs.** S3 backend returns genuine presigned URLs via
   ``generate_presigned_url``. Local backend returns a relative path
   like ``/api/v1/clinical/photos/file/<key>`` — the signing/TTL
   semantics are enforced by the route handler that serves the file
   (adding that handler is Turn 2's job). This lets the module signature
   stay the same across backends; callers never branch on backend type.

4. **Key format is the caller's problem.** This module does not invent
   keys. Callers pass in strings like
   ``clinical/<branch>/<encounter>/<uuid>.png``. Keeping key policy
   outside the adapter means migration from disk paths to S3 keys is
   a config change, not a code change.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from pathlib import Path
from typing import Optional, Protocol, runtime_checkable

from jose import jwt

from app.core.config import settings


logger = logging.getLogger(__name__)


# Error classes — callers catch ``StorageError`` and don't care which backend
# produced it. Subclasses let tests assert specifics.

class StorageError(Exception):
    """Base for all storage-adapter errors."""


class StorageKeyNotFound(StorageError):
    """GET/DELETE on a missing key."""


class StorageConfigError(StorageError):
    """Config is missing or inconsistent — raised at import/factory time."""


# ── Protocol ──────────────────────────────────────────────────────────────────


@runtime_checkable
class StorageBackend(Protocol):
    """Contract every backend implements.

    All I/O methods are async so call sites stay consistent across
    backends; the local backend internally uses ``to_thread`` to keep
    the event loop free.
    """

    name: str

    async def put(
        self,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> str:
        """Store ``data`` under ``key``. Return the canonical URL/path
        that the platform should persist alongside the row.

        For local disk this is a repo-relative URL (``/api/v1/.../file/<key>``).
        For S3 this is the ``s3://bucket/key`` URI. Neither is a signed URL;
        callers that need a signed URL call :meth:`signed_url`.
        """
        ...

    async def get(self, key: str) -> bytes:
        """Return the bytes stored under ``key``.

        Raises :class:`StorageKeyNotFound` if the key does not exist.
        """
        ...

    async def delete(self, key: str) -> None:
        """Delete ``key``. Idempotent — missing key is NOT an error."""
        ...

    async def exists(self, key: str) -> bool:
        """Return True if ``key`` is present in the backend."""
        ...

    def signed_url(self, key: str, ttl_seconds: Optional[int] = None) -> str:
        """Return a time-limited URL that allows a direct read without
        going through our API. Sync because the signing is pure HMAC,
        no network call.

        Local backend: returns a relative URL; TTL is advisory and
        enforced by the route handler (Turn 2).
        """
        ...


# ── LocalDiskStorage ──────────────────────────────────────────────────────────


class LocalDiskStorage:
    """Writes to the shared uploads volume. Matches the on-disk layout
    already in use by ``clinical/service.py`` and ``tasks/pdf_tasks.py``
    so existing files remain readable."""

    name = "local"

    def __init__(
        self,
        root: Optional[Path] = None,
        public_url_prefix: str = "/api/v1/storage/file",
        signing_secret: Optional[str] = None,
        default_ttl_seconds: int = 300,
    ):
        self.root = Path(root or os.getenv("UPLOADS_DIR", "/app/uploads"))
        self.public_url_prefix = public_url_prefix.rstrip("/")
        # Signing secret is the platform's SECRET_KEY by default. Separating
        # this lets tests pin a known secret without monkeypatching settings.
        self._signing_secret = signing_secret or settings.SECRET_KEY
        self.default_ttl_seconds = default_ttl_seconds

    # ── Internal ──────────────────────────────────────────────────────────────

    def _path_for(self, key: str) -> Path:
        """Resolve a key to an on-disk path, with traversal protection.

        ``key`` is treated as a path relative to ``self.root``.  We
        resolve it and then confirm the resolved path is still inside
        ``self.root`` — so a malicious key like ``../../etc/passwd``
        raises instead of escaping the volume.
        """
        if not key or key.startswith("/") or "\x00" in key:
            raise StorageError(f"Invalid key: {key!r}")
        dest = (self.root / key).resolve()
        try:
            dest.relative_to(self.root.resolve())
        except ValueError:
            raise StorageError(f"Key escapes storage root: {key!r}")
        return dest

    # ── API ───────────────────────────────────────────────────────────────────

    async def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        def _write() -> None:
            path = self._path_for(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

        await asyncio.to_thread(_write)
        return f"{self.public_url_prefix}/{key}"

    async def get(self, key: str) -> bytes:
        def _read() -> bytes:
            path = self._path_for(key)
            if not path.exists():
                raise StorageKeyNotFound(key)
            return path.read_bytes()
        return await asyncio.to_thread(_read)

    async def delete(self, key: str) -> None:
        def _delete() -> None:
            path = self._path_for(key)
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                raise StorageError(f"Delete failed: {exc}") from exc
        await asyncio.to_thread(_delete)

    async def exists(self, key: str) -> bool:
        def _exists() -> bool:
            return self._path_for(key).exists()
        return await asyncio.to_thread(_exists)

    def signed_url(self, key: str, ttl_seconds: Optional[int] = None) -> str:
        """Return a URL carrying a short-lived JWT token that the serving
        route validates before streaming the file.

        The token is a minimal JWT (HS256, signed with SECRET_KEY)
        carrying the storage key and an expiry. The serving route at
        ``{public_url_prefix}`` decodes and validates it — this is how
        local deployments get TTL semantics that match S3's presigned
        URLs. Callers that already have an authenticated session still
        need the token; reverse proxies that strip auth headers on
        image fetches (happens with browser <img> preload) won't break
        access because the token stands alone.
        """
        # Reject bad keys up-front so the URL we mint is never one that
        # the serving route will refuse. Mirrors _path_for validation.
        if not key or key.startswith("/") or "\x00" in key or ".." in key.split("/"):
            raise StorageError(f"Invalid key: {key!r}")

        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl_seconds
        now = int(time.time())
        token = jwt.encode(
            {"k": key, "exp": now + ttl, "iat": now, "typ": "storage"},
            self._signing_secret,
            algorithm="HS256",
        )
        # jwt.encode returns str on python-jose; coerce to str just in case.
        return f"{self.public_url_prefix}?token={token}"

    def decode_token(self, token: str) -> str:
        """Validate a local-storage token and return the storage key it
        was minted for. Raises :class:`StorageError` on any validation
        failure (expired, wrong typ, wrong signature, missing key).

        The serving route calls this; tests call this directly to pin
        the token's expiry and typ semantics.
        """
        try:
            payload = jwt.decode(
                token, self._signing_secret, algorithms=["HS256"],
            )
        except jwt.ExpiredSignatureError:
            raise StorageError("Storage token has expired")
        except jwt.JWTError as exc:
            raise StorageError(f"Invalid storage token: {exc}")
        if payload.get("typ") != "storage":
            raise StorageError("Token was not minted for storage access")
        key = payload.get("k")
        if not isinstance(key, str) or not key:
            raise StorageError("Token is missing the 'k' claim")
        return key


# ── S3Storage ─────────────────────────────────────────────────────────────────


class S3Storage:
    """S3-compatible backend. Works against AWS S3, MinIO, DigitalOcean
    Spaces, Wasabi — any service that accepts the AWS Signature v4
    protocol."""

    name = "s3"

    def __init__(
        self,
        *,
        bucket: str,
        region: str,
        key_prefix: str = "",
        access_key_id: Optional[str] = None,
        secret_access_key: Optional[str] = None,
        endpoint_url: Optional[str] = None,
        default_ttl_seconds: int = 300,
        client=None,
    ):
        if not bucket:
            raise StorageConfigError("S3Storage: bucket is required")

        self.bucket     = bucket
        self.region     = region
        self.key_prefix = key_prefix.lstrip("/")  # never begin with /
        self.default_ttl_seconds = default_ttl_seconds

        if client is not None:
            # Dependency-injected for tests. No boto3 import happens.
            self._client = client
        else:
            try:
                import boto3  # noqa: WPS433  — soft dep, only needed when configured
            except ImportError as exc:
                raise StorageConfigError(
                    "boto3 is not installed but STORAGE_BACKEND=s3. "
                    "Add boto3 to requirements.txt or set STORAGE_BACKEND=local."
                ) from exc

            kwargs: dict = {"region_name": region}
            if endpoint_url:
                kwargs["endpoint_url"] = endpoint_url
            if access_key_id and secret_access_key:
                kwargs["aws_access_key_id"]     = access_key_id
                kwargs["aws_secret_access_key"] = secret_access_key

            self._client = boto3.client("s3", **kwargs)

    # ── Internal ──────────────────────────────────────────────────────────────

    def _full_key(self, key: str) -> str:
        if not key or key.startswith("/") or "\x00" in key:
            raise StorageError(f"Invalid key: {key!r}")
        # Reject ``..`` as a path segment so S3 behaviour matches the
        # local-disk backend's traversal protection. S3 keys are a flat
        # namespace — ``..`` is technically valid as a literal segment,
        # but accepting it would mean a key that's rejected in dev
        # (local) silently succeeds in prod (S3). That's the class of
        # drift we want to prevent, not preserve.
        if ".." in key.split("/"):
            raise StorageError(f"Invalid key: {key!r}")
        return f"{self.key_prefix}{key}" if self.key_prefix else key

    # ── API ───────────────────────────────────────────────────────────────────

    async def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        full_key = self._full_key(key)
        def _put() -> None:
            self._client.put_object(
                Bucket=self.bucket,
                Key=full_key,
                Body=data,
                ContentType=content_type,
            )
        await asyncio.to_thread(_put)
        return f"s3://{self.bucket}/{full_key}"

    async def get(self, key: str) -> bytes:
        full_key = self._full_key(key)
        def _get() -> bytes:
            try:
                resp = self._client.get_object(Bucket=self.bucket, Key=full_key)
            except Exception as exc:
                # boto3 raises ClientError with a code="NoSuchKey". We
                # catch broadly and re-raise as our domain error.
                name = type(exc).__name__
                if "NoSuchKey" in str(exc) or name == "NoSuchKey":
                    raise StorageKeyNotFound(full_key) from exc
                raise
            return resp["Body"].read()
        return await asyncio.to_thread(_get)

    async def delete(self, key: str) -> None:
        full_key = self._full_key(key)
        def _delete() -> None:
            # delete_object is idempotent — S3 returns 204 whether or not the
            # key existed. No try/except needed for "already gone".
            self._client.delete_object(Bucket=self.bucket, Key=full_key)
        await asyncio.to_thread(_delete)

    async def exists(self, key: str) -> bool:
        full_key = self._full_key(key)
        def _head() -> bool:
            try:
                self._client.head_object(Bucket=self.bucket, Key=full_key)
                return True
            except Exception as exc:
                msg = str(exc)
                if "404" in msg or "NoSuchKey" in msg or "NotFound" in msg:
                    return False
                raise
        return await asyncio.to_thread(_head)

    def signed_url(self, key: str, ttl_seconds: Optional[int] = None) -> str:
        full_key = self._full_key(key)
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl_seconds
        # generate_presigned_url is a pure HMAC operation — no network.
        return self._client.generate_presigned_url(
            ClientMethod="get_object",
            Params={"Bucket": self.bucket, "Key": full_key},
            ExpiresIn=ttl,
        )


# ── Factory / singleton ───────────────────────────────────────────────────────


_STORAGE: Optional[StorageBackend] = None


def get_storage() -> StorageBackend:
    """Return the process-wide storage backend.

    First call builds the instance from ``settings``. Subsequent calls
    return the same instance. In tests, use ``set_storage_for_testing``
    to inject a double — do NOT import and mutate ``_STORAGE`` directly.
    """
    global _STORAGE
    if _STORAGE is not None:
        return _STORAGE

    backend = (settings.STORAGE_BACKEND or "local").lower()

    if backend == "local":
        _STORAGE = LocalDiskStorage(
            default_ttl_seconds = settings.STORAGE_SIGNED_URL_TTL_SECONDS,
        )
    elif backend == "s3":
        _STORAGE = S3Storage(
            bucket              = settings.S3_BUCKET,
            region              = settings.S3_REGION,
            key_prefix          = settings.S3_KEY_PREFIX,
            access_key_id       = settings.S3_ACCESS_KEY_ID       or None,
            secret_access_key   = settings.S3_SECRET_ACCESS_KEY   or None,
            endpoint_url        = settings.S3_ENDPOINT_URL        or None,
            default_ttl_seconds = settings.STORAGE_SIGNED_URL_TTL_SECONDS,
        )
    else:
        raise StorageConfigError(
            f"Unknown STORAGE_BACKEND={backend!r}; expected 'local' or 's3'"
        )

    logger.info("storage: initialised backend=%s", _STORAGE.name)
    return _STORAGE


def set_storage_for_testing(backend: Optional[StorageBackend]) -> None:
    """Replace the process-wide storage singleton (tests only)."""
    global _STORAGE
    _STORAGE = backend
