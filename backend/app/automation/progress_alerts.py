"""Progress alert event handler (S11-01).

Subscribes to ``EventName.PROGRESS_ALERT_RAISED`` (published by the
ProgressService when a candidate alert is first persisted as OPEN — see
``services/progress_service.py`` ``persist_alerts``).

The handler bridges progress alerts into the existing rule engine so a
clinic can configure WhatsApp / SMS messages off them the same way it
already does for ``APPOINTMENT_NO_SHOW`` and ``PACKAGE_80_USED``.

Why bridge instead of doing it inline
-------------------------------------
The clinic configures messaging per branch + alert type. Hard-coding
"on PLATEAU, send WhatsApp" inside the service would force a code
change every time the clinic wants to switch off plateau alerts for
the bridal package or change the message for a senior-citizen segment.
The rule engine already solves this — we just need to feed it the new
event.

Trigger string convention
-------------------------
The legacy engine matches on a string ``trigger_event``. We register
two flavours:

  PROGRESS_ALERT      — catches any progress alert; lets the clinic
                        configure a single "any concerning trend"
                        message.

  PROGRESS_PLATEAU,
  PROGRESS_NO_CHANGE,
  PROGRESS_RAPID_LOSS,
  PROGRESS_ADHERENCE_LOW,
  PROGRESS_GOAL_ACHIEVED
                      — catch the specific subtype, for messaging
                        copy that differs by reason.

The handler dispatches BOTH the generic and the specific trigger so
the clinic doesn't have to choose. Cooldown still applies per
(rule, patient).

Cooldown
--------
Inherited from the legacy engine: the trigger row's ``cooldown_hours``
controls how often the same rule can fire for the same patient. Default
72h prevents a noisy stream of "you're stuck!" messages when a patient
is genuinely working through a plateau.
"""
from __future__ import annotations

import logging
from typing import Callable

from app.events.types import EventName

logger = logging.getLogger(__name__)


# Map alert_type → specific trigger string.
ALERT_TYPE_TO_TRIGGER: dict[str, str] = {
    "PLATEAU":       "PROGRESS_PLATEAU",
    "NO_CHANGE":     "PROGRESS_NO_CHANGE",
    "RAPID_LOSS":    "PROGRESS_RAPID_LOSS",
    "ADHERENCE_LOW": "PROGRESS_ADHERENCE_LOW",
    "GOAL_ACHIEVED": "PROGRESS_GOAL_ACHIEVED",
}


async def handle_progress_alert(envelope: dict, session_factory: Callable) -> None:
    """Top-level handler. Dispatches the alert into the rule engine.

    Any exception is caught by the dispatcher; the event is still marked
    consumed (delivery succeeded — see P5-01 design notes).
    """
    payload    = envelope.get("payload") or {}
    branch_id  = envelope.get("branch_id") or payload.get("branch_id")
    if not branch_id:
        logger.warning(
            "Skipping progress alert event with no branch_id (event_id=%s)",
            envelope.get("event_id"),
        )
        return

    alert_type = payload.get("alert_type")
    specific_trigger = ALERT_TYPE_TO_TRIGGER.get(alert_type or "")

    # Build the context once; pass through to both trigger evaluations.
    # Lazy imports for the same test-isolation reason as event_handlers.py.
    from uuid import UUID as _UUID
    from sqlalchemy import select
    from app.automation.engine import _passes_conditions, _execute_action, _COOLDOWN_PREFIX
    from app.core.redis_client import get_redis
    from app.db.models.automation import AutomationRule, RuleExecution

    redis = await get_redis()
    branch_uuid = _UUID(branch_id) if isinstance(branch_id, str) else branch_id

    ctx = {
        "patient_id":   payload.get("patient_id"),
        "branch_id":    branch_id,
        "alert_type":   alert_type,
        "alert_id":     payload.get("alert_id"),
        "window_start": payload.get("window_start"),
        "window_end":   payload.get("window_end"),
        "detail":       payload.get("detail") or {},
        "event_payload": payload,
        "event_name":    envelope.get("event_name"),
        "entity_id":     envelope.get("entity_id"),
        # Common template variables — the engine renders {{patient_name}}
        # etc., so we forward whatever we have.
        "patient_name":  payload.get("patient_name", "Patient"),
        "clinic_name":   payload.get("clinic_name",  "HASTA Clinic"),
    }

    async with session_factory() as session:
        triggers = ["PROGRESS_ALERT"]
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

            patient_id = ctx.get("patient_id")
            if patient_id and rule.cooldown_hours and rule.cooldown_hours > 0:
                cooldown_key = f"{_COOLDOWN_PREFIX}:{rule.id}:{patient_id}"
                if await redis.exists(cooldown_key):
                    continue

            ctx_for_rule = dict(ctx, rule_name=rule.name)
            action_result = await _execute_action(rule, ctx_for_rule, session)
            success = bool(action_result.get("success"))
            status_str = "SUCCESS" if success else "FAILED"

            session.add(RuleExecution(
                rule_id    = rule.id,
                branch_id  = rule.branch_id,
                patient_id = (_UUID(patient_id) if patient_id else None),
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

            if success and patient_id and rule.cooldown_hours and rule.cooldown_hours > 0:
                cooldown_key = f"{_COOLDOWN_PREFIX}:{rule.id}:{patient_id}"
                await redis.set(cooldown_key, "1", ex=rule.cooldown_hours * 3600)

            rule.execution_count  = (rule.execution_count or 0) + 1
            rule.last_executed_at = _dt.datetime.utcnow()

        await session.commit()


def register(dispatcher) -> None:
    """Subscribe to PROGRESS_ALERT_RAISED.

    Called from ``automation/event_handlers.py``'s sibling-registration
    block. Add the call:

        from app.automation import progress_alerts as _progress_alerts
        _progress_alerts.register(dispatcher)
    """
    dispatcher.subscribe(EventName.PROGRESS_ALERT_RAISED, handle_progress_alert)
