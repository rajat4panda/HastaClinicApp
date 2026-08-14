"""Automation engine event handlers (P5-01).

Bridges domain events into the existing rule engine. The legacy
``evaluate_rules_for_branch`` (5-minute Beat sweep) stays in place as
a safety net during rollout; this module makes the same engine react
within ~2 seconds of the source event.

How the bridge works
--------------------
The legacy engine groups rules by ``trigger_event`` (a string column on
``automation_rules``: ``APPOINTMENT_NO_SHOW``, ``APPOINTMENT_COMPLETED``,
etc.). Domain events use a finer naming convention
(``appointment.no_show``, ``appointment.completed``). The mapping is
explicit (``EVENT_TO_TRIGGER`` below) so adding a new domain event
without a corresponding trigger is a compile-time visible change.

When a mapped event arrives, this handler:

1. Loads only the rules whose ``trigger_event`` matches.
2. Builds a single trigger context from the event payload (instead of
   the legacy fetcher which re-queries the DB for the last 10 min).
3. Re-uses the legacy engine's condition evaluator, cooldown check,
   action executor, and execution log. Every protective check the legacy
   path ran still runs — we just changed the *source* of the context.

Dedup with the legacy sweep
---------------------------
The legacy sweep keys the cooldown on ``rule_id:patient_id``. If the
event-driven path fires first (typical), the legacy sweep finds the
cooldown row and skips. If the legacy sweep wins a race, the event-driven
path skips for the same reason. Either way the rule fires exactly once
per (rule, patient) inside the cooldown window.
"""
from __future__ import annotations

import logging
from typing import Awaitable, Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.automation import AutomationRule, RuleExecution
from app.events.types import EventName

logger = logging.getLogger(__name__)


# Map domain events → legacy trigger names. Only events that drive a
# rule appear here. Events with no automation consumer (e.g.
# ``appointment.checked_in``) simply have no entry; the dispatcher
# delivers them, this handler ignores them.
EVENT_TO_TRIGGER: dict[str, str] = {
    EventName.APPOINTMENT_NO_SHOW.value:      "APPOINTMENT_NO_SHOW",
    EventName.APPOINTMENT_COMPLETED.value:    "APPOINTMENT_COMPLETED",
    EventName.PACKAGE_80_USED.value:          "PACKAGE_EXPIRING",
    EventName.STOCK_BELOW_PAR.value:          "LOW_STOCK",
    EventName.BATCH_EXPIRING_SOON.value:      "LOW_STOCK",
}


def _envelope_to_context(envelope: dict) -> dict:
    """Translate an event envelope into the legacy engine's context shape.

    The legacy engine expects keys like ``patient_name``, ``patient_phone``,
    ``branch_id`` — the dotted-path condition evaluator reads from this
    flat dict via ``_get_nested``. We forward whatever we have; the
    payload itself is also embedded under ``"event_payload"`` for new
    rules that want to opt into the richer shape.
    """
    payload = envelope.get("payload") or {}
    return {
        "patient_id":     payload.get("patient_id"),
        "patient_name":   payload.get("patient_name", "Patient"),
        "patient_phone":  payload.get("patient_phone"),
        "patient_email":  payload.get("patient_email"),
        "clinic_name":    payload.get("clinic_name", "HASTA Clinic"),
        "branch_id":      envelope.get("branch_id"),
        "amount":         payload.get("amount"),
        "date":           payload.get("date"),
        "package_name":   payload.get("package_name"),
        "doctor_name":    payload.get("doctor_name"),
        "event_payload":  payload,
        "event_name":     envelope.get("event_name"),
        "entity_id":      envelope.get("entity_id"),
    }


async def handle_event(envelope: dict, session_factory: Callable) -> None:
    """Top-level dispatcher entry. Registered against every mapped event."""
    event_name = envelope.get("event_name")
    trigger    = EVENT_TO_TRIGGER.get(event_name)
    if trigger is None:
        return  # Not an automation-driving event.

    branch_id = envelope.get("branch_id")
    if not branch_id:
        logger.warning(
            "Skipping event %s with no branch_id (event_id=%s)",
            event_name, envelope.get("event_id"),
        )
        return

    # Lazy imports — these pull in Redis + the legacy engine, which we
    # do not want to import at module load (test isolation).
    from uuid import UUID as _UUID
    from app.core.redis_client import get_redis
    from app.automation.engine import (
        _passes_conditions,
        _execute_action,
        _COOLDOWN_PREFIX,
    )

    redis     = await get_redis()
    branch_uuid = _UUID(branch_id)

    async with session_factory() as session:
        rules = await _load_rules_for_trigger(session, branch_uuid, trigger)
        if not rules:
            return

        ctx = _envelope_to_context(envelope)

        for rule in rules:
            await _evaluate_one(
                session    = session,
                rule       = rule,
                ctx        = ctx,
                redis      = redis,
            )

        await session.commit()


