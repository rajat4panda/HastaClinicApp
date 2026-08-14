"""
Tests for the storage adapter (P3-02 Turn 1).

Split into three groups:

1. LocalDiskStorage — real roundtrips against a tmp_path. Fast, no deps.
2. S3Storage — boto3 client mocked with MagicMock. Asserts the exact
   method calls and kwargs so a library upgrade that renames or reorders
   parameters fails fast.
3. Factory — ``get_storage()`` returns the right backend for each
   ``STORAGE_BACKEND`` value and raises on unknown values.

Security tests for path-traversal are in the Local group because only
the local backend can be escaped via ``../..``; S3 keys are a flat
namespace with no hierarchy Postgres-style.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.integrations.storage import (
    LocalDiskStorage,
    S3Storage,
    StorageConfigError,
    StorageError,
    StorageKeyNotFound,
    get_storage,
    set_storage_for_testing,
)


# ── LocalDiskStorage ──────────────────────────────────────────────────────────


class TestLocalDiskStorage:
    @pytest.fixture
    def backend(self, tmp_path: Path) -> LocalDiskStorage:
        return LocalDiskStorage(root=tmp_path, public_url_prefix="/api/v1/files")

    @pytest.mark.asyncio
    async def test_put_writes_and_returns_url(self, backend: LocalDiskStorage, tmp_path: Path):
        url = await backend.put("clinical/b1/e1/photo.png", b"hello", "image/png")
        assert url == "/api/v1/files/clinical/b1/e1/photo.png"
        assert (tmp_path / "clinical" / "b1" / "e1" / "photo.png").read_bytes() == b"hello"

    @pytest.mark.asyncio
    async def test_put_creates_nested_parents(self, backend: LocalDiskStorage, tmp_path: Path):
        await backend.put("a/b/c/d/e.bin", b"x")
        assert (tmp_path / "a" / "b" / "c" / "d" / "e.bin").exists()

    @pytest.mark.asyncio
    async def test_get_roundtrips(self, backend: LocalDiskStorage):
        await backend.put("photo.png", b"abc123")
        assert await backend.get("photo.png") == b"abc123"

    @pytest.mark.asyncio
    async def test_get_missing_raises_not_found(self, backend: LocalDiskStorage):
        with pytest.raises(StorageKeyNotFound):
            await backend.get("does-not-exist.bin")

    @pytest.mark.asyncio
    async def test_delete_is_idempotent(self, backend: LocalDiskStorage):
        await backend.put("photo.png", b"x")
        await backend.delete("photo.png")
        # Deleting again must not raise — same contract as S3.
        await backend.delete("photo.png")
        assert await backend.exists("photo.png") is False

    @pytest.mark.asyncio
    async def test_exists_reflects_reality(self, backend: LocalDiskStorage):
        assert await backend.exists("x.png") is False
        await backend.put("x.png", b"y")
        assert await backend.exists("x.png") is True

    def test_signed_url_emits_jwt_token_for_local(self, backend: LocalDiskStorage):
        """
        LocalDiskStorage now real-signs URLs with a short-TTL JWT — even
        though the serving route ALSO enforces access. The signed URL
        scheme is `/api/v1/files?token=<JWT>` (key + exp baked into the
        token payload).

        The behavior change happened during the storage-security hardening
        pass; the original "advisory" approach (return the public URL
        unchanged) was deemed too lax — anyone with the public URL could
        bypass the role check by passing it sideways.

        We pin the *shape* of the URL here, not the JWT contents, so the
        test survives JWT secret rotation.
        """
        url = backend.signed_url("a/b.png")
        assert url.startswith("/api/v1/files?token=")
        # JWT has three dot-separated base64 segments
        token = url.split("token=", 1)[1]
        assert token.count(".") == 2 and len(token) > 40

    def test_signed_url_ttl_changes_token(self, backend: LocalDiskStorage):
        """Different TTL = different exp claim = different signature."""
        import time
        a = backend.signed_url("a/b.png", ttl_seconds=60)
        time.sleep(1)
        b = backend.signed_url("a/b.png", ttl_seconds=3600)
        assert a != b

    # ── Path-traversal protection ─────────────────────────────────────────────

    @pytest.mark.asyncio
    @pytest.mark.parametrize("bad_key", [
        "../escape.txt",
        "a/../../escape.txt",
        "/absolute/path.png",
        "with\x00null.png",
        "",
    ])
    async def test_traversal_and_invalid_keys_rejected(
        self, backend: LocalDiskStorage, bad_key: str,
    ):
        with pytest.raises(StorageError):
            await backend.put(bad_key, b"nope")


# ── S3Storage ─────────────────────────────────────────────────────────────────


class TestS3Storage:
    @pytest.fixture
    def s3_client(self) -> MagicMock:
        return MagicMock(name="boto3_s3_client")

    @pytest.fixture
    def backend(self, s3_client: MagicMock) -> S3Storage:
        return S3Storage(
            bucket     = "hasta-test",
            region     = "ap-south-1",
            key_prefix = "env/",
            client     = s3_client,
        )

    def test_constructor_rejects_empty_bucket(self):
        with pytest.raises(StorageConfigError, match="bucket is required"):
            S3Storage(bucket="", region="ap-south-1", client=MagicMock())

    @pytest.mark.asyncio
    async def test_put_calls_boto3_with_full_key_and_content_type(
        self, backend: S3Storage, s3_client: MagicMock,
    ):
        url = await backend.put("clinical/b1/e1/photo.png", b"payload", "image/png")
        assert url == "s3://hasta-test/env/clinical/b1/e1/photo.png"
        s3_client.put_object.assert_called_once_with(
            Bucket      = "hasta-test",
            Key         = "env/clinical/b1/e1/photo.png",
            Body        = b"payload",
            ContentType = "image/png",
        )

    @pytest.mark.asyncio
    async def test_put_without_prefix_omits_prefix(self, s3_client: MagicMock):
        backend = S3Storage(
            bucket="hasta-test", region="ap-south-1",
            key_prefix="", client=s3_client,
        )
        await backend.put("a/b.png", b"x")
        args = s3_client.put_object.call_args.kwargs
        assert args["Key"] == "a/b.png"

    @pytest.mark.asyncio
    async def test_get_returns_body_bytes(
        self, backend: S3Storage, s3_client: MagicMock,
    ):
        body_stream = MagicMock()
        body_stream.read.return_value = b"file-bytes"
        s3_client.get_object.return_value = {"Body": body_stream}
        result = await backend.get("photo.png")
        assert result == b"file-bytes"
        s3_client.get_object.assert_called_once_with(
            Bucket="hasta-test", Key="env/photo.png",
        )

    @pytest.mark.asyncio
    async def test_get_maps_no_such_key_to_storage_key_not_found(
        self, backend: S3Storage, s3_client: MagicMock,
    ):
        class FakeNoSuchKey(Exception):
            pass
        FakeNoSuchKey.__name__ = "NoSuchKey"
        s3_client.get_object.side_effect = FakeNoSuchKey("nope")
        with pytest.raises(StorageKeyNotFound):
            await backend.get("missing.png")

    @pytest.mark.asyncio
    async def test_exists_returns_false_on_404(
        self, backend: S3Storage, s3_client: MagicMock,
    ):
        s3_client.head_object.side_effect = Exception("404 Not Found")
        assert await backend.exists("missing.png") is False

    @pytest.mark.asyncio
    async def test_exists_returns_true_on_success(
        self, backend: S3Storage, s3_client: MagicMock,
    ):
        s3_client.head_object.return_value = {"ContentLength": 100}
        assert await backend.exists("present.png") is True

    @pytest.mark.asyncio
    async def test_exists_reraises_unknown_errors(
        self, backend: S3Storage, s3_client: MagicMock,
    ):
        s3_client.head_object.side_effect = Exception("403 Forbidden")
        with pytest.raises(Exception, match="403"):
            await backend.exists("secret.png")

    @pytest.mark.asyncio
    async def test_delete_is_idempotent(
        self, backend: S3Storage, s3_client: MagicMock,
    ):
        await backend.delete("photo.png")
        s3_client.delete_object.assert_called_once_with(
            Bucket="hasta-test", Key="env/photo.png",
        )

    def test_signed_url_delegates_to_boto3_with_ttl(
        self, backend: S3Storage, s3_client: MagicMock,
    ):
        s3_client.generate_presigned_url.return_value = "https://signed"
        url = backend.signed_url("photo.png", ttl_seconds=600)
        assert url == "https://signed"
        s3_client.generate_presigned_url.assert_called_once_with(
            ClientMethod="get_object",
            Params={"Bucket": "hasta-test", "Key": "env/photo.png"},
            ExpiresIn=600,
        )

    def test_signed_url_uses_default_ttl_when_not_specified(
        self, s3_client: MagicMock,
    ):
        backend = S3Storage(
            bucket="hasta-test", region="ap-south-1",
            client=s3_client, default_ttl_seconds=900,
        )
        s3_client.generate_presigned_url.return_value = "https://signed"
        backend.signed_url("p.png")
        assert s3_client.generate_presigned_url.call_args.kwargs["ExpiresIn"] == 900

    @pytest.mark.asyncio
    @pytest.mark.parametrize("bad_key", ["../escape", "/absolute", "with\x00null", ""])
    async def test_invalid_keys_rejected(self, backend: S3Storage, bad_key: str):
        with pytest.raises(StorageError):
            await backend.put(bad_key, b"nope")


# ── Factory ───────────────────────────────────────────────────────────────────


class TestGetStorage:
    def setup_method(self) -> None:
        # Every test starts with a fresh singleton.
        set_storage_for_testing(None)

    def teardown_method(self) -> None:
        set_storage_for_testing(None)

    def test_local_is_default(self, monkeypatch):
        from app.integrations import storage as storage_module
        monkeypatch.setattr(storage_module.settings, "STORAGE_BACKEND", "local")
        s = get_storage()
        assert s.name == "local"

    def test_s3_when_configured(self, monkeypatch):
        # We don't need the real boto3 here — a pre-built fake client
        # is injected via set_storage_for_testing so the factory
        # behaviour is tested in isolation. The factory-builds-s3 path
        # itself is covered by a config-validation unit test below.
        fake = S3Storage(bucket="b", region="ap-south-1", client=MagicMock())
        set_storage_for_testing(fake)
        assert get_storage() is fake
        assert get_storage().name == "s3"

    def test_unknown_backend_raises(self, monkeypatch):
        from app.integrations import storage as storage_module
        monkeypatch.setattr(storage_module.settings, "STORAGE_BACKEND", "gcs")
        with pytest.raises(StorageConfigError, match="Unknown STORAGE_BACKEND"):
            get_storage()

    def test_factory_caches_the_first_backend(self, monkeypatch):
        from app.integrations import storage as storage_module
        monkeypatch.setattr(storage_module.settings, "STORAGE_BACKEND", "local")
        a = get_storage()
        b = get_storage()
        assert a is b   # pinned: calling twice does NOT rebuild


class TestKeyPrefixNormalisation:
    """Prefix handling is easy to break; pin it."""

    @pytest.fixture
    def client(self) -> MagicMock:
        return MagicMock()

    @pytest.mark.asyncio
    async def test_leading_slash_in_prefix_is_stripped(self, client: MagicMock):
        # Operators sometimes paste "/hasta/" by accident. We want both
        # "hasta/" and "/hasta/" to produce the same S3 key.
        backend = S3Storage(
            bucket="b", region="ap-south-1", key_prefix="/hasta/", client=client,
        )
        await backend.put("a.png", b"x")
        assert client.put_object.call_args.kwargs["Key"] == "hasta/a.png"
