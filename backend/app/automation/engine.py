"""
app/automation/engine.py — Step 13

The rule evaluation engine.

Architecture:
  1. For each active rule, call the trigger-specific data fetcher to get
     a list of "trigger contexts" (one per relevant entity).
  2. For each context, evaluate the rule's conditions.
  3. Check Redis cooldown — skip if this rule already fired for this patient
     within cooldown_hours.
  4. Execute the action.
  5. Write a RuleExecution log entry.
  6. Update rule.execution_count and rule.last_executed_at.

Template variables supported in message strings:
  {{patient_name}}, {{clinic_name}}, {{date}}, {{time}},
  {{amount}}, {{package_name}}, {{rule_name}}, {{doctor_name}}
"""
from __future__ import annotations

import datetime
import json
import logging
import re
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.automation import AutomationRule, RuleExecution

logger = logging.getLogger(__name__)

# Redis key for cooldown: rule:{rule_id}:patient:{patient_id}
_COOLDOWN_PREFIX = "rule_cooldown"


# ── Template variable substitution ────────────────────────────────────────────

def _render(template: str, ctx: dict[str, Any]) -> str:
    """Replace {{variable}} placeholders with context values."""
    def replacer(m: re.Match) -> str:
        key = m.group(1).strip()
        val = ctx.get(key, m.group(0))
        return str(val)
    return re.sub(r"\{\{(\w+)\}\}", replacer, template)


# ── Condition evaluator ────────────────────────────────────────────────────────

def _get_nested(data: dict, field: str) -> Any:
    """Resolve 'appointment.doctor_id' → data['appointment']['doctor_id']."""
    parts = field.split(".")
    cur   = data
    for part in parts:
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def _evaluate_condition(data: dict, cond: dict) -> bool:
    field = cond.get("field", "")
    op    = cond.get("op", "eq")
    value = cond.get("value")
    actual = _get_nested(data, field)

    try:
        if op == "eq":
            return str(actual) == str(value)
        if op == "neq":
            return str(actual) != str(value)
        if op in ("gt", "gte", "lt", "lte"):
            a, v = float(actual or 0), float(value or 0)
            return {"gt": a > v, "gte": a >= v, "lt": a < v, "lte": a <= v}[op]
        if op == "contains":
            return str(value).lower() in str(actual or "").lower()
        if op == "starts_with":
            return str(actual or "").lower().startswith(str(value).lower())
    except Exception:
        return False
    return True


def _passes_conditions(data: dict, conditions: list[dict]) -> bool:
    """All conditions must pass (AND logic)."""
    return all(_evaluate_condition(data, c) for c in conditions)


# ── Action executors ───────────────────────────────────────────────────────────

