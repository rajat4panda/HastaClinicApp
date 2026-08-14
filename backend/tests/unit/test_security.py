"""Unit tests for core security primitives — P1-10 rewrite."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from jose import JWTError

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    token_fingerprint,
    verify_password,
)


class TestPasswordHashing:
    def test_hash_and_verify_roundtrip(self):
        plain = "CorrectPass@1"
        hashed = hash_password(plain)
        assert hashed != plain
        assert verify_password(plain, hashed)

    def test_wrong_password_fails_verify(self):
        hashed = hash_password("CorrectPass@1")
        assert not verify_password("WrongPass@1", hashed)

    def test_hash_is_bcrypt_and_varies(self):
        h1 = hash_password("samepass")
        h2 = hash_password("samepass")
        assert h1 != h2
        assert h1.startswith("$2")
        assert h2.startswith("$2")

    def test_verify_on_garbage_hash_returns_false_not_raises(self):
        assert verify_password("anything", "not-a-real-bcrypt-hash") is False


class TestJWT:
    def test_access_token_carries_claims(self):
        token = create_access_token("user-123", "DOCTOR", "branch-456")
        payload = decode_token(token)
        assert payload["sub"] == "user-123"
        assert payload["role"] == "DOCTOR"
        assert payload["branch_id"] == "branch-456"
        assert payload["type"] == "access"

    def test_access_token_branch_id_may_be_none(self):
        token = create_access_token("user-123", "SUPER_ADMIN", None)
        payload = decode_token(token)
        assert payload["branch_id"] is None

    def test_refresh_token_marked_as_refresh_type(self):
        token = create_refresh_token("user-123")
        payload = decode_token(token)
        assert payload["type"] == "refresh"
        assert payload["sub"] == "user-123"
        assert "role" not in payload
        assert "branch_id" not in payload

    def test_garbage_token_raises_jwterror(self):
        with pytest.raises(JWTError):
            decode_token("this.is.not.a.jwt")

    def test_token_has_iat_and_exp_claims(self):
        token = create_access_token("u", "FRONT_DESK", None)
        payload = decode_token(token)
        assert "iat" in payload
        assert "exp" in payload
        assert payload["exp"] > datetime.now(timezone.utc).timestamp()


class TestTokenFingerprint:
    def test_same_token_yields_same_fingerprint(self):
        token = create_refresh_token("user-123")
        assert token_fingerprint(token) == token_fingerprint(token)

    def test_fingerprint_is_64_char_hex_sha256(self):
        fp = token_fingerprint("anything")
        assert len(fp) == 64
        int(fp, 16)

    def test_different_tokens_yield_different_fingerprints(self):
        fp_a = token_fingerprint("token-a-xxxxxxxxxxxxxxxxxxxxxxxxx")
        fp_b = token_fingerprint("token-b-xxxxxxxxxxxxxxxxxxxxxxxxx")
        assert fp_a != fp_b
