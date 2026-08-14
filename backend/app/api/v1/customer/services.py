"""
Customer services catalog routes — Step C2.
All endpoints are public (no auth required) so customers can browse
before logging in. Branch is resolved from query param or default branch.

GET /api/v1/customer/branches
GET /api/v1/customer/categories
GET /api/v1/customer/categories/{id}
GET /api/v1/customer/services
GET /api/v1/customer/services/{id}

Iter 3 hotfix: added structured logging on /services so silent empty-result
bugs surface in the API logs (input branch_id, raw matched count, returned
count). When the customer UI shows "no treatments to show yet", the API log
is now the source of truth for whether the call reached the DB and what it
returned.
"""
from __future__ import annotations

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.db.models.branch import Branch
from app.db.models.service import Service
from app.schemas.service_catalog import ServiceCategoryOut, ServiceListOut, ServiceOut
from app.services.service_catalog_service import ServiceCatalogService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Customer — Services Catalog"])


def _svc(db: AsyncSession = Depends(get_db)) -> ServiceCatalogService:
    return ServiceCatalogService(db)


# ── Public: list active branches ──────────────────────────────────────────────

class BranchOut(BaseModel):
    id:   UUID
    name: str
    city: str | None = None

    model_config = {"from_attributes": True}


@router.get(
    "/branches",
    response_model=list[BranchOut],
    summary="List active branches (public — no auth required)",
)
async def list_branches(
    db: AsyncSession = Depends(get_db),
) -> list[BranchOut]:
    result = await db.execute(
        select(Branch)
        .where(Branch.is_active.is_(True))
        .order_by(Branch.name)
    )
    branches = [BranchOut.model_validate(b) for b in result.scalars().all()]
    logger.info("customer.branches.list returned=%d", len(branches))
    return branches


# ── Public: categories ────────────────────────────────────────────────────────

@router.get(
    "/categories",
    response_model=list[ServiceCategoryOut],
    summary="List all active service categories",
)
async def list_categories(
    branch_id: UUID = Query(..., description="Branch UUID"),
    svc: ServiceCatalogService = Depends(_svc),
) -> list[ServiceCategoryOut]:
    cats = await svc.list_categories(branch_id)
    logger.info("customer.categories.list branch_id=%s returned=%d", branch_id, len(cats))
    return cats


@router.get(
    "/categories/{category_id}",
    response_model=ServiceCategoryOut,
    summary="Get a single service category",
)
async def get_category(
    category_id: UUID,
    branch_id: UUID = Query(...),
    svc: ServiceCatalogService = Depends(_svc),
) -> ServiceCategoryOut:
    return await svc.get_category(category_id, branch_id)


# ── Public: services ──────────────────────────────────────────────────────────

@router.get(
    "/services",
    response_model=ServiceListOut,
    summary="List active services (filterable by category, searchable)",
)
async def list_services(
    branch_id:   UUID        = Query(..., description="Branch UUID"),
    category_id: UUID | None = Query(None),
    search:      str | None  = Query(None, description="Search by name or description"),
    page:        int         = Query(1, ge=1),
    size:        int         = Query(20, ge=1, le=100),
    svc: ServiceCatalogService = Depends(_svc),
    db: AsyncSession = Depends(get_db),
) -> ServiceListOut:
    # Diagnostic: count what's actually in the DB for this branch BEFORE the
    # ORM does any serialization. If this shows >0 but `result.total` is 0,
    # the bug is in the ORM layer (lazy loading, model_validate, etc).
    raw_count_q = select(func.count()).select_from(Service).where(
        Service.branch_id == branch_id,
        Service.is_active.is_(True),
    )
    raw_count = (await db.execute(raw_count_q)).scalar_one()

    result = await svc.list_services(branch_id, category_id, search, page, size)

    logger.info(
        "customer.services.list branch_id=%s category_id=%s search=%r "
        "page=%d size=%d raw_db_count=%d total=%d returned=%d",
        branch_id, category_id, search, page, size,
        raw_count, result.total, len(result.items),
    )
    return result


@router.get(
    "/services/{service_id}",
    response_model=ServiceOut,
    summary="Get full detail for a single service",
)
async def get_service(
    service_id: UUID,
    branch_id:  UUID = Query(...),
    svc: ServiceCatalogService = Depends(_svc),
) -> ServiceOut:
    return await svc.get_service(service_id, branch_id)