async def _execute_action(
    rule:       AutomationRule,
    ctx:        dict[str, Any],
    session:    AsyncSession,
) -> dict[str, Any]:
    """
    Execute the rule's action and return a result dict.
    ctx contains all template variables and raw data.
    """
    action    = rule.action_type
    config    = rule.action_config or {}
    result    = {"action": action, "success": False}

    patient_phone = ctx.get("patient_phone")
    patient_email = ctx.get("patient_email")
    patient_name  = ctx.get("patient_name", "")
    branch_id_str = str(ctx.get("branch_id", ""))

    try:
        from app.comms.service import CommsService
        comms = CommsService()

        if action == "SEND_WHATSAPP":
            msg = _render(config.get("message", ""), ctx)
            r   = await comms.send_whatsapp(patient_phone or "", msg)
            result.update({"success": r.success, "channel": "whatsapp",
                           "message_id": r.message_id, "error": r.error})

        elif action == "SEND_SMS":
            msg = _render(config.get("message", ""), ctx)
            r   = await comms.send_sms(patient_phone or "", msg)
            result.update({"success": r.success, "channel": "sms",
                           "message_id": r.message_id, "error": r.error})

        elif action == "SEND_EMAIL":
            subj = _render(config.get("subject", "HASTA Notification"), ctx)
            body = _render(config.get("message", ""), ctx)
            r    = await comms.send_email(
                patient_email or "", patient_name, subj,
                f"<p>{body.replace(chr(10), '<br>')}</p>",
            )
            result.update({"success": r.success, "channel": "email",
                           "message_id": r.message_id, "error": r.error})

        elif action == "APPLY_NO_SHOW_FEE":
            amount      = float(config.get("amount", 0))
            description = config.get("description", "No-show fee")
            if amount > 0 and ctx.get("patient_id") and ctx.get("branch_id"):
                from app.billing.service import BillingService
                from app.billing.schemas import CreateInvoiceRequest, InvoiceItemRequest
                billing = BillingService(session)
                inv_req = CreateInvoiceRequest(
                    patientId=UUID(str(ctx["patient_id"])),
                    appointmentId=UUID(str(ctx["appointment_id"])) if ctx.get("appointment_id") else None,
                    lineItems=[InvoiceItemRequest(
                        itemType="SERVICE",
                        description=description,
                        quantity=1,
                        unitPrice=amount,
                        discountPct=0,
                        gstPct=float(config.get("gst_pct", 0)),
                    )],
                )
                inv = await billing.create_invoice(UUID(str(ctx["branch_id"])), inv_req)
                result.update({"success": True, "invoice_id": str(inv.invoiceId),
                               "invoice_number": inv.invoiceNumber, "amount": amount})
            else:
                result.update({"success": False, "error": "Missing patient/branch or zero amount"})

        elif action == "SEND_INTERNAL_ALERT":
            recipient = config.get("recipient_email", "")
            subject   = _render(config.get("subject", "HASTA Alert"), ctx)
            message   = _render(config.get("message", "Rule {{rule_name}} fired."), ctx)
            if recipient:
                r = await comms.send_email(
                    recipient, "HASTA Manager", subject,
                    f"<p>{message.replace(chr(10), '<br>')}</p>",
                )
                result.update({"success": r.success, "channel": "email",
                               "recipient": recipient, "error": r.error})
            else:
                result.update({"success": False, "error": "No recipient_email configured"})

    except Exception as exc:
        logger.exception("Action execution failed for rule %s", rule.id)
        result.update({"success": False, "error": str(exc)})

    return result


# ── Trigger data fetchers ──────────────────────────────────────────────────────

async def _fetch_no_show_contexts(
    session: AsyncSession, branch_id: UUID, since: datetime.datetime
) -> list[dict]:
    """Appointments marked NO_SHOW since `since`."""
    from app.db.models.appointment import Appointment, AppointmentStatus
    from sqlalchemy.orm import selectinload as sl
    result = await session.execute(
        select(Appointment)
        .options(sl(Appointment.patient), sl(Appointment.doctor), sl(Appointment.branch))
        .where(
            Appointment.branch_id == branch_id,
            Appointment.status    == AppointmentStatus.NO_SHOW,
            Appointment.updated_at >= since,
        )
    )
    appts = result.scalars().all()
    return [
        {
            "appointment.doctor_id":  str(a.doctor_id) if a.doctor_id else "",
            "appointment.branch_id":  str(a.branch_id),
            "appointment.start_time": str(a.start_time),
            "patient_id":    str(a.patient_id),
            "patient_name":  a.patient.full_name if a.patient else "Patient",
            "patient_phone": a.patient.phone     if a.patient else None,
            "patient_email": a.patient.email     if a.patient else None,
            "clinic_name":   a.branch.name       if a.branch  else "HASTA Clinic",
            "doctor_name":   a.doctor.full_name  if a.doctor  else "",
            "date":          str(a.appointment_date),
            "time":          str(a.start_time),
            "appointment_id": str(a.id),
            "branch_id":      str(a.branch_id),
        }
        for a in appts
    ]


