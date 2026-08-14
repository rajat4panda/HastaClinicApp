"""Integration test: ``POdraftService.draft_for_branch`` (P5-05).

Scenarios pinned
----------------
1. **Happy path** — 3 items below par from 2 suppliers → 2 DRAFT POs
   (one per supplier, items grouped correctly).
2. **No items below par** — clean run, no DRAFTs, summary reflects.
3. **Idempotent re-run** — second sweep finds the existing DRAFTs
   and skips those suppliers.
4. **Mixed supplier states** — supplier A has an open auto DRAFT
   (skip), supplier B does not (draft created).
5. **NULL supplier_contact** — items group into UNASSIGNED bucket
   and a DRAFT is still created (manager triages contact info).
6. **Inactive item excluded** — ``is_active=False`` rows ignored.
7. **No reorder policy excluded** — ``reorder_level=0`` rows ignored.

Same SQLite-mirror pattern as the other Phase-5 integration tests.
"""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, Integer, Numeric, String, Text,
    UniqueConstraint, func,
)
from sqlalchemy.ext.asyncio import (
    AsyncSession, async_sessionmaker, create_async_engine,
)
from sqlalchemy.orm import declarative_base, relationship


TestBase = declarative_base()


# ── Mirror tables ──────────────────────────────────────────────────────────

class _Branch(TestBase):
    __tablename__ = "branches"
    id        = Column(String, primary_key=True)
    name      = Column(String, default="Test Branch")
    is_active = Column(Boolean, default=True)
    email     = Column(String, nullable=True)
    phone     = Column(String, nullable=True)


class _InventoryItem(TestBase):
    __tablename__ = "inventory_items"
    id               = Column(String, primary_key=True)
    branch_id        = Column(String, ForeignKey("branches.id"))
    name             = Column(String)
    sku              = Column(String, unique=True)
    unit             = Column(String, default="ea")
    reorder_level    = Column(Numeric(12, 2), default=0)
    max_stock        = Column(Numeric(12, 2), nullable=True)
    current_stock    = Column(Numeric(14, 2), default=0)
    unit_cost        = Column(Numeric(12, 2), nullable=True)
    supplier_contact = Column(String, nullable=True)
    is_active        = Column(Boolean, default=True)


class _PurchaseOrder(TestBase):
    __tablename__ = "purchase_orders"
    id               = Column(String, primary_key=True)
    branch_id        = Column(String, ForeignKey("branches.id"))
    created_by_id    = Column(String, nullable=True)
    grn_id           = Column(String, nullable=True)
    po_number        = Column(String, unique=True)
    supplier_name    = Column(String)
    supplier_contact = Column(String, nullable=True)
    expected_date    = Column(DateTime, nullable=True)
    status           = Column(String, default="DRAFT")
    total_value      = Column(Numeric(14, 2), default=0)
    notes            = Column(Text, nullable=True)
    created_via      = Column(String, default="manual")    # P5-05

    items = relationship("_PurchaseOrderItem", backref="po")


class _PurchaseOrderItem(TestBase):
    __tablename__ = "purchase_order_items"
    id                = Column(Integer, primary_key=True, autoincrement=True)
    po_id             = Column(String, ForeignKey("purchase_orders.id"))
    inventory_item_id = Column(String)
    quantity_ordered  = Column(Numeric(12, 2))
    unit_cost         = Column(Numeric(12, 2))
    total_cost        = Column(Numeric(14, 2))
    notes             = Column(Text, nullable=True)


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
async def session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(TestBase.metadata.create_all)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    @asynccontextmanager
    async def factory():
        async with SessionLocal() as s:
            yield s
    yield factory
    await engine.dispose()


