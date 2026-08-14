"""Unit tests for inventory FEFO dispersal — P3-17.

Tests the FEFO (first-expiry-first-out) batch selection logic in
InventoryService.create_dispersal() and the negative-stock guard.
All DB calls are mocked via AsyncMock.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.inventory.service import InventoryService


# ── Fixtures ──────────────────────────────────────────────────────────────────

BRANCH_ID = uuid4()
ITEM_ID   = uuid4()
USER_ID   = uuid4()


def _item(**kw) -> MagicMock:
    i = MagicMock()
    i.id            = kw.get("id",            ITEM_ID)
    i.name          = kw.get("name",          "Botox 50U")
    i.sku           = kw.get("sku",           "BOT-50")
    i.unit          = kw.get("unit",          "vial")
    i.current_stock = kw.get("current_stock", "10.00")
    i.unit_cost     = kw.get("unit_cost",     "2500.00")
    i.reorder_level = kw.get("reorder_level", "2.00")
    return i


def _batch(batch_no: str, expiry: datetime.date | None, qty: float) -> MagicMock:
    b = MagicMock()
    b.id            = int(abs(hash(batch_no)) % 10_000)
    b.batch_number  = batch_no
    b.expiry_date   = expiry
    b.qty_available = str(qty)
    b.unit_cost     = "2500.00"
    return b


def _dispersal_request(*items: tuple) -> SimpleNamespace:
    """items: [(inventory_item_id, quantity)]"""
    return SimpleNamespace(
        dispersal_date  = datetime.date.today(),
        appointment_id  = None,
        notes           = None,
        items = [
            SimpleNamespace(inventory_item_id=iid, quantity=qty)
            for iid, qty in items
        ],
    )


def _make_svc(item: MagicMock, batches: list) -> InventoryService:
    repo    = AsyncMock()
    session = AsyncMock()

    repo.get_item_for_update.return_value = item
    repo.get_fefo_batches.return_value    = batches
    repo.save_item.return_value           = item
    repo.append_movement.return_value     = None
    repo.create_dispersal.return_value    = None

    svc       = InventoryService(session=session)
    svc._repo = repo
    svc._s    = session

    # The production code does `session.add(dispersal); await session.flush()` —
    # in a real DB the flush populates id / created_at / updated_at from
    # server-side defaults (gen_random_uuid() + now()). The test stub has to
    # simulate that, otherwise DispersalResponse.model_validate() trips on
    # None values. We hook the synchronous `add()` to seed the attrs.
    def _seed_db_side_defaults(obj):
        # Only seed the bookkeeping columns if they're not already set;
        # tests that pre-populate (e.g. fixture batches with explicit ids)
        # should win.
        for attr, default in (
            ("id",         uuid4()),
            ("created_at", datetime.datetime.now(datetime.timezone.utc)),
            ("updated_at", datetime.datetime.now(datetime.timezone.utc)),
        ):
            if getattr(obj, attr, None) is None:
                try:
                    setattr(obj, attr, default)
                except Exception:
                    pass    # frozen / read-only attr → leave it
    session.add = MagicMock(side_effect=_seed_db_side_defaults)
    session.flush  = AsyncMock()
    session.commit = AsyncMock()

    return svc, repo


# ── Negative-stock guard ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_dispersal_blocks_negative_stock():
    item = _item(current_stock="5.00")
    svc, _ = _make_svc(item, batches=[])

    with pytest.raises(HTTPException) as exc:
        await svc.create_dispersal(
            BRANCH_ID,
            _dispersal_request((ITEM_ID, 10)),  # wants 10, only 5 available
            USER_ID,
        )
    assert exc.value.status_code == 409
    assert "insufficient" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_dispersal_exact_stock_passes():
    item = _item(current_stock="5.00")
    batch = _batch("B001", datetime.date(2026, 12, 31), 5.0)
    svc, repo = _make_svc(item, batches=[batch])

    await svc.create_dispersal(
        BRANCH_ID,
        _dispersal_request((ITEM_ID, 5)),   # exact match
        USER_ID,
    )
    repo.save_item.assert_awaited()


@pytest.mark.asyncio
async def test_dispersal_item_not_found_raises_404():
    repo    = AsyncMock()
    session = AsyncMock()
    repo.get_item_for_update.return_value = None  # item missing

    svc       = InventoryService(session=session)
    svc._repo = repo
    svc._s    = session
    session.flush  = AsyncMock()
    session.commit = AsyncMock()

    with pytest.raises(HTTPException) as exc:
        await svc.create_dispersal(
            BRANCH_ID,
            _dispersal_request((ITEM_ID, 1)),
            USER_ID,
        )
    assert exc.value.status_code == 404


# ── FEFO batch ordering ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fefo_consumes_earliest_expiry_first():
    """
    Two batches: B001 expires sooner, B002 expires later.
    Dispersing 3 units should consume B001 first.
    """
    item    = _item(current_stock="10.00")
    early   = _batch("B001", datetime.date(2026, 6, 30), 5.0)   # expires sooner
    late    = _batch("B002", datetime.date(2026, 12, 31), 5.0)  # expires later

    # FEFO repo returns sorted list (earliest first — as the repo guarantees)
    svc, repo = _make_svc(item, batches=[early, late])

    result = await svc.create_dispersal(
        BRANCH_ID,
        _dispersal_request((ITEM_ID, 3)),
        USER_ID,
    )

    # The first (and only, since 3 ≤ 5) batch consumed must be B001
    assert result.items[0].batch_number == "B001"
    assert result.items[0].quantity == Decimal("3.00")


@pytest.mark.asyncio
async def test_fefo_spans_multiple_batches_when_needed():
    """
    Batch B001 has only 2 units; B002 has 5.
    Dispersing 4 should take all 2 from B001 then 2 from B002.
    """
    item   = _item(current_stock="7.00")
    b001   = _batch("B001", datetime.date(2026, 6, 30), 2.0)
    b002   = _batch("B002", datetime.date(2026, 12, 31), 5.0)
    svc, _ = _make_svc(item, batches=[b001, b002])

    result = await svc.create_dispersal(
        BRANCH_ID,
        _dispersal_request((ITEM_ID, 4)),
        USER_ID,
    )

    assert len(result.items) == 2
    qtys = {r.batch_number: r.quantity for r in result.items}
    assert qtys["B001"] == Decimal("2.00")
    assert qtys["B002"] == Decimal("2.00")


@pytest.mark.asyncio
async def test_fefo_fallback_when_no_batch_data():
    """
    No GRN batch data → plain deduction without batch tracking.
    Should succeed and return one DispersalItemResponse.
    """
    item   = _item(current_stock="10.00")
    svc, _ = _make_svc(item, batches=[])   # no batches

    result = await svc.create_dispersal(
        BRANCH_ID,
        _dispersal_request((ITEM_ID, 3)),
        USER_ID,
    )
    assert len(result.items) == 1
    assert result.items[0].quantity == Decimal("3.00")
    assert result.items[0].grn_item_id is None


@pytest.mark.asyncio
async def test_fefo_decrements_qty_available_on_batch():
    """
    Consuming 3 from a 5-unit batch should leave qty_available = 2.
    """
    item  = _item(current_stock="5.00")
    batch = _batch("B001", datetime.date(2026, 12, 31), 5.0)
    svc, _ = _make_svc(item, batches=[batch])

    await svc.create_dispersal(BRANCH_ID, _dispersal_request((ITEM_ID, 3)), USER_ID)

    # batch.qty_available should have been decremented to 2
    assert Decimal(str(batch.qty_available)) == Decimal("2.00")


@pytest.mark.asyncio
async def test_dispersal_decrements_item_current_stock():
    item   = _item(current_stock="10.00")
    batch  = _batch("B001", None, 10.0)
    svc, repo = _make_svc(item, batches=[batch])

    await svc.create_dispersal(BRANCH_ID, _dispersal_request((ITEM_ID, 4)), USER_ID)

    repo.save_item.assert_awaited()
    # item.current_stock should now be 6
    assert Decimal(str(item.current_stock)) == Decimal("6.00")


@pytest.mark.asyncio
async def test_dispersal_commits_session():
    item   = _item(current_stock="5.00")
    batch  = _batch("B001", None, 5.0)
    svc, _ = _make_svc(item, batches=[batch])

    await svc.create_dispersal(BRANCH_ID, _dispersal_request((ITEM_ID, 1)), USER_ID)

    svc._s.commit.assert_awaited_once()
