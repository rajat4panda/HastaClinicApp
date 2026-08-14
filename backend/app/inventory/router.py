"""
Inventory API Router — /api/v1/inventory  (Step 11)

Static paths (categories, items/alerts, grns, pos, dispersals, stocktake, movements)
are all declared BEFORE any /{id} dynamic routes.

GET    /inventory/categories              List categories
POST   /inventory/categories              Create category
GET    /inventory/items                   List items (filterable)
POST   /inventory/items                   Create item
GET    /inventory/items/alerts/reorder    Low stock alert list
GET    /inventory/items/alerts/expiry     Expiring batch list
GET    /inventory/items/{id}              Item detail
PATCH  /inventory/items/{id}              Update item
GET    /inventory/grns                    List GRNs
POST   /inventory/grns                    Receive stock (create GRN)
GET    /inventory/grns/{id}               GRN detail
GET    /inventory/purchase-orders         List POs
POST   /inventory/purchase-orders         Create PO
PATCH  /inventory/purchase-orders/{id}/status  Update PO status
GET    /inventory/dispersals              List dispersals
POST   /inventory/dispersals              Issue stock (dispersal)
POST   /inventory/stocktake               Conduct stocktake
GET    /inventory/movements               Movement ledger
"""
from __future__ import annotations

from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.user import User, UserRole
from app.inventory.schemas import (
    CategoryCreate, CategoryResponse,
    DispersalCreate, DispersalResponse,
    ExpiryAlertResponse, GRNCreate, GRNResponse,
    ItemCreate, ItemResponse, ItemUpdate,
    MovementResponse, POCreate, POResponse, POStatusUpdate,
    ReorderAlertResponse, StocktakeRequest, StocktakeResponse,
)
from app.inventory.service import InventoryService

router = APIRouter(prefix="/inventory", tags=["Inventory"])

_ALL   = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.INVENTORY_MGR,
          UserRole.DOCTOR, UserRole.FRONT_DESK, UserRole.CASHIER]
_MGMT  = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.INVENTORY_MGR]

SessionDep  = Annotated[AsyncSession, Depends(get_db)]
BranchIdDep = Annotated[UUID, Depends(get_branch_id)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _svc(session: SessionDep) -> InventoryService:
    return InventoryService(session)


# ── Categories ────────────────────────────────────────────────────────────────

@router.get("/categories", response_model=list[CategoryResponse],
            dependencies=[Depends(require_roles(*_ALL))])
async def list_categories(branch_id: BranchIdDep, svc: InventoryService = Depends(_svc)):
    return await svc.list_categories(branch_id)


@router.post("/categories", response_model=CategoryResponse,
             status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_roles(*_MGMT))])
async def create_category(body: CategoryCreate, branch_id: BranchIdDep,
                          svc: InventoryService = Depends(_svc)):
    return await svc.create_category(branch_id, body)


# ── Item alerts (STATIC — must be before /items/{id}) ─────────────────────────

@router.get("/items/alerts/reorder", response_model=list[ReorderAlertResponse],
            dependencies=[Depends(require_roles(*_ALL))])
async def reorder_alerts(branch_id: BranchIdDep, svc: InventoryService = Depends(_svc)):
    return await svc.get_reorder_alerts(branch_id)


@router.get("/items/alerts/expiry", response_model=list[ExpiryAlertResponse],
            dependencies=[Depends(require_roles(*_ALL))])
async def expiry_alerts(branch_id: BranchIdDep,
                        within_days: int = Query(90, ge=1, le=365),
                        svc: InventoryService = Depends(_svc)):
    return await svc.get_expiry_alerts(branch_id, within_days)


# ── Items ─────────────────────────────────────────────────────────────────────

@router.get("/items", response_model=list[ItemResponse],
            dependencies=[Depends(require_roles(*_ALL))])
async def list_items(
    branch_id:      BranchIdDep,
    active_only:    bool           = Query(True),
    category_id:    Optional[int]  = Query(None),
    search:         Optional[str]  = Query(None),
    low_stock_only: bool           = Query(False),
    svc: InventoryService = Depends(_svc),
):
    return await svc.list_items(branch_id, active_only, category_id, search, low_stock_only)


