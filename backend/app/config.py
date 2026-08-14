"""
HASTA — Application Configuration
Single source of truth for all settings, loaded from environment variables.
Mirrors Crest platform config.py pattern using pydantic-settings.
"""
from __future__ import annotations

from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ────────────────────────────────────────────────────────
    APP_NAME: str = "HASTA Aesthetic Clinic Platform"
    APP_VERSION: str = "1.0.0"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # ── Security ───────────────────────────────────────────────────────────
    SECRET_KEY: str = "CHANGE_ME_dev_secret_key_at_least_64_chars"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480    # 8 hours
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    # Stored as a plain string internally; pydantic-settings v2 cannot
    # JSON-decode comma-separated strings into List[str] automatically.
    # Use the `allowed_origins` property everywhere instead of this field.
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://localhost:5173"

    @property
    def allowed_origins(self) -> List[str]:
        """Parse comma-separated origins string into a list."""
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    # ── PostgreSQL ─────────────────────────────────────────────────────────
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "hasta"
    POSTGRES_USER: str = "hasta_user"
    POSTGRES_PASSWORD: str = "hasta_pass_dev"
    DATABASE_URL: str = "postgresql+asyncpg://hasta_user:hasta_pass_dev@localhost:5432/hasta"

    # ── Redis ──────────────────────────────────────────────────────────────
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: str = "redis_pass_dev"
    REDIS_URL: str = "redis://:redis_pass_dev@localhost:6379/0"

    # ── Celery ─────────────────────────────────────────────────────────────
    CELERY_BROKER_URL: str = "redis://:redis_pass_dev@localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://:redis_pass_dev@localhost:6379/2"
    CELERY_CONCURRENCY: int = 4

    # ── Rate Limiting ──────────────────────────────────────────────────────
    RATE_LIMIT_AUTH: str = "5/minute"
    RATE_LIMIT_API: str = "100/minute"

    # ── Seed ───────────────────────────────────────────────────────────────
    SUPER_ADMIN_EMAIL: str = "admin@hasta.in"
    SUPER_ADMIN_PASSWORD: str = "Admin@hasta123"

    # ── WhatsApp Business API ──────────────────────────────────────────────
    WABA_PHONE_ID: str = ""
    WABA_TOKEN: str = ""
    WABA_VERIFY_TOKEN: str = ""

    # ── Zoho Books ─────────────────────────────────────────────────────────
    ZOHO_CLIENT_ID: str = ""
    ZOHO_CLIENT_SECRET: str = ""
    ZOHO_REFRESH_TOKEN: str = ""
    ZOHO_ORG_ID: str = ""

    # ── Payment Gateway (Razorpay) ─────────────────────────────────────────
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
