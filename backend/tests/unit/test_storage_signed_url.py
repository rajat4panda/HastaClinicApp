"""
Tests for LocalDiskStorage.signed_url + decode_token (P3-02 Turn 2).

The token carries a short-lived JWT that the serving route validates
before streaming a file. These tests pin every failure mode of that
cycle: bad signature, expired token, wrong ``typ`` claim, missing key,
and literal ``..`` inside a filename (must be allowed) vs ``..`` as a
path segment (must be rejected).

Kept pure — no filesystem and no HTTP. The file-serving route's
behaviour is covered by ``test_storage_serve.py``.
"""
from __future__ import annotations

import time

import pytest
from jose import jwt

from app.integrations.storage import (
    LocalDiskStorage,
    StorageError,
)


SECRET = "test-secret-" + "x" * 40


@pytest.fixture
def backend(tmp_path) -> LocalDiskStorage:
    return LocalDiskStorage(
        root                 = tmp_path,
        public_url_prefix    = "/api/v1/storage/file",
        signing_secret       = SECRET,
        default_ttl_seconds  = 300,
    )


class TestSignedUrl:
    def test_signed_url_embeds_token_query_param(self, backend: LocalDiskStorage):
        url = backend.signed_url("clinical/b1/e1/photo.png")
        assert url.startswith("/api/v1/storage/file?token=")

    def test_decode_token_roundtrips_key(self, backend: LocalDiskStorage):
        url   = backend.signed_url("clinical/b1/e1/photo.png", ttl_seconds=60)
        token = url.split("token=", 1)[1]
        assert backend.decode_token(token) == "clinical/b1/e1/photo.png"

    def test_decode_rejects_expired_token(self, backend: LocalDiskStorage):
        # Mint by hand with exp one second in the past.
        token = jwt.encode(
            {"k": "photo.png", "exp": int(time.time()) - 1, "iat": int(time.time()) - 60, "typ": "storage"},
            SECRET, algorithm="HS256",
        )
        with pytest.raises(StorageError, match="expired"):
            backend.decode_token(token)

    def test_decode_rejects_wrong_signature(self, backend: LocalDiskStorage):
        other = LocalDiskStorage(
            root=backend.root, public_url_prefix=backend.public_url_prefix,
            signing_secret="different-secret-" + "y" * 40,
        )
        url   = other.signed_url("photo.png")
        token = url.split("token=", 1)[1]
        with pytest.raises(StorageError, match="Invalid storage token"):
            backend.decode_token(token)

    def test_decode_rejects_wrong_typ(self, backend: LocalDiskStorage):
        # A token signed by the same secret but minted for a different
        # purpose (say, an access token) must not grant storage access.
        token = jwt.encode(
            {"k": "photo.png", "exp": int(time.time()) + 300, "typ": "access"},
            SECRET, algorithm="HS256",
        )
        with pytest.raises(StorageError, match="not minted for storage"):
            backend.decode_token(token)

    def test_decode_rejects_missing_key_claim(self, backend: LocalDiskStorage):
        token = jwt.encode(
            {"exp": int(time.time()) + 300, "typ": "storage"},
            SECRET, algorithm="HS256",
        )
        with pytest.raises(StorageError, match="missing the 'k' claim"):
            backend.decode_token(token)

    def test_decode_rejects_empty_string_key(self, backend: LocalDiskStorage):
        token = jwt.encode(
            {"k": "", "exp": int(time.time()) + 300, "typ": "storage"},
            SECRET, algorithm="HS256",
        )
        with pytest.raises(StorageError, match="missing the 'k' claim"):
            backend.decode_token(token)

    @pytest.mark.parametrize("bad_key", [
        "../escape",
        "a/../../escape",
        "/absolute",
        "with\x00null",
        "",
    ])
    def test_signed_url_rejects_bad_keys_upfront(self, backend: LocalDiskStorage, bad_key: str):
        # Refusing to mint tokens for bad keys closes a class of bug
        # where the serving route would accept a valid signature over
        # a key it will then refuse on the path-traversal check.
        with pytest.raises(StorageError):
            backend.signed_url(bad_key)

    def test_signed_url_accepts_literal_dotdot_inside_filename(self, backend: LocalDiskStorage):
        # 'hello..world.png' is a legitimate filename — only ``..`` as a
        # standalone path segment is rejected.
        url = backend.signed_url("clinical/hello..world.png")
        assert "token=" in url

    def test_custom_ttl_is_honoured(self, backend: LocalDiskStorage):
        url   = backend.signed_url("photo.png", ttl_seconds=10)
        token = url.split("token=", 1)[1]
        payload = jwt.decode(token, SECRET, algorithms=["HS256"])
        # Allow a 2-second fudge for clock skew between mint + decode.
        delta = payload["exp"] - payload["iat"]
        assert 8 <= delta <= 12

    def test_default_ttl_is_used_when_none(self, backend: LocalDiskStorage):
        url   = backend.signed_url("photo.png")
        token = url.split("token=", 1)[1]
        payload = jwt.decode(token, SECRET, algorithms=["HS256"])
        delta = payload["exp"] - payload["iat"]
        assert 290 <= delta <= 310      # default_ttl_seconds = 300
