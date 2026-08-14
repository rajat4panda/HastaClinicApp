"""
Unit tests for inventory negative-stock rejection — P1-10.

Fixture note — the server-defaults gotcha
──────────────────────────────────────────────────────────────────────
Two fields that Postgres populates at insert time in production must be
populated by the mock before the service reads them:

    1. StockDispersalItem.id      — Integer autoincrement PK
    2. StockDispersal.id          — UUID PK (gen_random_uuid())
    3. StockDispersal.created_at  — TimestampMixin server_default=func.now()
    4. StockDispersal.updated_at  — TimestampMixin server_default=func.now()

The service ``create_dispersal`` path reads all four without an explicit
flush() between add() and read, so autoflush normally fills them in.
Our AsyncMock session has no autoflush — we simulate the end state in
``_assign_server_defaults``, which runs synchronously when add() is
called. That's the earliest honest place, since flush() is only called
once (after the parent StockDispersal is staged) and never again.

The helper detects timestamp fields by attribute presence, not by
isinstance, so any future model that mixes in TimestampMixin gets
handled without updating this file.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.db.models.inventory import StockDispersal, StockDispersalItem
from app.inventory.schemas import DispersalCreate, DispersalItemRequest
from app.inventory.service import InventoryService


def _item(current_stock: str, name: str = "Botox 50U", unit: str = "vial"):
    m = MagicMock()
    m.id = uuid4()
    m.name = name
    m.unit = unit
    m.current_stock = Decimal(current_stock)
    m.unit_cost = Decimal("12500.00")
    return m


def _dispersal_payload(item_id, quantity="1"):
    return DispersalCreate(
        dispersal_date=datetime.date(2026, 5, 10),
        appointment_id=None,
        notes="test",
        items=[DispersalItemRequest(inventory_item_id=item_id, quantity=Decimal(quantity))],
    )


def _make_session_mock() -> AsyncMock:
    """
    AsyncMock session whose ``add()`` assigns all server-defaulted fields
    synchronously — id (UUID or int) plus created_at/updated_at for any
    TimestampMixin model.
    """
    session = AsyncMock()
    _counter = {"n": 0}

    def _assign_server_defaults(obj):
        now = datetime.datetime.now(datetime.timezone.utc)

        # --- Primary keys ---
        if getattr(obj, "id", None) is None:
            if isinstance(obj, StockDispersal):
                obj.id = uuid4()
            elif isinstance(obj, StockDispersalItem):
                _counter["n"] += 1
                obj.id = _counter["n"]

        # --- Timestamp defaults (TimestampMixin) ---
        # Detect by attribute presence so any future model using the
        # same mixin is handled without touching this fixture.
        for ts_field in ("created_at", "updated_at"):
            if hasattr(obj, ts_field) and getattr(obj, ts_field) is None:
                setattr(obj, ts_field, now)

    session.add = MagicMock(side_effect=_assign_server_defaults)
    session.flush = AsyncMock()  # no-op; defaults set in add()
    return session


@pytest.fixture
def svc() -> InventoryService:
    session = _make_session_mock()
    service = InventoryService(session=session)
    service._repo = AsyncMock()
    # Default: no FEFO batches → service falls into the plain-deduction
    # branch. Tests that want FEFO behaviour can override per-call.
    service._repo.get_fefo_batches.return_value = []
    return service


@pytest.mark.asyncio
async def test_dispersal_below_stock_succeeds(svc):
    item = _item("5")
    svc._repo.get_item_for_update.return_value = item

    payload = _dispersal_payload(item.id, quantity="2")
    resp = await svc.create_dispersal(branch_id=uuid4(), data=payload, user_id=uuid4())

    assert item.current_stock == Decimal("3")
    svc._repo.save_item.assert_awaited()
    svc._repo.append_movement.assert_awaited()
    assert len(resp.items) == 1
    assert resp.items[0].quantity == Decimal("2")


@pytest.mark.asyncio
async def test_dispersal_exactly_matching_stock_is_allowed(svc):
    """Equality passes; the check is ``current < qty`` (strict less-than)."""
    item = _item("5")
    svc._repo.get_item_for_update.return_value = item

    payload = _dispersal_payload(item.id, quantity="5")
    await svc.create_dispersal(branch_id=uuid4(), data=payload, user_id=uuid4())
    assert item.current_stock == Decimal("0")


@pytest.mark.asyncio
async def test_dispersal_above_stock_is_rejected_409(svc):
    item = _item("2", name="Hyaluronic Acid 1ml")
    svc._repo.get_item_for_update.return_value = item
    original = item.current_stock

    payload = _dispersal_payload(item.id, quantity="5")

    with pytest.raises(HTTPException) as exc:
        await svc.create_dispersal(branch_id=uuid4(), data=payload, user_id=uuid4())

    assert exc.value.status_code == 409
    detail = str(exc.value.detail)
    assert "insufficient" in detail.lower()
    assert "hyaluronic acid 1ml" in detail.lower()
    assert item.current_stock == original
    svc._repo.append_movement.assert_not_awaited()
    svc._repo.save_item.assert_not_awaited()


@pytest.mark.asyncio
async def test_dispersal_with_missing_item_404s(svc):
    svc._repo.get_item_for_update.return_value = None
    payload = _dispersal_payload(uuid4(), quantity="1")
    with pytest.raises(HTTPException) as exc:
        await svc.create_dispersal(branch_id=uuid4(), data=payload, user_id=uuid4())
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_multiline_dispersal_rolls_back_on_insufficient_stock(svc):
    ok_item  = _item("100", name="Saline 100ml")
    bad_item = _item("1",   name="Botox 50U")

    async def _get_item_side_effect(item_id, branch_id):
        return ok_item if item_id == ok_item.id else bad_item
    svc._repo.get_item_for_update.side_effect = _get_item_side_effect

    payload = DispersalCreate(
        dispersal_date=datetime.date(2026, 5, 10),
        items=[
            DispersalItemRequest(inventory_item_id=ok_item.id,  quantity=Decimal("10")),
            DispersalItemRequest(inventory_item_id=bad_item.id, quantity=Decimal("5")),
        ],
    )

    with pytest.raises(HTTPException) as exc:
        await svc.create_dispersal(branch_id=uuid4(), data=payload, user_id=uuid4())

    assert exc.value.status_code == 409
    svc._s.commit.assert_not_awaited()