@pytest.fixture
def patched_service(monkeypatch):
    """Swap the service's model imports for the SQLite mirrors."""
    import app.services.po_draft_service as svc_mod

    monkeypatch.setattr(svc_mod, "Branch",            _Branch)
    monkeypatch.setattr(svc_mod, "InventoryItem",     _InventoryItem)
    monkeypatch.setattr(svc_mod, "PurchaseOrder",     _PurchaseOrder)
    monkeypatch.setattr(svc_mod, "PurchaseOrderItem", _PurchaseOrderItem)

    from app.services.po_draft_service import POdraftService
    return POdraftService


# ── Seeding helpers ────────────────────────────────────────────────────────

async def _seed_branch(factory, *, email: str | None = "manager@example.com"):
    branch_id = str(uuid.uuid4())
    async with factory() as s:
        s.add(_Branch(id=branch_id, name="Test Branch", email=email))
        await s.commit()
    return branch_id


async def _seed_item(
    factory,
    *,
    branch_id:        str,
    name:             str,
    current_stock:    Decimal,
    reorder_level:    Decimal,
    supplier_contact: str | None,
    max_stock:        Decimal | None = None,
    unit_cost:        Decimal | None = Decimal("100"),
    is_active:        bool = True,
):
    item_id = str(uuid.uuid4())
    async with factory() as s:
        s.add(_InventoryItem(
            id               = item_id,
            branch_id        = branch_id,
            name             = name,
            sku              = f"SKU-{item_id[:8]}",
            current_stock    = current_stock,
            reorder_level    = reorder_level,
            max_stock        = max_stock,
            unit_cost        = unit_cost,
            supplier_contact = supplier_contact,
            is_active        = is_active,
        ))
        await s.commit()
    return item_id


async def _count_pos(factory, branch_id: str) -> int:
    from sqlalchemy import select
    async with factory() as s:
        result = await s.execute(
            select(func.count()).select_from(_PurchaseOrder)
                .where(_PurchaseOrder.branch_id == branch_id)
        )
        return int(result.scalar() or 0)


async def _list_pos(factory, branch_id: str) -> list:
    from sqlalchemy import select
    async with factory() as s:
        result = await s.execute(
            select(_PurchaseOrder).where(_PurchaseOrder.branch_id == branch_id)
            .order_by(_PurchaseOrder.po_number)
        )
        return list(result.scalars().all())


# ── 1. Happy path ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_three_items_two_suppliers_creates_two_pos(
    session_factory, patched_service,
):
    branch_id = await _seed_branch(session_factory)

    await _seed_item(
        session_factory,
        branch_id=branch_id, name="Botox 100u",
        current_stock=Decimal("2"), reorder_level=Decimal("10"),
        supplier_contact="Allergan India", unit_cost=Decimal("3500"),
    )
    await _seed_item(
        session_factory,
        branch_id=branch_id, name="Filler X",
        current_stock=Decimal("0"), reorder_level=Decimal("5"),
        supplier_contact="Galderma", unit_cost=Decimal("12000"),
    )
    await _seed_item(
        session_factory,
        branch_id=branch_id, name="Filler Y",
        current_stock=Decimal("1"), reorder_level=Decimal("5"),
        supplier_contact="Galderma", unit_cost=Decimal("8000"),
    )

    async with session_factory() as session:
        svc = patched_service(session)
        summary = await svc.draft_for_branch(uuid.UUID(branch_id))
        await session.commit()

    assert summary.items_below_par == 3
    assert summary.pos_drafted     == 2     # one per supplier
    assert summary.pos_skipped     == 0

    # Two POs in the DB.
    pos = await _list_pos(session_factory, branch_id)
    assert len(pos) == 2
    suppliers = {p.supplier_name for p in pos}
    assert suppliers == {"Allergan India", "Galderma"}

    # All POs are auto_reorder + DRAFT.
    for p in pos:
        assert p.status      == "DRAFT"
        assert p.created_via == "auto_reorder"


