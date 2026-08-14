"""Unit tests for treatment-kit consumable deduction — S19 (P5-04b).

Covers TreatmentCompletedService.deduct_consumables decision logic with all DB
and inventory calls mocked (no real DB), mirroring test_inventory_fefo.py.

Cases:
  1. No service_id            → no deduction, returns False.
  2. Existing AUTO_KIT dispersal (idempotency) → no new deduction, returns True.
  3. Service has no kit        → no deduction, returns False.
  4. Kit present              → disperse_kit called with the kit line items,
                                 returns True.
"""
from __future__ import annotations

import sys
import types
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.services.treatment_completed_service import TreatmentCompletedService

APPT_ID    = uuid4()
SERVICE_ID = uuid4()
BRANCH_ID  = uuid4()
ITEM_A     = uuid4()
ITEM_B     = uuid4()


def _make_inventory_stub():
    """A fake `app.inventory.service` module exposing an InventoryService whose
    disperse_kit is an AsyncMock — lets us assert the call without importing the
    real module (which pulls FastAPI)."""
    mod = types.ModuleType("app.inventory.service")
    disperse = AsyncMock(return_value={"dispersal_id": uuid4(), "dispersed": [], "shortfalls": []})

    class _FakeInventoryService:
        last_disperse = disperse

        def __init__(self, _session):
            self._session = _session

        def disperse_kit(self, **kwargs):
            return disperse(**kwargs)

    mod.InventoryService = _FakeInventoryService
    return mod, disperse


def _appt(service_id):
    return SimpleNamespace(id=APPT_ID, service_id=service_id, branch_id=BRANCH_ID)


def _session(*, existing=None, kit=()):
    """Mock AsyncSession: scalar() → idempotency probe, scalars().all() → kit."""
    s = MagicMock()
    s.scalar = AsyncMock(return_value=existing)
    scalars_result = MagicMock()
    scalars_result.all = MagicMock(return_value=list(kit))
    s.scalars = AsyncMock(return_value=scalars_result)
    return s


def _kit_row(item_id, qty):
    return SimpleNamespace(inventory_item_id=item_id, quantity=Decimal(str(qty)))


@pytest.mark.asyncio
async def test_no_service_id_skips():
    svc = TreatmentCompletedService(_session())
    result = await svc.deduct_consumables(_appt(None))
    assert result is False


@pytest.mark.asyncio
async def test_idempotent_when_auto_kit_exists():
    session = _session(existing=uuid4())  # an AUTO_KIT dispersal already exists
    svc = TreatmentCompletedService(session)
    stub, disperse = _make_inventory_stub()
    with patch.dict(sys.modules, {"app.inventory.service": stub}):
        result = await svc.deduct_consumables(_appt(SERVICE_ID))
    assert result is True
    disperse.assert_not_awaited()  # never deducts again


@pytest.mark.asyncio
async def test_empty_kit_skips():
    session = _session(existing=None, kit=())
    svc = TreatmentCompletedService(session)
    stub, disperse = _make_inventory_stub()
    with patch.dict(sys.modules, {"app.inventory.service": stub}):
        result = await svc.deduct_consumables(_appt(SERVICE_ID))
    assert result is False
    disperse.assert_not_awaited()


@pytest.mark.asyncio
async def test_kit_present_deducts():
    session = _session(existing=None, kit=(_kit_row(ITEM_A, 1), _kit_row(ITEM_B, "2.5")))
    svc = TreatmentCompletedService(session)
    stub, disperse = _make_inventory_stub()
    with patch.dict(sys.modules, {"app.inventory.service": stub}):
        result = await svc.deduct_consumables(_appt(SERVICE_ID))

    assert result is True
    disperse.assert_awaited_once()
    kwargs = disperse.await_args.kwargs
    assert kwargs["branch_id"] == BRANCH_ID
    assert kwargs["appointment_id"] == APPT_ID
    assert kwargs["line_items"] == [(ITEM_A, Decimal("1")), (ITEM_B, Decimal("2.5"))]
    assert kwargs["dispersed_by_id"] is None
