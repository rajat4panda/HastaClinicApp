"""
app/tasks/automation_tasks.py — Step 13

Celery task: evaluate_automation_rules
  Runs every 5 minutes via beat schedule.
  Loads all branches, evaluates active rules for each branch.
"""
from __future__ import annotations

import asyncio
import logging

from app.worker import celery_app

logger = logging.getLogger(__name__)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(
    name="app.tasks.automation_tasks.evaluate_automation_rules",
    bind=True,
    max_retries=2,
    default_retry_delay=30,
)
def evaluate_automation_rules(self):
    """
    Periodic task: evaluates every active automation rule across all branches.
    Runs every 5 minutes. The engine uses a 10-minute lookback window for
    event-based triggers so no events are missed between runs.
    """
    return _run_async(_evaluate_all_branches())


async def _evaluate_all_branches():
    from sqlalchemy import select
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.core.redis_client import get_redis
    from app.db.models.branch import Branch
    from app.automation.engine import evaluate_rules_for_branch

    redis   = await get_redis()
    results = {}

    async with async_session_factory() as session:
        branch_result = await session.execute(select(Branch))
        branches      = branch_result.scalars().all()

    for branch in branches:
        try:
            async with async_session_factory() as session:
                counts = await evaluate_rules_for_branch(
                    session=session,
                    branch_id=branch.id,
                    redis=redis,
                    window_minutes=10,
                )
                results[str(branch.id)] = counts
                logger.info("Branch %s (%s): %s", branch.id, branch.name, counts)
        except Exception:
            logger.exception("Failed to evaluate rules for branch %s", branch.id)
            results[str(branch.id)] = {"error": "exception"}

    total_fired = sum(v.get("fired", 0) for v in results.values() if isinstance(v, dict))
    logger.info("evaluate_automation_rules complete: %d rules fired", total_fired)
    return results
