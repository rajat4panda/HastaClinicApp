"""
S17-A wiring regression guard.

History lesson (S10-09): code that registers correctly in isolation but
is never CALLED from the orchestrating path can go undetected for
sprints. The allocation engine has exactly that shape — a perfectly
unit-tested AllocationService.auto_assign_lead that would silently do
nothing if a refactor of LeadService.create_lead dropped the call.

These tests pin two contracts:

  1. LeadService.create_lead invokes AllocationService.auto_assign_lead
     for a fresh lead created WITHOUT an explicit owner.
  2. It does NOT invoke it when an explicit owner_id was passed
     (manual assignment outranks rules).

We patch AllocationService at the import site used inside create_lead
and drive create_lead with a mock AsyncSession. The mock replicates the
SQLAlchemy autoflush contract the codebase standardised on after the
S15 fixture bug: server-defaulted fields (id) are populated in add(),
not flush(), because the service reads lead.id immediately after
staging it.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.services.lead_service import LeadService


def _mock_db() -> MagicMock:
    db = MagicMock()

    def _add(obj) -> None:
        # Populate server-defaulted PK at add() time (autoflush contract).
        if getattr(obj, "id", None) is None:
            obj.id = uuid4()

    db.add = MagicMock(side_effect=_add)
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    # _find_by_phone path → no duplicate.
    exec_result = MagicMock()
    exec_result.scalars.return_value.first.return_value = None
    exec_result.scalar_one_or_none.return_value = None
    db.execute = AsyncMock(return_value=exec_result)
    return db


@pytest.mark.asyncio
async def test_create_lead_without_owner_invokes_auto_assign():
    db = _mock_db()
    svc = LeadService(db)
    svc._rescore = AsyncMock()           # scoring has its own tests
    svc._find_by_phone = AsyncMock(return_value=None)

    with patch("app.services.allocation_service.AllocationService") as MockAlloc:
        instance = MockAlloc.return_value
        instance.auto_assign_lead = AsyncMock(return_value=None)

        lead, created = await svc.create_lead(
            full_name="Wiring Test",
            phone="+919999900001",
            actor_user_id=None,
        )

    assert created is True
    instance.auto_assign_lead.assert_awaited_once()
    # The exact lead object staged must be the one handed to the engine.
    assert instance.auto_assign_lead.await_args.args[0] is lead


@pytest.mark.asyncio
async def test_create_lead_with_explicit_owner_skips_auto_assign():
    db = _mock_db()
    svc = LeadService(db)
    svc._rescore = AsyncMock()
    svc._find_by_phone = AsyncMock(return_value=None)

    with patch("app.services.allocation_service.AllocationService") as MockAlloc:
        instance = MockAlloc.return_value
        instance.auto_assign_lead = AsyncMock(return_value=None)

        await svc.create_lead(
            full_name="Manual Owner",
            phone="+919999900002",
            owner_id=uuid4(),
            actor_user_id=uuid4(),
        )

    instance.auto_assign_lead.assert_not_awaited()