# ── 2. Empty / clean state ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_no_items_below_par_drafts_nothing(session_factory, patched_service):
    branch_id = await _seed_branch(session_factory)
    # Item is well above its reorder level.
    await _seed_item(
        session_factory,
        branch_id=branch_id, name="Plenty",
        current_stock=Decimal("100"), reorder_level=Decimal("10"),
        supplier_contact="Acme",
    )

    async with session_factory() as session:
        svc = patched_service(session)
        summary = await svc.draft_for_branch(uuid.UUID(branch_id))
        await session.commit()

    assert summary.items_below_par == 0
    assert summary.pos_drafted     == 0
    assert summary.pos_skipped     == 0
    assert await _count_pos(session_factory, branch_id) == 0


# ── 3. Idempotent re-run ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_second_run_skips_suppliers_with_open_drafts(
    session_factory, patched_service,
):
    branch_id = await _seed_branch(session_factory)
    await _seed_item(
        session_factory,
        branch_id=branch_id, name="Botox",
        current_stock=Decimal("2"), reorder_level=Decimal("10"),
        supplier_contact="Allergan",
    )

    # First run drafts.
    async with session_factory() as session:
        svc = patched_service(session)
        s1 = await svc.draft_for_branch(uuid.UUID(branch_id))
        await session.commit()
    assert s1.pos_drafted == 1

    # Second run finds the open DRAFT and skips.
    async with session_factory() as session:
        svc = patched_service(session)
        s2 = await svc.draft_for_branch(uuid.UUID(branch_id))
        await session.commit()
    assert s2.pos_drafted == 0
    assert s2.pos_skipped == 1
    assert await _count_pos(session_factory, branch_id) == 1


# ── 4. Mixed supplier states ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_one_supplier_skipped_one_drafted(session_factory, patched_service):
    """Allergan already has an open auto DRAFT; Galderma doesn't.
    Only Galderma gets a fresh draft."""
    branch_id = await _seed_branch(session_factory)

    await _seed_item(
        session_factory,
        branch_id=branch_id, name="Botox",
        current_stock=Decimal("2"), reorder_level=Decimal("10"),
        supplier_contact="Allergan",
    )
    await _seed_item(
        session_factory,
        branch_id=branch_id, name="Filler",
        current_stock=Decimal("1"), reorder_level=Decimal("5"),
        supplier_contact="Galderma",
    )

    # Pre-seed an existing auto DRAFT for Allergan.
    async with session_factory() as s:
        s.add(_PurchaseOrder(
            id            = str(uuid.uuid4()),
            branch_id     = branch_id,
            po_number     = "PO-PRE-EXISTING",
            supplier_name = "Allergan",
            status        = "DRAFT",
            created_via   = "auto_reorder",
            total_value   = Decimal("0"),
        ))
        await s.commit()

    async with session_factory() as session:
        svc = patched_service(session)
        summary = await svc.draft_for_branch(uuid.UUID(branch_id))
        await session.commit()

    assert summary.pos_drafted == 1     # Galderma only
    assert summary.pos_skipped == 1     # Allergan already had open DRAFT
    assert summary.items_below_par == 2

    pos = await _list_pos(session_factory, branch_id)
    suppliers = {p.supplier_name for p in pos}
    assert suppliers == {"Allergan", "Galderma"}    # one each


