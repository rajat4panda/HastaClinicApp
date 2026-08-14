"""Unit tests for ``NoShowFeeService.resolve_forfeit_pct`` (P5-03).

The resolution order is documented in the service's module docstring
and surfaces in the ``policy_source`` column for audit. These tests
pin the order explicitly so a refactor that swaps the priorities
breaks the test instead of silently drifting historical data.

Order: OVERRIDE > BRANCH > BUILTIN.
"""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.db.models.appointment_deposit_forfeiture import ForfeiturePolicySource
from app.services.no_show_fee_service import (
    BUILTIN_FORFEIT_PCT,
    NoShowFeeService,
)


def _service() -> NoShowFeeService:
    return NoShowFeeService(session=MagicMock())


def _branch(pct: Decimal | None) -> SimpleNamespace:
    """Build a minimal branch double with deposit_forfeiture_pct set."""
    return SimpleNamespace(
        id="00000000-0000-0000-0000-000000000001",
        deposit_forfeiture_pct=pct,
    )


# ── OVERRIDE wins over everything ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_override_takes_precedence_over_branch():
    svc = _service()
    branch = _branch(Decimal("75"))
    pct, source = await svc.resolve_forfeit_pct(branch, override=Decimal("25"))
    assert pct    == Decimal("25")
    assert source == ForfeiturePolicySource.OVERRIDE


@pytest.mark.asyncio
async def test_override_takes_precedence_over_builtin():
    svc = _service()
    branch = _branch(None)        # no branch policy
    pct, source = await svc.resolve_forfeit_pct(branch, override=Decimal("80"))
    assert pct    == Decimal("80")
    assert source == ForfeiturePolicySource.OVERRIDE


# ── BRANCH used when no override ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_branch_policy_used_when_no_override():
    svc = _service()
    branch = _branch(Decimal("60.00"))
    pct, source = await svc.resolve_forfeit_pct(branch)
    assert pct    == Decimal("60.00")
    assert source == ForfeiturePolicySource.BRANCH


@pytest.mark.asyncio
async def test_branch_zero_pct_is_a_real_policy():
    """0% is a valid branch policy — "we never forfeit deposits". Don't
    treat NULL and 0 the same; 0 is a deliberate operator choice that
    should beat the 50% built-in default."""
    svc = _service()
    branch = _branch(Decimal("0"))
    pct, source = await svc.resolve_forfeit_pct(branch)
    assert pct    == Decimal("0")
    assert source == ForfeiturePolicySource.BRANCH


# ── BUILTIN fallback ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_builtin_used_when_branch_pct_is_none():
    svc = _service()
    branch = _branch(None)
    pct, source = await svc.resolve_forfeit_pct(branch)
    assert pct    == BUILTIN_FORFEIT_PCT
    assert source == ForfeiturePolicySource.BUILTIN


@pytest.mark.asyncio
async def test_builtin_used_when_branch_lacks_field_entirely():
    """Defensive: an old Branch row from before the migration would
    not have ``deposit_forfeiture_pct`` at all. The service must fall
    back gracefully rather than crash with AttributeError."""
    svc = _service()
    branch = SimpleNamespace(id="x")    # no deposit_forfeiture_pct attribute
    pct, source = await svc.resolve_forfeit_pct(branch)
    assert pct    == BUILTIN_FORFEIT_PCT
    assert source == ForfeiturePolicySource.BUILTIN


# ── Override validation ────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [Decimal("-1"), Decimal("101")])
async def test_override_out_of_range_raises(bad):
    svc = _service()
    with pytest.raises(ValueError):
        await svc.resolve_forfeit_pct(_branch(None), override=bad)
