"""Unit tests for ``app.tasks.po_draft_tasks._draft_reorder_pos_inner`` (P5-05).

The orchestration is small but has two important properties:

1. **One branch's failure does not break the whole sweep.** The loop
   catches per-branch exceptions and continues. Pinned because a
   regression here would mean a single bad branch row silently kills
   all reorder drafts platform-wide.

2. **Notifications fire only when DRAFTs were created.** Manager spam
   on a clean day undermines trust in the alert.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.services.po_draft_service import BranchSummary, DraftedPO


# ── Helpers ─────────────────────────────────────────────────────────────────

def _summary(*, drafted: int = 0, skipped: int = 0, items: int = 0) -> BranchSummary:
    return BranchSummary(
        branch_id       = uuid4(),
        branch_name     = "Test Branch",
        items_below_par = items,
        pos_drafted     = drafted,
        pos_skipped     = skipped,
        drafts          = [
            DraftedPO(
                po_id=uuid4(), po_number=f"PO-0000{i}",
                supplier=f"Supplier {i}", item_count=2,
                total_value=__import__("decimal").Decimal("1000"),
            )
            for i in range(drafted)
        ],
    )


# ── 1. Per-branch error isolation ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_one_branch_error_does_not_stop_the_sweep():
    """Three branches; the middle one raises. The other two still process."""
    from app.tasks.po_draft_tasks import _draft_reorder_pos_inner

    branch_ids = [uuid4(), uuid4(), uuid4()]

    async def fake_branch_query():
        # Stand-in for the 'SELECT branches' call.
        return branch_ids

    # The middle branch raises; the other two return a clean summary.
    process_results = {
        branch_ids[0]: _summary(drafted=1, items=2),
        branch_ids[1]: RuntimeError("DB blew up on this branch"),
        branch_ids[2]: _summary(drafted=2, items=4),
    }

    async def fake_process(bid):
        result = process_results[bid]
        if isinstance(result, Exception):
            raise result
        return result

    with patch(
        "app.tasks.po_draft_tasks._process_one_branch", new=AsyncMock(side_effect=fake_process),
    ), patch(
        "app.tasks.po_draft_tasks._notify_branch_manager", new=AsyncMock(),
    ), patch(
        "app.core.database.AsyncSessionLocal",
    ) as mock_session_factory:
        # Build a session-factory mock that returns branch_ids on the
        # SELECT.
        mock_session = MagicMock()
        mock_result  = MagicMock()
        mock_result.all.return_value = [(bid,) for bid in branch_ids]
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session_factory.return_value.__aenter__.return_value = mock_session
        mock_session_factory.return_value.__aexit__.return_value  = False

        result = await _draft_reorder_pos_inner()

    assert result["branches"]    == 3
    assert result["pos_drafted"] == 3      # 1 + (skipped) + 2
    assert result["failures"]    == 1      # the middle one


# ── 2. Notifications only on non-zero drafts ───────────────────────────────

@pytest.mark.asyncio
async def test_no_notification_when_branch_drafted_zero():
    """A clean branch produces no DRAFTs → no manager email. Avoids
    'today the system did nothing' spam."""
    from app.tasks.po_draft_tasks import _draft_reorder_pos_inner

    branch_id = uuid4()
    clean_summary = _summary(drafted=0, items=0)

    notify = AsyncMock()
    with patch(
        "app.tasks.po_draft_tasks._process_one_branch",
        new=AsyncMock(return_value=clean_summary),
    ), patch(
        "app.tasks.po_draft_tasks._notify_branch_manager", new=notify,
    ), patch(
        "app.core.database.AsyncSessionLocal",
    ) as mock_session_factory:
        mock_session = MagicMock()
        mock_result  = MagicMock()
        mock_result.all.return_value = [(branch_id,)]
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session_factory.return_value.__aenter__.return_value = mock_session
        mock_session_factory.return_value.__aexit__.return_value  = False

        result = await _draft_reorder_pos_inner()

    notify.assert_not_called()
    assert result["notifications_sent"] == 0


@pytest.mark.asyncio
async def test_notification_fires_when_drafts_created():
    from app.tasks.po_draft_tasks import _draft_reorder_pos_inner

    branch_id = uuid4()
    summary   = _summary(drafted=2, items=5)

    notify = AsyncMock()
    with patch(
        "app.tasks.po_draft_tasks._process_one_branch",
        new=AsyncMock(return_value=summary),
    ), patch(
        "app.tasks.po_draft_tasks._notify_branch_manager", new=notify,
    ), patch(
        "app.core.database.AsyncSessionLocal",
    ) as mock_session_factory:
        mock_session = MagicMock()
        mock_result  = MagicMock()
        mock_result.all.return_value = [(branch_id,)]
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session_factory.return_value.__aenter__.return_value = mock_session
        mock_session_factory.return_value.__aexit__.return_value  = False

        result = await _draft_reorder_pos_inner()

    notify.assert_awaited_once()
    assert result["notifications_sent"] == 1
    assert result["pos_drafted"] == 2


# ── 3. Notification failure does not abort the sweep ───────────────────────

@pytest.mark.asyncio
async def test_notification_failure_does_not_unwind_the_drafts():
    """If the manager email send fails, the DRAFT POs should still be
    persisted — manager finds them in the queue manually next morning.

    Pinned because a regression here would silently roll back already-
    saved drafts every time the comms layer hiccups.
    """
    from app.tasks.po_draft_tasks import _draft_reorder_pos_inner

    branch_id = uuid4()
    summary   = _summary(drafted=1, items=2)

    notify = AsyncMock(side_effect=RuntimeError("SMTP down"))
    with patch(
        "app.tasks.po_draft_tasks._process_one_branch",
        new=AsyncMock(return_value=summary),
    ), patch(
        "app.tasks.po_draft_tasks._notify_branch_manager", new=notify,
    ), patch(
        "app.core.database.AsyncSessionLocal",
    ) as mock_session_factory:
        mock_session = MagicMock()
        mock_result  = MagicMock()
        mock_result.all.return_value = [(branch_id,)]
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session_factory.return_value.__aenter__.return_value = mock_session
        mock_session_factory.return_value.__aexit__.return_value  = False

        result = await _draft_reorder_pos_inner()

    # Notification was attempted but failed.
    notify.assert_awaited_once()
    # Drafts still counted as created — the per-branch transaction
    # already committed before the notify step.
    assert result["pos_drafted"] == 1
    # And no failure recorded — failure isolation is per-branch
    # for the *processing*, not for the notification.
    assert result["failures"] == 0
    assert result["notifications_sent"] == 0   # didn't actually go out
