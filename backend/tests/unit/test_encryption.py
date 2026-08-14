"""Unit tests for app.core.encryption and app.db.types — S2.5."""
from __future__ import annotations

import importlib
import json
import os

import pytest
from cryptography.fernet import Fernet


@pytest.fixture
def fresh_keys(monkeypatch):
    """
    Generate a primary key and (optionally) a previous key, set them in the
    environment, and reload the encryption module so its lru_cache picks
    them up.
    """
    primary = Fernet.generate_key().decode()
    previous = Fernet.generate_key().decode()

    def _setup(with_previous: bool = False) -> tuple[str, str | None]:
        monkeypatch.setenv("ENCRYPTION_KEY_PRIMARY", primary)
        if with_previous:
            monkeypatch.setenv("ENCRYPTION_KEYS_PREVIOUS", json.dumps([previous]))
        else:
            monkeypatch.delenv("ENCRYPTION_KEYS_PREVIOUS", raising=False)

        # Reset the lru_cache on get_fernet so the new env vars take effect.
        from app.core import encryption
        encryption.get_fernet.cache_clear()
        return primary, previous if with_previous else None

    return _setup


# ─── Roundtrip ─────────────────────────────────────────────────────────────


def test_encrypt_decrypt_string_roundtrip(fresh_keys):
    fresh_keys()
    from app.core.encryption import decrypt_str, encrypt_str

    plaintext = "patient has penicillin allergy"
    ct = encrypt_str(plaintext)
    assert ct != plaintext
    assert ct.startswith("gAAAAA"), "Fernet token should start with the v1 prefix"
    assert decrypt_str(ct) == plaintext


def test_unicode_roundtrip(fresh_keys):
    fresh_keys()
    from app.core.encryption import decrypt_str, encrypt_str

    plaintext = "रोगी का नाम — Patient नाम with हिन्दी"
    assert decrypt_str(encrypt_str(plaintext)) == plaintext


def test_long_value_roundtrip(fresh_keys):
    fresh_keys()
    from app.core.encryption import decrypt_str, encrypt_str

    big = "x" * 50_000
    assert decrypt_str(encrypt_str(big)) == big


# ─── Tamper detection ──────────────────────────────────────────────────────


def test_tampered_ciphertext_raises(fresh_keys):
    fresh_keys()
    from app.core.encryption import EncryptionError, decrypt_str, encrypt_str

    ct = encrypt_str("safe value")
    tampered = ct[:-4] + "AAAA"
    with pytest.raises(EncryptionError):
        decrypt_str(tampered)


def test_garbage_token_raises(fresh_keys):
    fresh_keys()
    from app.core.encryption import EncryptionError, decrypt_str

    with pytest.raises(EncryptionError):
        decrypt_str("not-a-real-token")


def test_decryption_error_does_not_leak_token(fresh_keys):
    fresh_keys()
    from app.core.encryption import EncryptionError, decrypt_str

    secret_token = "gAAAAA_fake_token_should_not_be_in_error_message_xyz123"
    try:
        decrypt_str(secret_token)
    except EncryptionError as exc:
        assert secret_token not in str(exc), (
            "Exception messages must not include the ciphertext — "
            "they can land in logs."
        )


# ─── Key rotation ──────────────────────────────────────────────────────────


def test_rotation_old_ciphertext_still_decrypts(monkeypatch):
    """
    Encrypt with key A, then rotate so A becomes previous and B is primary.
    The old ciphertext must still decrypt.
    """
    key_a = Fernet.generate_key().decode()
    key_b = Fernet.generate_key().decode()

    # Phase 1: encrypt with A
    monkeypatch.setenv("ENCRYPTION_KEY_PRIMARY", key_a)
    monkeypatch.delenv("ENCRYPTION_KEYS_PREVIOUS", raising=False)
    from app.core import encryption
    encryption.get_fernet.cache_clear()
    ct = encryption.encrypt_str("rotated value")

    # Phase 2: B is now primary, A is previous
    monkeypatch.setenv("ENCRYPTION_KEY_PRIMARY", key_b)
    monkeypatch.setenv("ENCRYPTION_KEYS_PREVIOUS", json.dumps([key_a]))
    encryption.get_fernet.cache_clear()

    # Old ciphertext still decrypts
    assert encryption.decrypt_str(ct) == "rotated value"

    # And new ciphertext is being made with B (we don't have a way to assert
    # the specific key, but we can encrypt + decrypt to confirm).
    new_ct = encryption.encrypt_str("new value")
    assert new_ct != ct
    assert encryption.decrypt_str(new_ct) == "new value"


