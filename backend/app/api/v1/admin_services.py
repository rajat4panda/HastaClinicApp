"""
Staff admin routes for services catalog — Step C2.
Mounted at /api/v1/admin/services — requires BRANCH_MGR or SUPER_ADMIN.

POST   /api/v1/admin/service-categories
PATCH  /api/v1/admin/service-categories/{id}
POST   /api/v1/admin/services
PATCH  /api/v1/admin/services/{id}
DELETE /api/v1/admin/services/{id}
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, require_roles
from app.db.models.user import UserRole
from app.schemas.service_catalog import (
    ServiceCategoryCreate,
    ServiceCategoryOut,
    ServiceCategoryUpdate,
    ServiceCreate,
    ServiceOut,
    ServiceUpdate,
)
from app.services.service_catalog_service import ServiceCatalogService

router = APIRouter(prefix="/admin", tags=["Admin — Services Catalog"])

_ADMIN = require_roles(UserRole.BRANCH_MGR, UserRole.SUPER_ADMIN)


def _svc(db: AsyncSession = Depends(get_db)) -> ServiceCatalogService:
    return ServiceCatalogService(db)


# ── Categories ─────────────────────────────────────────────────────────────────

@router.post(
    "/service-categories",
    response_model=ServiceCategoryOut,
    status_code=201,
    summary="Create a service category",
)
async def create_category(
    payload: ServiceCategoryCreate,
    branch_id: UUID = Depends(get_branch_id),
    svc: ServiceCatalogService = Depends(_svc),
    _: None = Depends(_ADMIN),
) -> ServiceCategoryOut:
    return await svc.create_category(branch_id, payload)


@router.patch(
    "/service-categories/{category_id}",
    response_model=ServiceCategoryOut,
    summary="Update a service category",
)
async def update_category(
    category_id: UUID,
    payload: ServiceCategoryUpdate,
    branch_id: UUID = Depends(get_branch_id),
    svc: ServiceCatalogService = Depends(_svc),
    _: None = Depends(_ADMIN),
) -> ServiceCategoryOut:
    return await svc.update_category(category_id, branch_id, payload)


# ── Services ───────────────────────────────────────────────────────────────────

@router.post(
    "/services",
    response_model=ServiceOut,
    status_code=201,
    summary="Create a new service",
)
async def create_service(
    payload: ServiceCreate,
    branch_id: UUID = Depends(get_branch_id),
    svc: ServiceCatalogService = Depends(_svc),
    _: None = Depends(_ADMIN),
) -> ServiceOut:
    return await svc.create_service(branch_id, payload)


@router.patch(
    "/services/{service_id}",
    response_model=ServiceOut,
    summary="Update a service",
)
async def update_service(
    service_id: UUID,
    payload: ServiceUpdate,
    branch_id: UUID = Depends(get_branch_id),
    svc: ServiceCatalogService = Depends(_svc),
    _: None = Depends(_ADMIN),
) -> ServiceOut:
    return await svc.update_service(service_id, branch_id, payload)


@router.delete(
    "/services/{service_id}",
    status_code=204,
    response_model=None,
    summary="Soft-delete a service (sets is_active=False)",
)
async def delete_service(
    service_id: UUID,
    branch_id: UUID = Depends(get_branch_id),
    svc: ServiceCatalogService = Depends(_svc),
    _: None = Depends(_ADMIN),
) -> None:
    await svc.delete_service(service_id, branch_id)


# ── S19 (P5-04b): treatment kit (service ↔ consumables) ────────────────────
from typing import List as _KList
from decimal import Decimal as _KDecimal
from pydantic import BaseModel as _KBM, Field as _KField


class KitItemIn(_KBM):
    inventory_item_id: UUID
    quantity:          _KDecimal = _KField(..., gt=0)


class KitItemOut(_KBM):
    id:                UUID
    inventory_item_id: UUID
    item_name:         str
    unit:              str
    quantity:          _KDecimal
    model_config = {"from_attributes": True}


class KitIn(_KBM):
    items: _KList[KitItemIn]


@router.get(
    "/services/{service_id}/consumables",
    response_model=_KList[KitItemOut],
    summary="Get the treatment kit (consumables) for a service",
)
async def get_service_kit(
    service_id: UUID,
    branch_id: UUID = Depends(get_branch_id),
    svc: ServiceCatalogService = Depends(_svc),
    _: None = Depends(_ADMIN),
):
    return await svc.get_kit(service_id, branch_id)


@router.put(
    "/services/{service_id}/consumables",
    response_model=_KList[KitItemOut],
    summary="Replace the treatment kit (consumables) for a service",
)
async def set_service_kit(
    service_id: UUID,
    body: KitIn,
    branch_id: UUID = Depends(get_branch_id),
    svc: ServiceCatalogService = Depends(_svc),
    _: None = Depends(_ADMIN),
):
    return await svc.set_kit(
        service_id, branch_id,
        [(i.inventory_item_id, i.quantity) for i in body.items],
    )


# ── P3-15: Branch list for Super Admin BranchSwitcher ──────────────────────

from typing import List as _List
from pydantic import BaseModel as _BM

class BranchOut(_BM):
    id:        UUID
    name:      str
    code:      str
    is_active: bool
    model_config = {"from_attributes": True}

@router.get(
    "/branches",
    response_model=_List[BranchOut],
    summary="List all active branches (SUPER_ADMIN only — for context switcher)",
)
async def list_all_branches(
    _: None = Depends(_ADMIN),
    db: "AsyncSession" = Depends(__import__("app.core.database", fromlist=["get_db"]).get_db),
):
    from sqlalchemy import select
    from app.db.models.branch import Branch
    result = await db.execute(
        select(Branch).where(Branch.is_active.is_(True)).order_by(Branch.name)
    )
    return result.scalars().all()
