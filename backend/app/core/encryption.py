"""
HASTA — Field-level encryption wrapper (S2.5).

Why this exists
---------------
Pen-test class of finding: medical_history, emergency_contact, address, and
consent_signature_url stored as plaintext in PostgreSQL. A DB-dump leak or
a misconfigured backup volume becomes a clinical-record breach.

App-layer Fernet encryption is the cheapest mitigation that fits the existing
deployment: no external KMS dependency, no Postgres pgcrypto operator
juggling, and rotation is supported via MultiFernet.

Configuration
-------------
Two settings drive the key material:

    ENCRYPTION_KEY_PRIMARY   — single Fernet key used for ENCRYPT operations.
                               Generate with:
                                   python -c "from cryptography.fernet \\
                                              import Fernet; \\
                                              print(Fernet.generate_key().decode())"

    ENCRYPTION_KEYS_PREVIOUS — JSON array of prior Fernet keys (decrypt-only).
                               During rotation, leave the old key here for the
                               period in which old rows still exist with that
                               key. A migration job re-encrypts and then this
                               list can be trimmed.

Both must be set in production. In development, if neither is set, the module
generates a fresh ephemeral key so the app boots — emitting a loud warning so
no one accidentally relies on it for real data.

What this is NOT
----------------
- Not a substitute for column-level encryption when you also need encrypted
  query/index. Phone and email stay plaintext because we look up by them.
- Not for at-rest disk encryption (that is a separate, infrastructural
  control — TDE, encrypted EBS, etc).
- Not a KMS — keys live in the secrets manager (Doppler / AWS Secrets
  Manager) and are read into settings at boot. Rotation requires a redeploy.
"""
from __future__ import annotations

import json
import logging
import os
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

logger = logging.getLogger(__name__)


# ─── Public API ─────────────────────────────────────────────────────────────


class EncryptionError(Exception):
    """Raised when encrypt/decrypt cannot complete. Never leaks key material."""


@lru_cache(maxsize=1)
def get_fernet() -> MultiFernet:
    """
    Return a process-singleton MultiFernet built from settings.

    Boot order
    ----------
    The first key in the list is used for encryption. All keys (current +
    previous) are tried in order for decryption. This is the standard
    cryptography library rotation pattern.
    """
    primary = os.environ.get("ENCRYPTION_KEY_PRIMARY", "").strip()
    previous_json = os.environ.get("ENCRYPTION_KEYS_PREVIOUS", "[]").strip()

    keys: list[bytes] = []

    if primary:
        keys.append(primary.encode())
    else:
        # S34: a warning was not enough. An ephemeral key is generated PER
        # PROCESS, so the API and the Celery worker end up unable to read each
        # other's ciphertext, and every restart orphans the PII written before
        # it — silently, with a successful boot and a green healthcheck.
        #
        # In production this is now a hard refusal to start. The comment below
        # the old warning said "do not let prod boot here unnoticed"; nothing
        # actually enforced it.
        if os.environ.get("APP_ENV", "development").strip().lower() == "production":
            raise EncryptionError(
                "ENCRYPTION_KEY_PRIMARY is not set and APP_ENV=production. "
                "Refusing to start with an ephemeral encryption key: PII "
                "written now would be unreadable by other processes and "
                "permanently lost on restart. Generate a key with: "
                "python -c \"from cryptography.fernet import Fernet; "
                "print(Fernet.generate_key().decode())\""
            )
        ephemeral = Fernet.generate_key()
        logger.warning(
            "ENCRYPTION_KEY_PRIMARY not set; using ephemeral key. "
            "Restart will lose data encrypted in this process. "
            "DO NOT USE IN PRODUCTION."
        )
        keys.append(ephemeral)

    if previous_json:
        try:
            for k in json.loads(previous_json):
                keys.append(k.encode())
        except (json.JSONDecodeError, AttributeError) as exc:
            raise EncryptionError(
                "ENCRYPTION_KEYS_PREVIOUS must be a JSON array of strings"
            ) from exc

    fernets = [Fernet(k) for k in keys]
    return MultiFernet(fernets)


def encrypt_str(plaintext: str) -> str:
    """Encrypt a unicode string. Returns the Fernet token as a unicode string."""
    if not isinstance(plaintext, str):
        raise EncryptionError(f"encrypt_str expects str, got {type(plaintext).__name__}")
    return get_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_str(token: str) -> str:
    """
    Decrypt a Fernet token. Raises EncryptionError on tampering / bad key.

    The caller is responsible for handling the case where stored data may
    still be plaintext during a migration window (see `looks_encrypted`).
    """
    if not isinstance(token, str):
        raise EncryptionError(f"decrypt_str expects str, got {type(token).__name__}")
    try:
        return get_fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        # Do NOT include the token in the exception — it is sensitive ciphertext.
        raise EncryptionError("decryption failed (invalid token or wrong key)") from exc


# Fernet tokens always start with "gAAAAA" because v1 byte (0x80) + 8-byte
# timestamp gets URL-safe-base64-encoded to that prefix. This is a stable
# enough heuristic to detect "is this row already encrypted" during the
# migration window. NOT a security check — only a transition aid.
_FERNET_PREFIX = "gAAAAA"


def looks_encrypted(value: str | None) -> bool:
    """Return True if value appears to be a Fernet token."""
    return isinstance(value, str) and value.startswith(_FERNET_PREFIX)