async def _load_rules_for_trigger(
    session:   AsyncSession,
    branch_id,
    trigger:   str,
) -> list[AutomationRule]:
    result = await session.execute(
        select(AutomationRule).where(
            AutomationRule.branch_id == branch_id,
            AutomationRule.trigger_event == trigger,
            AutomationRule.is_active.is_(True),
        )
    )
    return list(result.scalars().all())


async def _evaluate_one(
    *,
    session:    AsyncSession,
    rule:       AutomationRule,
    ctx:        dict,
    redis,
) -> None:
    """Evaluate a single rule against an event context.

    Mirrors the per-rule branch of the legacy ``evaluate_rules_for_branch``
    so the protective checks (conditions, cooldown, execution log,
    counter increments) stay byte-identical.
    """
    import datetime as _dt
    from app.automation.engine import (
        _passes_conditions, _execute_action, _COOLDOWN_PREFIX,
    )

    conditions = rule.conditions if isinstance(rule.conditions, list) else []
    if not _passes_conditions(ctx, conditions):
        return

    patient_id = ctx.get("patient_id")
    if patient_id and rule.cooldown_hours and rule.cooldown_hours > 0:
        cooldown_key = f"{_COOLDOWN_PREFIX}:{rule.id}:{patient_id}"
        if await redis.exists(cooldown_key):
            return

    ctx["rule_name"] = rule.name

    action_result = await _execute_action(rule, ctx, session)
    success       = bool(action_result.get("success"))
    status        = "SUCCESS" if success else "FAILED"

    log = RuleExecution(
        rule_id       = rule.id,
        branch_id     = rule.branch_id,
        patient_id    = (
            __import__("uuid").UUID(patient_id) if patient_id else None
        ),
        trigger_data  = {
            k: v for k, v in ctx.items()
            if not callable(v) and isinstance(v, (str, int, float, bool, type(None), dict, list))
        },
        action_result = action_result,
        status        = status,
        error         = action_result.get("error"),
    )
    session.add(log)

    if success and patient_id and rule.cooldown_hours and rule.cooldown_hours > 0:
        cooldown_key = f"{_COOLDOWN_PREFIX}:{rule.id}:{patient_id}"
        await redis.set(cooldown_key, "1", ex=rule.cooldown_hours * 3600)

    rule.execution_count  = (rule.execution_count or 0) + 1
    rule.last_executed_at = _dt.datetime.utcnow()


def register(dispatcher) -> None:
    """Subscribe ``handle_event`` to every event in EVENT_TO_TRIGGER.

    Called by the worker on startup. Splitting registration out from
    handler definition lets tests construct a dispatcher with a different
    handler set.

    Also registers sibling event-driven modules that hook the same
    events from a different angle:
      - treatment_completed (P5-04 aftercare scheduling)
      - package_upsell      (P5-04 upsell on 80% used)
      - no_show_fee         (P5-04 no-show fee on cancellation)
      - referral_completion (S9-11 wallet credit on referee's appt complete)
    """
    for event_name in EVENT_TO_TRIGGER.keys():
        # Locate the EventName enum member for this string. The enum
        # values are the wire form, so ``EventName(event_name)`` lookup
        # works.
        try:
            ev = EventName(event_name)
        except ValueError:
            logger.error("EVENT_TO_TRIGGER references unknown EventName %r", event_name)
            continue
        dispatcher.subscribe(ev, handle_event)

    # ── Sibling subscribers ─────────────────────────────────────────────
    from app.automation import (
        treatment_completed as _treatment_completed,
        package_upsell as _package_upsell,
        no_show_fee as _no_show_fee,
        referral_completion as _referral_completion,    # S9-11
        progress_alerts as _progress_alerts,            # S11
        lead_hot as _lead_hot,                          # S12
        incentives as _incentives,                      # S14
        recommendations_conversion as _recs_conversion, # S15
        recommendations_whatsapp as _recs_whatsapp,     # S15.7
        campaign_enroller as _campaign_enroller,        # S16
        campaign_conversion as _campaign_conversion,    # S16
    )
    _treatment_completed.register(dispatcher)
    _package_upsell.register(dispatcher)
    _no_show_fee.register(dispatcher)
    _referral_completion.register(dispatcher)
    _progress_alerts.register(dispatcher)               # S11
    _lead_hot.register(dispatcher)                      # S12
    _incentives.register(dispatcher)                    # S14
    _recs_conversion.register(dispatcher)               # S15
    _recs_whatsapp.register(dispatcher)                 # S15.7
    _campaign_enroller.register(dispatcher)             # S16
    _campaign_conversion.register(dispatcher)           # S16
