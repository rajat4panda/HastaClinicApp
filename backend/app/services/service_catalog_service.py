"""
Service catalog service — Step C2.
Handles both public (customer) and admin (staff) operations.
"""
from __future__ import annotations

import math
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories.service_repo import ServiceCategoryRepository, ServiceRepository
from app.schemas.service_catalog import (
    ServiceCategoryCreate,
    ServiceCategoryOut,
    ServiceCategoryUpdate,
    ServiceCreate,
    ServiceListOut,
    ServiceOut,
    ServiceUpdate,
)


class ServiceCatalogService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.cat_repo = ServiceCategoryRepository(db)
        self.svc_repo = ServiceRepository(db)

    # ── Public: categories ─────────────────────────────────────────────────────

    async def list_categories(self, branch_id: UUID) -> list[ServiceCategoryOut]:
        cats = await self.cat_repo.list_active(branch_id)
        return [ServiceCategoryOut.model_validate(c) for c in cats]

    async def get_category(self, category_id: UUID, branch_id: UUID) -> ServiceCategoryOut:
        cat = await self.cat_repo.get_by_id_and_branch(category_id, branch_id)
        if not cat:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")
        return ServiceCategoryOut.model_validate(cat)

    # ── Public: services ───────────────────────────────────────────────────────

    async def list_services(
        self,
        branch_id: UUID,
        category_id: UUID | None = None,
        search: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> ServiceListOut:
        offset = (page - 1) * size
        items, total = await self.svc_repo.list_active(
            branch_id, category_id=category_id, search=search, limit=size, offset=offset
        )
        return ServiceListOut(
            items=[ServiceOut.from_orm_with_category(s) for s in items],
            total=total,
            page=page,
            size=size,
            pages=max(1, math.ceil(total / size)),
        )

    async def get_service(self, service_id: UUID, branch_id: UUID) -> ServiceOut:
        svc = await self.svc_repo.get_active_by_id(service_id, branch_id)
        if not svc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service not found.")
        return ServiceOut.from_orm_with_category(svc)

    # ── Staff admin: categories ────────────────────────────────────────────────

    async def create_category(self, branch_id: UUID, payload: ServiceCategoryCreate) -> ServiceCategoryOut:
        cat = await self.cat_repo.create(branch_id=branch_id, **payload.model_dump())
        await self.db.commit()
        await self.db.refresh(cat)
        return ServiceCategoryOut.model_validate(cat)

    async def update_category(
        self, category_id: UUID, branch_id: UUID, payload: ServiceCategoryUpdate
    ) -> ServiceCategoryOut:
        cat = await self.cat_repo.get_by_id_and_branch(category_id, branch_id)
        if not cat:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")
        updates = {k: v for k, v in payload.model_dump().items() if v is not None}
        cat = await self.cat_repo.update(cat, **updates)
        await self.db.commit()
        return ServiceCategoryOut.model_validate(cat)

    # ── Staff admin: services ──────────────────────────────────────────────────

    async def create_service(self, branch_id: UUID, payload: ServiceCreate) -> ServiceOut:
        # Validate category belongs to branch if supplied
        if payload.category_id:
            cat = await self.cat_repo.get_by_id_and_branch(payload.category_id, branch_id)
            if not cat:
                raise HTTPException(status_code=400, detail="Category not found in this branch.")
        svc = await self.svc_repo.create(branch_id=branch_id, **payload.model_dump())
        await self.db.commit()
        await self.db.refresh(svc)
        return ServiceOut.from_orm_with_category(svc)

    async def update_service(
        self, service_id: UUID, branch_id: UUID, payload: ServiceUpdate
    ) -> ServiceOut:
        svc = await self.svc_repo.get_by_id_and_branch(service_id, branch_id)
        if not svc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service not found.")
        updates = {k: v for k, v in payload.model_dump().items() if v is not None}
        svc = await self.svc_repo.update(svc, **updates)
        await self.db.commit()
        return ServiceOut.from_orm_with_category(svc)

    async def delete_service(self, service_id: UUID, branch_id: UUID) -> None:
        svc = await self.svc_repo.get_by_id_and_branch(service_id, branch_id)
        if not svc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service not found.")
        svc = await self.svc_repo.update(svc, is_active=False)
        await self.db.commit()

    # ── Treatment kit (S19 / P5-04b) ────────────────────────────────────────

    async def get_kit(self, service_id: UUID, branch_id: UUID) -> list[dict]:
        """Return the service's consumable kit (item id, name, unit, qty)."""
        from sqlalchemy import select
        from app.db.models.inventory import InventoryItem
        from app.db.models.service_consumable import ServiceConsumable

        svc = await self.svc_repo.get_by_id_and_branch(service_id, branch_id)
        if not svc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service not found.")

        rows = (await self.db.execute(
            select(ServiceConsumable, InventoryItem)
            .join(InventoryItem, InventoryItem.id == ServiceConsumable.inventory_item_id)
            .where(ServiceConsumable.service_id == service_id)
            .order_by(InventoryItem.name)
        )).all()
        return [
            {
                "id": sc.id,
                "inventory_item_id": sc.inventory_item_id,
                "item_name": item.name,
                "unit": item.unit,
                "quantity": sc.quantity,
            }
            for sc, item in rows
        ]

    async def set_kit(
        self, service_id: UUID, branch_id: UUID, items: list[tuple[UUID, float]]
    ) -> list[dict]:
        """Replace the whole kit for a service.

        Validates the service belongs to the branch and every item is an
        active inventory item in the same branch. Rejects duplicates and
        non-positive quantities. Replace-all keeps the admin UX simple: the
        client sends the desired kit, we diff to that exact set.
        """
        from sqlalchemy import delete, select
        from app.db.models.inventory import InventoryItem
        from app.db.models.service_consumable import ServiceConsumable

        svc = await self.svc_repo.get_by_id_and_branch(service_id, branch_id)
        if not svc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service not found.")

        # De-dupe + validate quantities.
        seen: set[UUID] = set()
        clean: list[tuple[UUID, float]] = []
        for item_id, qty in items:
            if qty is None or float(qty) <= 0:
                raise HTTPException(status_code=400, detail="Each kit quantity must be > 0.")
            if item_id in seen:
                raise HTTPException(status_code=400, detail=f"Duplicate item {item_id} in kit.")
            seen.add(item_id)
            clean.append((item_id, qty))

        # Validate every item exists, is active, and belongs to this branch.
        if clean:
            valid_ids = set((await self.db.scalars(
                select(InventoryItem.id).where(
                    InventoryItem.id.in_([i for i, _ in clean]),
                    InventoryItem.branch_id == branch_id,
                    InventoryItem.is_active.is_(True),
                )
            )).all())
            missing = seen - valid_ids
            if missing:
                raise HTTPException(
                    status_code=400,
                    detail=f"Items not found / inactive in this branch: {sorted(map(str, missing))}",
                )

        # Replace-all.
        await self.db.execute(
            delete(ServiceConsumable).where(ServiceConsumable.service_id == service_id)
        )
        for item_id, qty in clean:
            self.db.add(ServiceConsumable(
                service_id=service_id, inventory_item_id=item_id, quantity=qty,
            ))
        await self.db.commit()
        return await self.get_kit(service_id, branch_id)
