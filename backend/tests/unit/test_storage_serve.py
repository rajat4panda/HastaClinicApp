"""
Tests for the /api/v1/storage/file serving route (P3-02 Turn 2).

Mocks ``get_storage`` with a per-test fake backend so we exercise the
route's token-validation and response behaviour without touching the
filesystem. The adapter's own signed_url + decode_token cycle is
exercised in ``test_storage_signed_url.py``.
"""
from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt

from app.api.v1.storage_serve import router as storage_serve_router
from app.integrations.storage import LocalDiskStorage, S3Storage


SECRET = "test-secret-" + "z" * 40


@pytest.fixture
def app(tmp_path: Path):
    """Minimal FastAPI app mounting just the storage-serve router."""
    a = FastAPI()
    a.include_router(storage_serve_router, prefix="/api/v1")
    return a


@pytest.fixture
def local_backend(tmp_path: Path) -> LocalDiskStorage:
    return LocalDiskStorage(
        root                 = tmp_path,
        public_url_prefix    = "/api/v1/storage/file",
        signing_secret       = SECRET,
        default_ttl_seconds  = 300,
    )


class TestRoute:
    def test_200_on_valid_token_and_existing_file(self, app, tmp_path: Path, local_backend):
        # Put a real file on disk.
        (tmp_path / "a").mkdir()
        (tmp_path / "a" / "b.png").write_bytes(b"PNG-BYTES")

        url = local_backend.signed_url("a/b.png", ttl_seconds=60)
        token = url.split("token=", 1)[1]

        with patch("app.api.v1.storage_serve.get_storage", return_value=local_backend):
            with TestClient(app) as client:
                r = client.get(f"/api/v1/storage/file?token={token}")
        assert r.status_code == 200
        assert r.content == b"PNG-BYTES"

    def test_401_on_missing_token(self, app, local_backend):
        with patch("app.api.v1.storage_serve.get_storage", return_value=local_backend):
            with TestClient(app) as client:
                r = client.get("/api/v1/storage/file")
        # FastAPI's own Query(...) validation kicks in first — 422 for
        # a missing required query param, which is the correct API shape.
        assert r.status_code in (401, 422)

    def test_401_on_expired_token(self, app, local_backend):
        expired = jwt.encode(
            {"k": "x.png", "exp": int(time.time()) - 1, "typ": "storage"},
            SECRET, algorithm="HS256",
        )
        with patch("app.api.v1.storage_serve.get_storage", return_value=local_backend):
            with TestClient(app) as client:
                r = client.get(f"/api/v1/storage/file?token={expired}")
        assert r.status_code == 401
        assert "expired" in r.json()["detail"].lower()

    def test_401_on_wrong_signature(self, app, local_backend):
        other = jwt.encode(
            {"k": "x.png", "exp": int(time.time()) + 60, "typ": "storage"},
            "wrong-secret-" + "q" * 40, algorithm="HS256",
        )
        with patch("app.api.v1.storage_serve.get_storage", return_value=local_backend):
            with TestClient(app) as client:
                r = client.get(f"/api/v1/storage/file?token={other}")
        assert r.status_code == 401

    def test_401_on_wrong_typ(self, app, local_backend):
        # Access-token-shaped JWT signed with the right secret must
        # still be rejected — typ enforces that only storage-minted
        # tokens grant file access.
        access = jwt.encode(
            {"k": "x.png", "exp": int(time.time()) + 60, "typ": "access"},
            SECRET, algorithm="HS256",
        )
        with patch("app.api.v1.storage_serve.get_storage", return_value=local_backend):
            with TestClient(app) as client:
                r = client.get(f"/api/v1/storage/file?token={access}")
        assert r.status_code == 401

    def test_404_when_token_valid_but_file_missing(self, app, local_backend):
        url = local_backend.signed_url("ghost.png", ttl_seconds=60)
        token = url.split("token=", 1)[1]

        with patch("app.api.v1.storage_serve.get_storage", return_value=local_backend):
            with TestClient(app) as client:
                r = client.get(f"/api/v1/storage/file?token={token}")
        assert r.status_code == 404

    def test_409_when_backend_is_not_local(self, app):
        # S3 deployments don't use this route — signed S3 URLs go
        # straight to AWS. 409 surfaces the misuse clearly in logs.
        from unittest.mock import MagicMock
        fake_s3 = S3Storage(bucket="b", region="ap-south-1", client=MagicMock())

        # Mint a valid-shape token anyway (client code doesn't matter — the
        # route rejects S3 before even decoding).
        token = jwt.encode(
            {"k": "x.png", "exp": int(time.time()) + 60, "typ": "storage"},
            SECRET, algorithm="HS256",
        )

        with patch("app.api.v1.storage_serve.get_storage", return_value=fake_s3):
            with TestClient(app) as client:
                r = client.get(f"/api/v1/storage/file?token={token}")
        assert r.status_code == 409