@pytest.mark.asyncio
async def test_existing_manual_draft_does_not_block_auto_draft(
    session_factory, patched_service,
):
    """A manager's manual DRAFT for the same supplier should NOT block
    the daily auto-sweep from creating its own DRAFT. Different intents,
    different review queues — the created_via filter ensures the
    idempotency check only matches auto-created rows."""
    branch_id = await _seed_branch(session_factory)
    await _seed_item(
        session_factory,
        branch_id=branch_id, name="Botox",
        current_stock=Decimal("2"), reorder_level=Decimal("10"),
        supplier_contact="Allergan",
    )

    # Pre-seed a MANUAL DRAFT.
    async with session_factory() as s:
        s.add(_PurchaseOrder(
            id            = str(uuid.uuid4()),
            branch_id     = branch_id,
            po_number     = "PO-MANUAL",
            supplier_name = "Allergan",
            status        = "DRAFT",
            created_via   = "manual",         # ← manual, not auto
            total_value   = Decimal("0"),
        ))
        await s.commit()

    async with session_factory() as session:
        svc = patched_service(session)
        summary = await svc.draft_for_branch(uuid.UUID(branch_id))
        await session.commit()

    # Auto-sweep ignores the manual DRAFT and creates its own.
    assert summary.pos_drafted == 1
    assert summary.pos_skipped == 0
    assert await _count_pos(session_factory, branch_id) == 2


# ── 5. NULL supplier ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_null_supplier_creates_unassigned_draft(
    session_factory, patched_service,
):
    """Items without a supplier still get a DRAFT under the UNASSIGNED
    bucket. Manager fills in the contact and sends."""
    from app.services.po_draft_service import UNASSIGNED_SUPPLIER

    branch_id = await _seed_branch(session_factory)
    await _seed_item(
        session_factory,
        branch_id=branch_id, name="Mystery Item",
        current_stock=Decimal("0"), reorder_level=Decimal("5"),
        supplier_contact=None,
    )

    async with session_factory() as session:
        svc = patched_service(session)
        summary = await svc.draft_for_branch(uuid.UUID(branch_id))
        await session.commit()

    assert summary.pos_drafted == 1
    pos = await _list_pos(session_factory, branch_id)
    assert pos[0].supplier_name == UNASSIGNED_SUPPLIER
    # supplier_contact column kept NULL on the PO so the manager UI
    # surfaces a "missing contact" indicator.
    assert pos[0].supplier_contact is None


# ── 6. & 7. Exclusion rules ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_inactive_item_is_ignored(session_factory, patched_service):
    branch_id = await _seed_branch(session_factory)
    await _seed_item(
        session_factory,
        branch_id=branch_id, name="Discontinued",
        current_stock=Decimal("0"), reorder_level=Decimal("5"),
        supplier_contact="Acme", is_active=False,
    )

    async with session_factory() as session:
        svc = patched_service(session)
        summary = await svc.draft_for_branch(uuid.UUID(branch_id))
        await session.commit()

    assert summary.items_below_par == 0
    assert summary.pos_drafted == 0


@pytest.mark.asyncio
async def test_zero_reorder_level_is_ignored(session_factory, patched_service):
    """An item with reorder_level=0 means the operator hasn't set a
    reorder policy. Auto-sweeping is presumptuous — skip."""
    branch_id = await _seed_branch(session_factory)
    await _seed_item(
        session_factory,
        branch_id=branch_id, name="No-policy item",
        current_stock=Decimal("0"), reorder_level=Decimal("0"),
        supplier_contact="Acme",
    )

    async with session_factory() as session:
        svc = patched_service(session)
        summary = await svc.draft_for_branch(uuid.UUID(branch_id))
        await session.commit()

    assert summary.items_below_par == 0
    assert summary.pos_drafted == 0


# ── 8. PO line-item totals ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_po_total_value_sums_correctly(session_factory, patched_service):
    """current=2, reorder=10, max=None → suggest 18; unit_cost=100
    → line_total=1800; PO total_value=1800."""
    branch_id = await _seed_branch(session_factory)
    await _seed_item(
        session_factory,
        branch_id=branch_id, name="Item",
        current_stock=Decimal("2"), reorder_level=Decimal("10"),
        supplier_contact="Acme", unit_cost=Decimal("100"),
    )

    async with session_factory() as session:
        svc = patched_service(session)
        await svc.draft_for_branch(uuid.UUID(branch_id))
        await session.commit()

    pos = await _list_pos(session_factory, branch_id)
    assert pos[0].total_value == Decimal("1800.00")