async def _fetch_completed_contexts(
    session: AsyncSession, branch_id: UUID, since: datetime.datetime
) -> list[dict]:
    from app.db.models.appointment import Appointment, AppointmentStatus
    from sqlalchemy.orm import selectinload as sl
    result = await session.execute(
        select(Appointment)
        .options(sl(Appointment.patient), sl(Appointment.doctor), sl(Appointment.branch))
        .where(
            Appointment.branch_id == branch_id,
            Appointment.status    == AppointmentStatus.COMPLETED,
            Appointment.updated_at >= since,
        )
    )
    appts = result.scalars().all()
    return [
        {
            "appointment.doctor_id":  str(a.doctor_id) if a.doctor_id else "",
            "patient_id":    str(a.patient_id),
            "patient_name":  a.patient.full_name if a.patient else "Patient",
            "patient_phone": a.patient.phone     if a.patient else None,
            "patient_email": a.patient.email     if a.patient else None,
            "clinic_name":   a.branch.name       if a.branch  else "HASTA Clinic",
            "doctor_name":   a.doctor.full_name  if a.doctor  else "",
            "date":          str(a.appointment_date),
            "time":          str(a.start_time),
            "appointment_id": str(a.id),
            "branch_id":      str(a.branch_id),
        }
        for a in appts
    ]


async def _fetch_package_expiring_contexts(
    session: AsyncSession, branch_id: UUID
) -> list[dict]:
    from app.db.models.package import PatientPackage, PackageStatus
    from sqlalchemy.orm import selectinload as sl
    today   = datetime.date.today()
    cutoff  = today + datetime.timedelta(days=30)  # look 30 days ahead
    result  = await session.execute(
        select(PatientPackage)
        .options(sl(PatientPackage.patient), sl(PatientPackage.package))
        .where(
            PatientPackage.branch_id   == branch_id,
            PatientPackage.status      == PackageStatus.ACTIVE,
            PatientPackage.expiry_date >= today,
            PatientPackage.expiry_date <= cutoff,
        )
    )
    rows = result.scalars().all()
    return [
        {
            "package.days_to_expiry":    (pp.expiry_date - today).days,
            "package.sessions_remaining": pp.sessions_remaining,
            "patient_id":     str(pp.patient_id),
            "patient_name":   pp.patient.full_name if pp.patient else "Patient",
            "patient_phone":  pp.patient.phone     if pp.patient else None,
            "patient_email":  pp.patient.email     if pp.patient else None,
            "package_name":   pp.package.name      if pp.package else "Package",
            "clinic_name":    "HASTA Clinic",
            "branch_id":      str(pp.branch_id),
            "amount":         str(pp.sessions_remaining),
        }
        for pp in rows
    ]


async def _fetch_low_stock_contexts(
    session: AsyncSession, branch_id: UUID
) -> list[dict]:
    from app.db.models.inventory import InventoryItem
    from sqlalchemy.orm import selectinload as sl
    result = await session.execute(
        select(InventoryItem)
        .options(sl(InventoryItem.category))
        .where(
            InventoryItem.branch_id     == branch_id,
            InventoryItem.is_active.is_(True),
            InventoryItem.current_stock <= InventoryItem.reorder_level,
        )
    )
    items = result.scalars().all()
    if not items:
        return []
    # One context containing all low stock items
    return [{
        "item.category": ", ".join(
            i.category.name for i in items if i.category
        ),
        "items":         [
            {"name": i.name, "current": float(i.current_stock),
             "reorder": float(i.reorder_level or 0)}
            for i in items
        ],
        "patient_id":    None,
        "patient_name":  "N/A",
        "patient_phone": None,
        "patient_email": None,
        "clinic_name":   "HASTA Clinic",
        "branch_id":     str(branch_id),
        "amount":        str(len(items)),
    }]


async def _fetch_birthday_contexts(
    session: AsyncSession, branch_id: UUID
) -> list[dict]:
    from app.db.models.patient import Patient
    today = datetime.date.today()
    result = await session.execute(
        select(Patient).where(
            Patient.branch_id == branch_id,
        )
    )
    patients = result.scalars().all()
    contexts = []
    for p in patients:
        if not p.date_of_birth:
            continue
        dob = p.date_of_birth if isinstance(p.date_of_birth, datetime.date) else None
        if not dob:
            continue
        if dob.month == today.month and dob.day == today.day:
            contexts.append({
                "patient_id":    str(p.id),
                "patient_name":  p.full_name,
                "patient_phone": p.phone,
                "patient_email": p.email,
                "clinic_name":   "HASTA Clinic",
                "branch_id":     str(branch_id),
                "date":          str(today),
            })
    return contexts