def test_rotation_drops_old_key_breaks_old_ciphertext(monkeypatch):
    """If the old key is removed from PREVIOUS, old ciphertexts can no longer
    be decrypted. This is the desired property after the migration job has
    re-encrypted everything."""
    key_a = Fernet.generate_key().decode()
    key_b = Fernet.generate_key().decode()

    monkeypatch.setenv("ENCRYPTION_KEY_PRIMARY", key_a)
    from app.core import encryption
    encryption.get_fernet.cache_clear()
    ct = encryption.encrypt_str("will be unreadable")

    # B is now primary, A is dropped entirely.
    monkeypatch.setenv("ENCRYPTION_KEY_PRIMARY", key_b)
    monkeypatch.delenv("ENCRYPTION_KEYS_PREVIOUS", raising=False)
    encryption.get_fernet.cache_clear()

    with pytest.raises(encryption.EncryptionError):
        encryption.decrypt_str(ct)


# ─── looks_encrypted heuristic ─────────────────────────────────────────────


def test_looks_encrypted_true_for_fernet_tokens(fresh_keys):
    fresh_keys()
    from app.core.encryption import encrypt_str, looks_encrypted

    assert looks_encrypted(encrypt_str("x"))
    assert looks_encrypted("gAAAAAanything")


@pytest.mark.parametrize("value", [
    "plain text",
    "{\"allergies\": []}",
    "",
    "gAAA",       # too short to be a real token, but also not detected
    None,
    42,
    {"x": 1},
])
def test_looks_encrypted_false_for_other_inputs(fresh_keys, value):
    fresh_keys()
    from app.core.encryption import looks_encrypted

    assert looks_encrypted(value) is False


# ─── SQLAlchemy custom types: bind/result transformations ──────────────────


def test_encrypted_string_typedecorator(fresh_keys):
    fresh_keys()
    from app.db.types import EncryptedString

    t = EncryptedString()

    # bind: plaintext → ciphertext
    bound = t.process_bind_param("home address: 12 Main St", None)
    assert bound.startswith("gAAAAA")

    # result: ciphertext → plaintext
    assert t.process_result_value(bound, None) == "home address: 12 Main St"

    # result on plaintext (pre-migration): returned as-is
    assert t.process_result_value("not yet encrypted", None) == "not yet encrypted"

    # None roundtrips
    assert t.process_bind_param(None, None) is None
    assert t.process_result_value(None, None) is None


def test_encrypted_json_typedecorator(fresh_keys):
    fresh_keys()
    from app.db.types import EncryptedJSON

    t = EncryptedJSON()
    payload = {
        "allergies": ["penicillin", "latex"],
        "conditions": ["hypertension"],
        "notes": "review at next visit",
    }

    # bind: dict → encrypted string scalar
    bound = t.process_bind_param(payload, None)
    assert isinstance(bound, str)
    assert bound.startswith("gAAAAA")

    # result: encrypted string scalar → dict
    assert t.process_result_value(bound, None) == payload

    # result on plaintext dict (pre-migration JSONB column): unchanged
    assert t.process_result_value(payload, None) == payload

    # result on plaintext JSON string scalar (edge case)
    raw_json = '{"allergies": []}'
    out = t.process_result_value(raw_json, None)
    assert out == {"allergies": []}


def test_encrypted_json_handles_non_serializable_defensively(fresh_keys):
    """
    The current EncryptedJSON falls back to ``json.dumps(..., default=str)``
    rather than raising on non-serializable values. This is deliberate:
    write paths should never crash mid-transaction because of an object
    SQLAlchemy didn't quite know how to serialize. Test pins the
    defensive behavior so future tightening is an explicit choice, not
    an accident.
    """
    fresh_keys()
    from app.db.types import EncryptedJSON

    t = EncryptedJSON()
    class WeirdObj:
        def __repr__(self): return "<weird>"

    # Should NOT raise; should produce ciphertext bytes/string.
    result = t.process_bind_param({"x": WeirdObj()}, None)
    assert result is not None
    assert len(result) > 0
