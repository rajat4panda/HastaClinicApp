"""Patient repository — branch-scoped CRUD + HAC code generation + search."""
from __future__ import annotations

import math
from uuid import UUID

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.patient import Patient
from app.db.repositories.base import BaseRepository


class PatientRepository(BaseRepository[Patient]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(Patient, session)

    # ── HAC code generation ────────────────────────────────────────────────────

    async def generate_hac_code(self, branch_code: str) -> str:
        """
        HAC-<BRANCHCODE>-<YEAR>-<6-digit-seq>
        e.g. HAC-MAIN01-2024-000042
        Sequence is per-branch per-year, derived from COUNT.
        """
        from datetime import datetime, timezone
        year = datetime.now(timezone.utc).year
        prefix = f"HAC-{branch_code.upper()}-{year}-"

        result = await self.session.execute(
            select(func.count()).select_from(Patient).where(
                Patient.hac_code.like(f"{prefix}%")
            )
        )
        count = result.scalar_one() or 0
        seq = str(count + 1).zfill(6)
        return f"{prefix}{seq}"

    # ── Lookups ────────────────────────────────────────────────────────────────

    async def get_by_hac_code(self, hac_code: str) -> Patient | None:
        result = await self.session.execute(
            select(Patient).where(Patient.hac_code == hac_code.upper())
        )
        return result.scalar_one_or_none()

    async def get_by_phone(self, phone: str, branch_id: UUID) -> Patient | None:
        result = await self.session.execute(
            select(Patient).where(
                Patient.phone == phone,
                Patient.branch_id == branch_id,
            )
        )
        return result.scalar_one_or_none()

    async def phone_exists(self, phone: str, branch_id: UUID, exclude_id: UUID | None = None) -> bool:
        stmt = select(func.count()).select_from(Patient).where(
            Patient.phone == phone,
            Patient.branch_id == branch_id,
        )
        if exclude_id:
            stmt = stmt.where(Patient.id != exclude_id)
        result = await self.session.execute(stmt)
        return (result.scalar_one() or 0) > 0

    # ── Search ─────────────────────────────────────────────────────────────────

    async def search(
        self,
        branch_id: UUID,
        query: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[Patient], int]:
        """
        Full-text search on name + phone.
        Falls back to ILIKE when query is short (< 3 chars).
        """
        base = select(Patient).where(Patient.branch_id == branch_id)

        if query and query.strip():
            q = query.strip()
            if len(q) >= 3:
                # Full-text search via GIN index
                base = base.where(
                    text(
                        "to_tsvector('english', coalesce(first_name,'') || ' ' || coalesce(last_name,'') || ' ' || coalesce(phone,'')) "
                        "@@ plainto_tsquery('english', :q)"
                    ).bindparams(q=q)
                )
            else:
                # Short query — use ILIKE on phone prefix
                base = base.where(
                    or_(
                        Patient.phone.ilike(f"{q}%"),
                        Patient.hac_code.ilike(f"%{q}%"),
                    )
                )

        count_stmt = select(func.count()).select_from(base.subquery())
        total_result = await self.session.execute(count_stmt)
        total = total_result.scalar_one() or 0

        stmt = (
            base.order_by(Patient.created_at.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
        result = await self.session.execute(stmt)
        patients = list(result.scalars().all())

        return patients, total

    # ── List all (no search) ───────────────────────────────────────────────────

    async def list_paginated(
        self, branch_id: UUID, page: int = 1, size: int = 20
    ) -> tuple[list[Patient], int]:
        total = await self.count_by_branch(branch_id)
        patients = await self.list_by_branch(
            branch_id,
            offset=(page - 1) * size,
            limit=size,
            order_by=Patient.created_at.desc(),
        )
        return list(patients), total
