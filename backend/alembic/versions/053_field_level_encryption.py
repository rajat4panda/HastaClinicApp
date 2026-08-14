"""053 — Field-level encryption for medical PII (S2.5)

Revision ID: 053_field_level_encryption
Revises:     052_package_upsell_touches

What this migration does
------------------------
Re-encrypts the following columns in-place using Fernet at the app layer:

  customers.medical_history          (JSONB)
  customers.allergies                (JSONB)
  customers.address                  (Text)
  customers.emergency_contact_name   (String(200))
  customers.emergency_contact_phone  (String(15))

  patients.medical_history           (JSONB)
  patients.address                   (Text)
  patients.consent_signature_url     (Text)

Column TYPES do not change. Fernet output is URL-safe base64 ASCII;
PostgreSQL JSONB accepts that as a JSON scalar string. The application
layer uses EncryptedJSON / EncryptedString TypeDecorators which serialize
to and from the same JSONB-string-scalar / Text representation.

Idempotency
-----------
Each row is examined; if the current value already looks like a Fernet
token (starts with "gAAAAA"), the row is skipped. Re-running this
migration is safe.

Rollback strategy
-----------------
The downgrade decrypts everything back to plaintext. This is acceptable
during the migration window but is NOT a thing you'd want to do after
the system has accumulated months of encrypted writes. If you must
roll back later, restore from a backup taken before this migration.

Encryption-key requirement
--------------------------
ENCRYPTION_KEY_PRIMARY must be set in the environment before running
this migration. If unset, the migration will use an ephemeral key (with
a loud warning) and the result will be unreadable after the process
exits. We assert presence at the top of upgrade() to fail fast.
"""
from __future__ import annotations

import json
import logging
import os

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision = "053_field_level_encryption"
down_revision = "052_package_upsell_touches"
branch_labels = None
depends_on = None

logger = logging.getLogger("alembic.runtime.migration")


# ─── helpers ────────────────────────────────────────────────────────────────


def _require_key() -> None:
    if not os.environ.get("ENCRYPTION_KEY_PRIMARY", "").strip():
        raise RuntimeError(
            "ENCRYPTION_KEY_PRIMARY is not set. Generate one with:\n"
            '    python -c "from cryptography.fernet import Fernet; '
            'print(Fernet.generate_key().decode())"\n'
            "and export it before running this migration. Refusing to "
            "encrypt with an ephemeral key (data would be unrecoverable)."
        )


def _enc_str(plaintext) -> str | None:
    """Encrypt a plaintext value if not None and not already encrypted."""
    from app.core.encryption import encrypt_str, looks_encrypted

    if plaintext is None:
        return None
    if not isinstance(plaintext, str):
        plaintext = str(plaintext)
    if looks_encrypted(plaintext):
        return plaintext   # idempotent
    return encrypt_str(plaintext)


def _enc_json(value) -> str | None:
    """Encrypt a JSONB value (dict/list) — serialize to JSON then encrypt."""
    from app.core.encryption import encrypt_str, looks_encrypted

    if value is None:
        return None
    if isinstance(value, str) and looks_encrypted(value):
        return value       # idempotent
    serialized = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return encrypt_str(serialized)


def _dec_str(token) -> str | None:
    from app.core.encryption import decrypt_str, looks_encrypted

    if token is None or not isinstance(token, str) or not looks_encrypted(token):
        return token
    return decrypt_str(token)


def _dec_json(value):
    from app.core.encryption import decrypt_str, looks_encrypted

    if value is None:
        return None
    if isinstance(value, str) and looks_encrypted(value):
        return json.loads(decrypt_str(value))
    return value


# ─── upgrade ────────────────────────────────────────────────────────────────


CUSTOMERS_STR_COLUMNS = [
    ("address", "Text"),
    ("emergency_contact_name", "String"),
    ("emergency_contact_phone", "String"),
]

CUSTOMERS_JSON_COLUMNS = [
    "medical_history",
    "allergies",
]

PATIENTS_STR_COLUMNS = [
    ("address", "Text"),
    ("consent_signature_url", "Text"),
]

PATIENTS_JSON_COLUMNS = [
    "medical_history",
]


