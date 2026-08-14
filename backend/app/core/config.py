"""
Application settings — single source of truth for all modules.
Reads from environment variables / .env file.
"""
from functools import lru_cache

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Database ───────────────────────────────────────────────────────────────
    DATABASE_URL: str = "postgresql+asyncpg://hasta:hasta@db:5432/hasta"

    # ── App ────────────────────────────────────────────────────────────────────
    APP_NAME: str = "HASTA Aesthetic Clinic Platform"
    APP_VERSION: str = "1.0.0"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # ── Security (staff) ───────────────────────────────────────────────────────
    SECRET_KEY: str = "change-me-in-production-use-openssl-rand-hex-32"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480      # 8 hours
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # ── Security (customer — separate secret so tokens are never cross-valid) ──
    CUSTOMER_JWT_SECRET: str = "change-me-customer-secret-use-openssl-rand-hex-32"
    CUSTOMER_ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    CUSTOMER_REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # ── CORS ───────────────────────────────────────────────────────────────────
    # Stored internally as a comma-separated string (pydantic-settings v2 is
    # fussy about parsing list[str] from env vars — it tries JSON first, which
    # breaks on plain comma-separated values). Consumers should read
    # ``settings.cors_origins`` (the property below) to get the list form.
    #
    # Accepts either env var name: CORS_ORIGINS or ALLOWED_ORIGINS (the legacy
    # name already used in .env and .env.production.example).
    CORS_ORIGINS: str = Field(
        default="http://localhost:3000,http://localhost:5173",
        validation_alias=AliasChoices("CORS_ORIGINS", "ALLOWED_ORIGINS"),
    )

    @property
    def cors_origins(self) -> list[str]:
        """Return CORS_ORIGINS parsed into a list of trimmed strings."""
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    # ── Redis ──────────────────────────────────────────────────────────────────
    REDIS_URL: str = "redis://redis:6379/0"

    # ── Celery ─────────────────────────────────────────────────────────────────
    CELERY_BROKER_URL: str = "redis://redis:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://redis:6379/2"

    # ── Zoho Books ─────────────────────────────────────────────────────────────
    ZOHO_CLIENT_ID: str = ""
    ZOHO_CLIENT_SECRET: str = ""
    ZOHO_REFRESH_TOKEN: str = ""
    ZOHO_ORGANIZATION_ID: str = ""
    # Used to verify HMAC signatures on inbound Zoho webhooks (2-way sync).
    # Configured per-tenant in Zoho Books → Settings → Webhooks. Empty
    # default makes the verifier reject all webhooks until set.
    ZOHO_WEBHOOK_SECRET: str = ""

    # ── WhatsApp Business API ──────────────────────────────────────────────────
    WABA_TOKEN: str = ""
    WABA_PHONE_NUMBER_ID: str = ""
    # S29 — inbound webhook. VERIFY_TOKEN is the arbitrary string you enter in
    # Meta → App → WhatsApp → Configuration → Webhook ("Verify token"); Meta
    # echoes it back on the GET handshake. APP_SECRET is App → Settings →
    # Basic → "App secret"; we verify the X-Hub-Signature-256 HMAC on every
    # inbound POST. Leave APP_SECRET empty in dev to accept unsigned webhooks
    # (a warning is logged); set it in production so forged POSTs can't inject
    # fake leads. Previously these lived only in the barely-used app/config.py,
    # so the existing GET handshake silently compared against "" — fixed here.
    WABA_VERIFY_TOKEN: str = ""
    WABA_APP_SECRET: str = ""

    # ── Callback requests (P2-08) ─────────────────────────────────────────────
    # WhatsApp number that receives new callback-request notifications.
    # Set to the front desk's WhatsApp number in E.164 format, e.g. +919876543210.
    # Leave empty to disable WhatsApp notifications (requests still stored in DB).
    CALLBACK_NOTIFY_PHONE: str = ""

    # ── Razorpay (P2-01) ───────────────────────────────────────────────────────
    # KEY_ID and KEY_SECRET are issued in Razorpay Dashboard → Settings → API Keys
    # WEBHOOK_SECRET is issued when you register a webhook endpoint; it is
    # distinct from the API key pair and only used to verify inbound webhook
    # signatures. Leave empty in development when no webhook endpoint is
    # registered — the webhook endpoint will reject requests with 400 until
    # the secret is provided, which is the correct fail-safe behavior.
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""

    # ── EMI / Razorpay Affordability (S8 + S9) ─────────────────────────────
    # EMI_PROVIDER_MODE: FIXTURE / SANDBOX / LIVE / DISABLED
    # Read via os.getenv inside emi_affordability._resolve_mode() too — these
    # entries here are for Pydantic validation + admin /emi/health visibility.
    EMI_ENABLED: bool = True
    EMI_PROVIDER_MODE: str = "FIXTURE"

    # ── Slot-lock TTLs (P2-04) ────────────────────────────────────────────────
    # Redis TTL (seconds) for the provisional hold placed on a calendar slot
    # when a customer begins booking. Two windows are needed because the
    # deposit flow requires the customer to complete a Razorpay checkout
    # before the lock may be released:
    #
    #   SLOT_LOCK_TTL_SECONDS         — no-deposit bookings (default 5 min).
    #   DEPOSIT_SLOT_LOCK_TTL_SECONDS — deposit-required services; the
    #       customer needs time to complete Razorpay Checkout and for the
    #       webhook roundtrip to promote the appointment (default 15 min).
    #
    # Values are in seconds. If you lower DEPOSIT_SLOT_LOCK_TTL_SECONDS below
    # ~600 customers on slow networks will start seeing lock-expired errors
    # mid-checkout. Raising it above ~1800 means an abandoned checkout
    # holds a popular slot unavailable for too long.
    SLOT_LOCK_TTL_SECONDS: int = 300
    DEPOSIT_SLOT_LOCK_TTL_SECONDS: int = 900

    # ── Twilio (Step 12) ───────────────────────────────────────────────────────
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_FROM_NUMBER: str = ""

    # ── SendGrid (Step 12) ────────────────────────────────────────────────────
    SENDGRID_API_KEY: str = ""
    SENDGRID_FROM_EMAIL: str = ""

    # ── Rate Limiting (P1-04) ─────────────────────────────────────────────────
    RATE_LIMIT_AUTH: str = "5/minute"
    RATE_LIMIT_API: str = "100/minute"
    RATE_LIMIT_REFRESH: str = "20/minute"

    # ── Storage backend (P3-02) ───────────────────────────────────────────────
    # "local" = shared uploads volume (current behaviour, default)
    # "s3"    = S3-compatible object store (AWS, MinIO, DO Spaces, Wasabi)
    # Switching between them is a deploy-time config change; no code changes.
    STORAGE_BACKEND: str = "local"

    # TTL for signed/presigned read URLs (seconds). Applies to the S3 backend;
    # on the local backend it's advisory and enforced by the serving route.
    STORAGE_SIGNED_URL_TTL_SECONDS: int = 300

    # S3-specific. Only consulted when STORAGE_BACKEND=s3.
    # S3_ENDPOINT_URL is optional — leave empty for AWS, set for MinIO etc.
    # S3_ACCESS_KEY_ID / S3_SECRET_ACCESS_KEY are optional — leave empty to
    # use IAM role / instance profile credentials (recommended on AWS).
    S3_BUCKET:            str = ""
    S3_REGION:            str = "ap-south-1"   # Mumbai — India workload default
    S3_KEY_PREFIX:        str = "hasta/"
    S3_ACCESS_KEY_ID:     str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_ENDPOINT_URL:      str = ""

    # ── Environment helpers (ported from legacy app/config.py during P1-09) ──
    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"

    # ═══════════════════════════════════════════════════════════════════════
    #  S34 — production fail-fast guard
    # ═══════════════════════════════════════════════════════════════════════
    #  Every setting below has a working default so `docker compose up` works
    #  out of the box in development. That convenience becomes a liability the
    #  moment APP_ENV=production: a missing .env entry silently yields a
    #  known-value signing key, an ephemeral PII key, or an open CORS policy,
    #  and NOTHING in the boot sequence complains.
    #
    #  This validator turns each of those from a silent misconfiguration into
    #  a refusal to start. Failing at boot is recoverable in a deploy window;
    #  discovering it in production is not.
    # ═══════════════════════════════════════════════════════════════════════
    @model_validator(mode="after")
    def _enforce_production_safety(self):
        if self.APP_ENV != "production":
            return self

        import os

        problems: list[str] = []

        # ── Signing keys ───────────────────────────────────────────────────
        # A known SECRET_KEY means anyone can mint a valid staff JWT.
        if "change-me" in self.SECRET_KEY or len(self.SECRET_KEY) < 32:
            problems.append(
                "SECRET_KEY is the shipped default or too short. "
                "Generate one: openssl rand -hex 32"
            )
        if "change-me" in self.CUSTOMER_JWT_SECRET or len(self.CUSTOMER_JWT_SECRET) < 32:
            problems.append(
                "CUSTOMER_JWT_SECRET is the shipped default or too short. "
                "Generate one: openssl rand -hex 32"
            )
        if self.SECRET_KEY == self.CUSTOMER_JWT_SECRET:
            problems.append(
                "SECRET_KEY and CUSTOMER_JWT_SECRET are identical — a customer "
                "token would validate against staff endpoints. Use two values."
            )

        # ── PII encryption ─────────────────────────────────────────────────
        # Without this, app/core/encryption.py generates an EPHEMERAL key per
        # process: the API and the Celery worker cannot read each other's
        # ciphertext, and a restart makes existing PII permanently unreadable.
        if not os.environ.get("ENCRYPTION_KEY_PRIMARY", "").strip():
            problems.append(
                "ENCRYPTION_KEY_PRIMARY is not set. Field-level PII encryption "
                "would fall back to a per-process ephemeral key, making data "
                "unreadable across processes and after restart. "
                "Generate one: python -c "
                "\"from cryptography.fernet import Fernet; "
                "print(Fernet.generate_key().decode())\""
            )

        # ── Debug surface ──────────────────────────────────────────────────
        # DEBUG also exposes /api/docs, /api/redoc and the OpenAPI schema.
        if self.DEBUG:
            problems.append(
                "DEBUG is true in production — this exposes /api/docs, "
                "/api/redoc and /api/openapi.json publicly."
            )

        # ── CORS ───────────────────────────────────────────────────────────
        # allow_credentials=True with a wildcard origin is an account-takeover
        # primitive, and an empty list silently blocks the real frontend.
        origins = self.cors_origins   # parsed list, not the raw string
        if not origins:
            problems.append("CORS_ORIGINS is empty — the frontend cannot call the API.")
        if any(o.strip() == "*" for o in origins):
            problems.append(
                "CORS_ORIGINS contains '*' while allow_credentials=True. "
                "Any site could make authenticated requests. List real origins."
            )
        for o in origins:
            if o.strip().startswith("http://") and "localhost" not in o and "127.0.0.1" not in o:
                problems.append(f"CORS origin '{o}' is plaintext http:// in production.")

        # ── Database ───────────────────────────────────────────────────────
        if "hasta:hasta@" in self.DATABASE_URL:
            problems.append("DATABASE_URL still uses the default hasta:hasta credentials.")

        if problems:
            raise ValueError(
                "\n\nRefusing to start: APP_ENV=production with unsafe configuration.\n"
                + "\n".join(f"  [{i}] {p}" for i, p in enumerate(problems, 1))
                + "\n\nFix these in .env, or set APP_ENV=development for local work.\n"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings: Settings = get_settings()
