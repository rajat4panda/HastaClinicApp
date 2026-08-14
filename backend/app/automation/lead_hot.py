"""Lead score-bucket event handler (S12-01).

Subscribes to ``EventName.LEAD_SCORE_BUCKET_CROSSED`` (published by
``LeadScoringService.recompute`` when a lead moves UP a bucket — see
``services/lead_scoring_service.py``).

Two trigger strings are fired, mirroring the pattern from S11's
``progress_alerts`` handler:

  LEAD_HEATING_UP                — fires on any upward bucket crossing
                                   (COLD→WARM, WARM→HOT, HOT→VERY_HOT)
  LEAD_BUCKET_<NEW_BUCKET>       — specific destination bucket
                                   (e.g. LEAD_BUCKET_HOT, LEAD_BUCKET_VERY_HOT)

A clinic that wants "tell the SDR whenever a lead first crosses into
HOT" creates a rule on ``LEAD_BUCKET_HOT``. A clinic that wants a
catch-all reactivation message uses ``LEAD_HEATING_UP``.

Cooldown
--------
Per-rule. Recommended default is 24h per (rule, lead) — sending two
"Priya is heating up" Slack pings in the same morning helps no one.
The legacy engine's cooldown logic is inherited unchanged.
"""
from __future__ import annotations

import logging
from typing import Callable

from app.events.types import EventName

logger = logging.getLogger(__name__)


async def handle_lead_score_crossed(envelope: dict, session_factory: Callable) -> None:
    """Dispatch the score-crossed event into the rule engine."""
    payload = envelope.get("payload") or {}
    branch_id = envelope.get("branch_id") or payload.get("branch_id")
    if not branch_id:
        logger.warning(
            "Skipping lead score event with no branch_id (event_id=%s)",
            envelope.get("event_id"),
        )
        return

    new_bucket = payload.get("new_bucket") or ""
    specific_trigger = f"LEAD_BUCKET_{new_bucket}" if new_bucket else None

    # Lazy imports — same pattern as event_handlers.py / progress_alerts.py.
    from uuid import UUID as _UUID
    from sqlalchemy import select
    from app.automation.engine import _passes_conditions, _execute_action, _COOLDOWN_PREFIX
    from app.core.redis_client import get_redis
    from app.db.models.automation import AutomationRule, RuleExecution

    redis = await get_redis()
    branch_uuid = _UUID(branch_id) if isinstance(branch_id, str) else branch_id

    ctx = {
        "lead_id":         payload.get("lead_id"),
        "branch_id":       branch_id,
        "previous_bucket": payload.get("previous_bucket"),
        "new_bucket":      new_bucket,
        "score":           payload.get("score"),
        "factors":         payload.get("factors") or [],
        "event_payload":   payload,
        "event_name":      envelope.get("event_name"),
        "entity_id":       envelope.get("entity_id"),
        # Template variables — fed by the publish call when known.
        "patient_name":    payload.get("patient_name", "Lead"),
        "clinic_name":     payload.get("clinic_name",  "HASTA Clinic"),
    }

    async with session_factory() as session:
        triggers = ["LEAD_HEATING_UP"]
        if specific_trigger:
            triggers.append(specific_trigger)

        stmt = (
            select(AutomationRule)
            .where(
                AutomationRule.branch_id == branch_uuid,
                AutomationRule.trigger_event.in_(triggers),
                AutomationRule.is_active.is_(True),
            )
        )
        rules = list((await session.execute(stmt)).scalars().all())
        if not rules:
            return

        import datetime as _dt
        for rule in rules:
            conditions = rule.conditions if isinstance(rule.conditions, list) else []
            if not _passes_conditions(ctx, conditions):
                continue

            lead_id = ctx.get("lead_id")
            if lead_id and rule.cooldown_hours and rule.cooldown_hours > 0:
                cooldown_key = f"{_COOLDOWN_PREFIX}:{rule.id}:{lead_id}"
                if await redis.exists(cooldown_key):
                    continue

            ctx_for_rule = dict(ctx, rule_name=rule.name)
            action_result = await _execute_action(rule, ctx_for_rule, session)
            success    = bool(action_result.get("success"))
            status_str = "SUCCESS" if success else "FAILED"

            session.add(RuleExecution(
                rule_id    = rule.id,
                branch_id  = rule.branch_id,
                # patient_id on RuleExecution is the foreign-key column for
                # all lead-scoped rules too — we store the lead_id here so
                # the cooldown key matches.
                patient_id = (_UUID(lead_id) if lead_id else None),
                trigger_data = {
                    k: v for k, v in ctx_for_rule.items()
                    if not callable(v) and isinstance(
                        v, (str, int, float, bool, type(None), dict, list)
                    )
                },
                action_result = action_result,
                status        = status_str,
                error         = action_result.get("error"),
            ))

            if success and lead_id and rule.cooldown_hours and rule.cooldown_hours > 0:
                cooldown_key = f"{_COOLDOWN_PREFIX}:{rule.id}:{lead_id}"
                await redis.set(cooldown_key, "1", ex=rule.cooldown_hours * 3600)

            rule.execution_count  = (rule.execution_count or 0) + 1
            rule.last_executed_at = _dt.datetime.utcnow()

        await session.commit()


def register(dispatcher) -> None:
    """Subscribe to LEAD_SCORE_BUCKET_CROSSED.

    Called from ``automation/event_handlers.py``'s sibling-registration
    block, the same way ``progress_alerts.register`` is.
    """
    dispatcher.subscribe(EventName.LEAD_SCORE_BUCKET_CROSSED, handle_lead_score_crossed)