def upgrade() -> None:
    _require_key()
    conn = op.get_bind()

    # ── Widen string columns that will hold Fernet ciphertext ──────────────
    # Fernet tokens are ~120-180 chars for short plaintexts. The original
    # columns were sized for phone numbers (15) and names (200) and would
    # truncate on UPDATE. Widening to TEXT is a metadata-only change in
    # PostgreSQL — no table rewrite, fast even on large tables.
    logger.info("053: widening string columns that will hold ciphertext")
    op.execute("ALTER TABLE customers ALTER COLUMN emergency_contact_phone TYPE TEXT")
    op.execute("ALTER TABLE customers ALTER COLUMN emergency_contact_name  TYPE TEXT")
    # patients.address and patients.consent_signature_url are already TEXT.
    # customers.address is already TEXT.

    # Customers
    logger.info("053: encrypting customers.* PII columns")
    rows = conn.execute(sa.text("SELECT id, medical_history, allergies, address, "
                                "emergency_contact_name, emergency_contact_phone "
                                "FROM customers")).fetchall()
    for row in rows:
        cid = row[0]
        new_vals = {
            "medical_history":         _enc_json(row[1]),
            "allergies":               _enc_json(row[2]),
            "address":                 _enc_str(row[3]),
            "emergency_contact_name":  _enc_str(row[4]),
            "emergency_contact_phone": _enc_str(row[5]),
        }
        # JSONB columns must receive a JSON-encoded string scalar.
        conn.execute(
            sa.text("""
                UPDATE customers
                   SET medical_history         = CAST(:mh AS jsonb),
                       allergies               = CAST(:al AS jsonb),
                       address                 = :ad,
                       emergency_contact_name  = :en,
                       emergency_contact_phone = :ep
                 WHERE id = :id
            """),
            {
                "mh": json.dumps(new_vals["medical_history"]) if new_vals["medical_history"] else None,
                "al": json.dumps(new_vals["allergies"])       if new_vals["allergies"]       else None,
                "ad": new_vals["address"],
                "en": new_vals["emergency_contact_name"],
                "ep": new_vals["emergency_contact_phone"],
                "id": cid,
            },
        )
    logger.info("053: customers — %d rows encrypted", len(rows))

    # Patients
    logger.info("053: encrypting patients.* PII columns")
    rows = conn.execute(sa.text(
        "SELECT id, medical_history, address, consent_signature_url FROM patients"
    )).fetchall()
    for row in rows:
        pid = row[0]
        mh  = _enc_json(row[1])
        ad  = _enc_str(row[2])
        url = _enc_str(row[3])
        conn.execute(
            sa.text("""
                UPDATE patients
                   SET medical_history       = CAST(:mh AS jsonb),
                       address               = :ad,
                       consent_signature_url = :url
                 WHERE id = :id
            """),
            {
                "mh":  json.dumps(mh) if mh else None,
                "ad":  ad,
                "url": url,
                "id":  pid,
            },
        )
    logger.info("053: patients — %d rows encrypted", len(rows))


# ─── downgrade ──────────────────────────────────────────────────────────────


def downgrade() -> None:
    """
    Decrypt every column back to plaintext. Requires ENCRYPTION_KEY_PRIMARY
    (or a key in ENCRYPTION_KEYS_PREVIOUS) to be set or the migration will
    abort and leave data encrypted.
    """
    conn = op.get_bind()

    rows = conn.execute(sa.text(
        "SELECT id, medical_history, allergies, address, "
        "emergency_contact_name, emergency_contact_phone FROM customers"
    )).fetchall()
    for row in rows:
        conn.execute(
            sa.text("""
                UPDATE customers
                   SET medical_history         = CAST(:mh AS jsonb),
                       allergies               = CAST(:al AS jsonb),
                       address                 = :ad,
                       emergency_contact_name  = :en,
                       emergency_contact_phone = :ep
                 WHERE id = :id
            """),
            {
                "mh": json.dumps(_dec_json(row[1])) if row[1] is not None else None,
                "al": json.dumps(_dec_json(row[2])) if row[2] is not None else None,
                "ad": _dec_str(row[3]),
                "en": _dec_str(row[4]),
                "ep": _dec_str(row[5]),
                "id": row[0],
            },
        )

    rows = conn.execute(sa.text(
        "SELECT id, medical_history, address, consent_signature_url FROM patients"
    )).fetchall()
    for row in rows:
        conn.execute(
            sa.text("""
                UPDATE patients
                   SET medical_history       = CAST(:mh AS jsonb),
                       address               = :ad,
                       consent_signature_url = :url
                 WHERE id = :id
            """),
            {
                "mh":  json.dumps(_dec_json(row[1])) if row[1] is not None else None,
                "ad":  _dec_str(row[2]),
                "url": _dec_str(row[3]),
                "id":  row[0],
            },
        )

    # Restore original column types now that ciphertext is gone.
    op.execute("ALTER TABLE customers ALTER COLUMN emergency_contact_phone TYPE VARCHAR(15)")
    op.execute("ALTER TABLE customers ALTER COLUMN emergency_contact_name  TYPE VARCHAR(200)")