@router.post("/items", response_model=ItemResponse,
             status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_roles(*_MGMT))])
async def create_item(body: ItemCreate, branch_id: BranchIdDep,
                      svc: InventoryService = Depends(_svc)):
    return await svc.create_item(branch_id, body)


@router.get("/items/{item_id}", response_model=ItemResponse,
            dependencies=[Depends(require_roles(*_ALL))])
async def get_item(item_id: UUID, branch_id: BranchIdDep,
                   svc: InventoryService = Depends(_svc)):
    return await svc.get_item(item_id, branch_id)


@router.patch("/items/{item_id}", response_model=ItemResponse,
              dependencies=[Depends(require_roles(*_MGMT))])
async def update_item(item_id: UUID, body: ItemUpdate, branch_id: BranchIdDep,
                      svc: InventoryService = Depends(_svc)):
    return await svc.update_item(item_id, branch_id, body)


# ── GRNs ──────────────────────────────────────────────────────────────────────

@router.get("/grns", response_model=list[GRNResponse],
            dependencies=[Depends(require_roles(*_ALL))])
async def list_grns(branch_id: BranchIdDep, svc: InventoryService = Depends(_svc)):
    return await svc.list_grns(branch_id)


@router.post("/grns", response_model=GRNResponse,
             status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_roles(*_MGMT))])
async def create_grn(body: GRNCreate, branch_id: BranchIdDep,
                     current_user: CurrentUser, svc: InventoryService = Depends(_svc)):
    return await svc.create_grn(branch_id, body, current_user.id)


# ── Purchase Orders ───────────────────────────────────────────────────────────

@router.get("/purchase-orders", response_model=list[POResponse],
            dependencies=[Depends(require_roles(*_ALL))])
async def list_pos(branch_id: BranchIdDep,
                   po_status: Optional[str] = Query(None, alias="status"),
                   svc: InventoryService = Depends(_svc)):
    return await svc.list_pos(branch_id, po_status)


@router.post("/purchase-orders", response_model=POResponse,
             status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_roles(*_MGMT))])
async def create_po(body: POCreate, branch_id: BranchIdDep,
                    current_user: CurrentUser, svc: InventoryService = Depends(_svc)):
    return await svc.create_po(branch_id, body, current_user.id)


@router.patch("/purchase-orders/{po_id}/status", response_model=POResponse,
              dependencies=[Depends(require_roles(*_MGMT))])
async def update_po_status(po_id: UUID, body: POStatusUpdate,
                           branch_id: BranchIdDep, svc: InventoryService = Depends(_svc)):
    return await svc.update_po_status(po_id, branch_id, body)


# ── Dispersals ────────────────────────────────────────────────────────────────

@router.get("/dispersals", response_model=list[DispersalResponse],
            dependencies=[Depends(require_roles(*_ALL))])
async def list_dispersals(branch_id: BranchIdDep,
                          appointment_id: Optional[UUID] = Query(None),
                          svc: InventoryService = Depends(_svc)):
    return await svc.list_dispersals(branch_id, appointment_id)


@router.post("/dispersals", response_model=DispersalResponse,
             status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_roles(*_MGMT))])
async def create_dispersal(body: DispersalCreate, branch_id: BranchIdDep,
                           current_user: CurrentUser, svc: InventoryService = Depends(_svc)):
    return await svc.create_dispersal(branch_id, body, current_user.id)


# ── Stocktake ─────────────────────────────────────────────────────────────────

@router.post("/stocktake", response_model=StocktakeResponse,
             dependencies=[Depends(require_roles(*_MGMT))])
async def conduct_stocktake(body: StocktakeRequest, branch_id: BranchIdDep,
                            current_user: CurrentUser, svc: InventoryService = Depends(_svc)):
    return await svc.conduct_stocktake(branch_id, body, current_user.id)


# ── Movement ledger ───────────────────────────────────────────────────────────

@router.get("/movements", response_model=list[MovementResponse],
            dependencies=[Depends(require_roles(*_ALL))])
async def list_movements(branch_id: BranchIdDep,
                         item_id: Optional[UUID] = Query(None),
                         svc: InventoryService = Depends(_svc)):
    return await svc.list_movements(branch_id, item_id)