async def _fetch_daily_schedule_contexts(
    session: AsyncSession, branch_id: UUID
) -> list[dict]:
    """Just one context — for rules that fire once per day."""
    return [{
        "patient_id":    None,
        "patient_name":  "Admin",
        "patient_phone": None,
        "patient_email": None,
        "clinic_name":   "HASTA Clinic",
        "branch_id":     str(branch_id),
        "date":          str(datetime.date.today()),
    }]


_FETCHERS = {
    "APPOINTMENT_NO_SHOW":  _fetch_no_show_contexts,
    "APPOINTMENT_COMPLETED": _fetch_completed_contexts,
    "PACKAGE_EXPIRING":     _fetch_package_expiring_contexts,
    "LOW_STOCK":            _fetch_low_stock_contexts,
    "PATIENT_BIRTHDAY":     _fetch_birthday_contexts,
    "DAILY_SCHEDULE":       _fetch_daily_schedule_contexts,
}


# ── Main evaluation entry point ───────────────────────────────────────────────

async def evaluate_rules_for_branch(
    session:    AsyncSession,
    branch_id:  UUID,
    redis,
    window_minutes: int = 10,   # how far back to look for NO_SHOW / COMPLETED events
) -> dict[str, int]:
    """
    Evaluate all active rules for a branch.
    Returns counts: {evaluated, fired, skipped, failed}.
    """
    since = datetime.datetime.utcnow() - datetime.timedelta(minutes=window_minutes)

    # Load active rules for this branch
    result = await session.execute(
        select(AutomationRule).where(
            AutomationRule.branch_id == branch_id,
            AutomationRule.is_active.is_(True),
        )
    )
    rules: list[AutomationRule] = list(result.scalars().all())

    counts = {"evaluated": 0, "fired": 0, "skipped": 0, "failed": 0}

    for rule in rules:
        fetcher = _FETCHERS.get(rule.trigger_event)
        if not fetcher:
            logger.warning("Unknown trigger: %s for rule %s", rule.trigger_event, rule.id)
            continue

        try:
            if rule.trigger_event in ("APPOINTMENT_NO_SHOW", "APPOINTMENT_COMPLETED"):
                contexts = await fetcher(session, branch_id, since)
            else:
                contexts = await fetcher(session, branch_id)
        except Exception:
            logger.exception("Fetcher failed for rule %s", rule.id)
            continue

        for ctx in contexts:
            counts["evaluated"] += 1

            # Conditions
            conditions = rule.conditions if isinstance(rule.conditions, list) else []
            if not _passes_conditions(ctx, conditions):
                counts["skipped"] += 1
                continue

            # Cooldown check
            patient_id = ctx.get("patient_id")
            if patient_id and rule.cooldown_hours > 0:
                cooldown_key = f"{_COOLDOWN_PREFIX}:{rule.id}:{patient_id}"
                if await redis.exists(cooldown_key):
                    counts["skipped"] += 1
                    continue

            # Add rule metadata to context
            ctx["rule_name"] = rule.name

            # Execute action
            action_result = await _execute_action(rule, ctx, session)
            status = "SUCCESS" if action_result.get("success") else "FAILED"
            counts["fired" if status == "SUCCESS" else "failed"] += 1

            # Log execution
            log_entry = RuleExecution(
                rule_id=rule.id,
                branch_id=branch_id,
                patient_id=UUID(patient_id) if patient_id else None,
                trigger_data={k: v for k, v in ctx.items()
                              if not callable(v) and isinstance(v, (str, int, float, bool, type(None)))},
                action_result=action_result,
                status=status,
                error=action_result.get("error"),
            )
            session.add(log_entry)

            # Set cooldown
            if patient_id and rule.cooldown_hours > 0:
                await redis.set(
                    cooldown_key, "1",
                    ex=rule.cooldown_hours * 3600,
                )

            # Update rule stats
            rule.execution_count  = (rule.execution_count or 0) + 1
            rule.last_executed_at = datetime.datetime.utcnow()

    await session.commit()
    logger.info(
        "evaluate_rules_for_branch(%s): %s", branch_id, counts
    )
    return counts
