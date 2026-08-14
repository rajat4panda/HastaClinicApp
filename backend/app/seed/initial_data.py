"""
HASTA — Database Seed Script
Inserts the initial SUPER_ADMIN user and a sample branch.

Usage:
    docker compose exec backend python -m app.seed.initial_data
    # or during development:
    python -m app.seed.initial_data
"""
from __future__ import annotations

import asyncio
import logging
from datetime import time

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

logger = logging.getLogger(__name__)

# ── Seed constants — change passwords in production! ─────────────────────────
SEED_BRANCH = {
    "code": "HQ01",
    "name": "HASTA HQ - Pune",
    "city": "Pune",
    "state": "Maharashtra",
    "pincode": "411001",
    "phone": "+91 20 1234 5678",
    "email": "hq@hasta.in",
    "gstin": "27AABCH1234A1Z5",
    "working_hours_start": time(9, 0),
    "working_hours_end": time(20, 0),
    "slot_duration_minutes": 30,
}

SEED_SUPER_ADMIN = {
    "full_name": "HASTA Super Admin",
    "email": "admin@hasta.in",
    # bcrypt hash of "Admin@hasta123" — regenerate in production
    "password_hash": "$2b$12$placeholderHashChangeBeforeFirstRunXXXXXXXXXXXXXXXXXXX",
    "role": "SUPER_ADMIN",
    "branch_id": None,
}


async def run_seed(database_url: str) -> None:
    engine = create_async_engine(database_url, echo=False)
    async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with async_session() as session:
        # ── Insert branch ────────────────────────────────────────────────────
        result = await session.execute(text("SELECT id FROM branches WHERE code = :code"), {"code": SEED_BRANCH["code"]})
        existing_branch = result.scalar_one_or_none()

        if existing_branch is None:
            await session.execute(
                text(
                    """
                    INSERT INTO branches
                        (code, name, city, state, pincode, phone, email, gstin,
                         working_hours_start, working_hours_end, slot_duration_minutes)
                    VALUES
                        (:code, :name, :city, :state, :pincode, :phone, :email, :gstin,
                         :working_hours_start, :working_hours_end, :slot_duration_minutes)
                    """
                ),
                SEED_BRANCH,
            )
            await session.commit()
            logger.info("✅ Seed branch created: %s", SEED_BRANCH["code"])
        else:
            logger.info("⏭  Branch already exists, skipping.")

        # ── Insert super admin ───────────────────────────────────────────────
        result = await session.execute(
            text("SELECT id FROM users WHERE email = :email"), {"email": SEED_SUPER_ADMIN["email"]}
        )
        existing_user = result.scalar_one_or_none()

        if existing_user is None:
            await session.execute(
                text(
                    """
                    INSERT INTO users (full_name, email, password_hash, role, branch_id)
                    VALUES (:full_name, :email, :password_hash, :role, :branch_id)
                    """
                ),
                SEED_SUPER_ADMIN,
            )
            await session.commit()
            logger.info("✅ Seed super-admin created: %s", SEED_SUPER_ADMIN["email"])
        else:
            logger.info("⏭  Super admin already exists, skipping.")

    await engine.dispose()
    logger.info("🌱 Seed complete.")


if __name__ == "__main__":
    import os

    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
    db_url = os.getenv("DATABASE_URL", "postgresql+asyncpg://hasta:hasta@localhost:5432/hasta_db")
    asyncio.run(run_seed(db_url))
