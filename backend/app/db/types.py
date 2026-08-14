"""
HASTA — SQLAlchemy custom types for field-level encryption (S2.5).

These types let model definitions stay declarative — a column declared as
``EncryptedJSON`` looks and feels like a JSONB column from Python, but every
write encrypts and every read decrypts.

Behavior during the migration window
-----------------------------------
The columns flagged for encryption already contain plaintext from production
use. The migration 053_field_level_encryption.py walks the table and
re-encrypts each row, but a few practical realities are handled here:

1. If a row arrives at the ORM with plaintext (because the migration
   hasn't completed for that row, or a backup was restored over the
   encrypted data), we surface it as-is rather than crashing.
2. ``looks_encrypted`` is the only signal we use to distinguish. False
   positives would require the plaintext to start with "gAAAAA" which is
   vanishingly unlikely for medical text or JSON.

Why JSONB stays JSONB
--------------------
Fernet tokens are URL-safe base64 ASCII. PostgreSQL JSONB will happily store
that as a JSON scalar string (``"gAAAAA..."``). Keeping the column type as
JSONB rather than altering to TEXT means:

- No table rewrites (ALTER TYPE on JSONB → TEXT is a heavy operation)
- Indices and constraints survive
- Migrations are pure UPDATE statements

The cost is that JSON path queries (``WHERE col->'allergies' ?| ...``) no
longer work against encrypted columns. We do not query into these fields
anywhere in the codebase — confirmed by grep before encrypting them.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import Text, TypeDecorator
from sqlalchemy.dialects.postgresql import JSONB

from app.core.encryption import decrypt_str, encrypt_str, looks_encrypted


class EncryptedString(TypeDecorator):
    """A Text column whose Python value is plaintext and storage is ciphertext."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:  # noqa: ARG002
        if value is None:
            return None
        if not isinstance(value, str):
            raise TypeError(f"EncryptedString expects str, got {type(value).__name__}")
        return encrypt_str(value)

    def process_result_value(self, value: Any, dialect: Any) -> str | None:  # noqa: ARG002
        if value is None:
            return None
        if not isinstance(value, str):
            # Defensive: a raw bytes value from some odd driver path.
            value = str(value)
        if not looks_encrypted(value):
            # Plaintext lingering from the pre-migration era. Surface as-is
            # rather than crash; the migration job will clean it up.
            return value
        return decrypt_str(value)


class EncryptedJSON(TypeDecorator):
    """
    A JSONB column whose Python value is dict/list/etc and storage is
    a Fernet token of the JSON-serialized form.

    Important: the Postgres column stays JSONB. Reads come back as a JSON
    string scalar; writes serialize Python → JSON → encrypt → store as JSON
    string scalar.
    """

    impl = JSONB
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:  # noqa: ARG002
        if value is None:
            return None
        # NOTE: We must serialize *before* encrypting so the ciphertext is over
        # canonical JSON bytes. Using sort_keys + default separators keeps the
        # output stable across Python versions, which simplifies debugging if
        # you ever need to compare ciphertexts.
        try:
            plaintext = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
        except (TypeError, ValueError) as exc:
            raise TypeError(f"EncryptedJSON value not JSON-serializable: {exc}") from exc
        return encrypt_str(plaintext)

    def process_result_value(self, value: Any, dialect: Any) -> Any:  # noqa: ARG002
        if value is None:
            return None

        # JSONB driver returns dict/list directly when the stored value is
        # a JSON object/array. That happens for legacy unencrypted rows where
        # the value was a real JSON structure (e.g. {"allergies": [...]}).
        if isinstance(value, (dict, list)):
            return value

        # Encrypted path: stored as JSON string scalar, driver returns str.
        if isinstance(value, str):
            if not looks_encrypted(value):
                # Plaintext JSON string scalar — unusual but possible.
                try:
                    return json.loads(value)
                except json.JSONDecodeError:
                    return value
            plaintext = decrypt_str(value)
            return json.loads(plaintext)

        # Anything else: hand back unchanged.
        return value
