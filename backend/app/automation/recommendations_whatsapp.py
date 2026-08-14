"""
Recommendation → WhatsApp dispatch handler (S15.7-03).

Subscribes to ``RECOMMENDATION_GENERATED``. For each HIGH-confidence
event, this handler:

  1. Loads the Recommendation + Patient + Branch
  2. Applies branch toggle, patient opt-out, quiet hours, throttle
  3. Renders a per-rec-type WhatsApp template
  4. Dispatches via the existing comms service
  5. Logs a SHOWN interaction with channel=whatsapp for audit

Why a separate handler module
-----------------------------
The conversion-tracking handler (recommendations_conversion.py) already
listens on INVOICE_FINALIZED. Mixing channels in one file would mean
one file with 5 different responsibilities, harder to reason about and
test. One handler module per channel × event is the cleanest mapping.

What this handler explicitly does NOT do
----------------------------------------
* No reaction tracking. We don't try to parse "YES" replies from
  WhatsApp into conversions. Conversion stays tied to invoice finalize.
* No A/B testing of templates. Static templates only in v1.
* No retry on send failure. The comms service has its own retry
  policy via the underlying provider; if a dispatch fails permanently,
  we log and move on. The next daily sweep may re-fire if a fresh rec
  is generated, throttle permitting.
* No batch sending. One rec → one message. The publish_event happens
  per rec in the recommendation service, so events arrive serialised.
"""
from __future__ import annotations

import logging
from datetime import datetime, time, timedelta, timezone
from typing import Callable
from uuid import UUID

from sqlalchemy import and_, select

from app.events.types import EventName

logger = logging.getLogger(__name__)


# ── Configuration constants ────────────────────────────────────────────────

# Quiet hours in IST (UTC+5:30). No rec-driven messages outside this
# window. The handler delays-and-drops rather than queues; the next
# daily sweep re-fires if the rec is still valid.
QUIET_HOURS_START_IST = 9   # 09:00 IST
QUIET_HOURS_END_IST   = 21  # 21:00 IST

# Per-(patient, rec_type) throttle window in days. A rec of the same
# type sent in the last N days suppresses the new send.
THROTTLE_DAYS = 14

# IST offset.
IST_OFFSET = timedelta(hours=5, minutes=30)


# ── Handler ────────────────────────────────────────────────────────────────


async def handle_recommendation_generated(
    envelope: dict,
    session_factory: Callable,
) -> None:
    """Main event handler. Best-effort: any exception is logged and
    swallowed so a single failed dispatch never blocks the bus."""
    payload = envelope.get("payload") or {}
    rec_id = payload.get("recommendation_id")
    if not rec_id:
        return

    # Lazy imports — match the existing handler conventions.
    from app.db.models.branch          import Branch
    from app.db.models.patient         import Patient
    from app.db.models.recommendation  import (
        Recommendation, RecommendationConfidence,
        RecommendationInteraction, RecommendationInteractionKind,
    )
    from app.services.recommendations_whatsapp_templates import (
        render, variables_from_factors,
    )
    from app.comms.service              import CommsService

    async with session_factory() as session:
        try:
            rec = await session.get(Recommendation, UUID(rec_id))
            if rec is None:
                return

            # Defense in depth: publisher already filters to HIGH, but
            # if that ever changes we want this handler to enforce it
            # at the source too.
            if rec.confidence != RecommendationConfidence.HIGH:
                return

            branch = await session.get(Branch, rec.branch_id)
            if branch is None or not getattr(branch, "rec_whatsapp_enabled", True):
                _log_skip(rec_id, "branch_disabled")
                return

            patient = await session.get(Patient, rec.patient_id)
            if patient is None:
                return
            if getattr(patient, "marketing_whatsapp_opted_out", False):
                _log_skip(rec_id, "patient_opted_out")
                return
            if not getattr(patient, "phone", None):
                _log_skip(rec_id, "no_phone")
                return

            # Quiet hours
            if not _within_quiet_hours_window():
                _log_skip(rec_id, "outside_quiet_hours")
                return

            # Throttle by (patient, rec_type, last 14 days)
            recent_send = await _recent_whatsapp_send(
                session,
                patient_id = rec.patient_id,
                rec_type   = (rec.recommendation_type.value
                              if hasattr(rec.recommendation_type, "value")
                              else str(rec.recommendation_type)),
            )
            if recent_send is not None:
                _log_skip(rec_id, f"throttled_until_{recent_send.isoformat()}")
                return

            # Build template variables
            rec_type = (rec.recommendation_type.value
                        if hasattr(rec.recommendation_type, "value")
                        else str(rec.recommendation_type))
            template_vars = variables_from_factors(rec_type, rec.factors_jsonb or {})
            template_vars["patient_name"] = (
                _first_name(getattr(patient, "full_name", None))
                or SAFE_DEFAULT_NAME
            )
            template_vars["clinic_name"]    = getattr(branch, "name", None) or "the clinic"
            template_vars["branch_name"]    = getattr(branch, "name", None) or "the clinic"
            template_vars["opt_out_phrase"] = (
                "Reply STOP to opt out of these messages."
            )

            rendered = render(rec_type, template_vars)

            # Dispatch
            comms = CommsService()
            try:
                result = await comms.send_whatsapp(
                    to_phone = patient.phone,
                    body     = rendered.body,
                )
            except Exception as exc:                                  # noqa: BLE001
                logger.exception(
                    "WhatsApp dispatch failed for rec %s: %s", rec_id, exc,
                )
                return

            # Log a SHOWN interaction so the audit trail records that
            # we nudged the patient externally. The in-app "first view"
            # path also stamps SHOWN; that's fine — multiple SHOWN rows
            # per rec are intentional, with different `note` payloads.
            session.add(RecommendationInteraction(
                recommendation_id = rec.id,
                kind              = RecommendationInteractionKind.SHOWN,
                actor_user_id     = None,                              # system
                note              = "WhatsApp dispatched",
                detail_jsonb      = {
                    "channel":         "whatsapp",
                    "template_used":   rendered.template_used,
                    "send_status":     getattr(result, "status", "unknown"),
                    "to_phone_suffix": (patient.phone or "")[-4:],
                },
                occurred_at       = datetime.now(timezone.utc),
            ))
            await session.commit()
            logger.info(
                "Recommendation %s dispatched via WhatsApp (template %s)",
                rec_id, rendered.template_used,
            )
        except Exception as exc:                                       # noqa: BLE001
            logger.exception(
                "Unexpected failure in recommendations_whatsapp handler "
                "for rec %s: %s", rec_id, exc,
            )


# ── Helpers ────────────────────────────────────────────────────────────────


SAFE_DEFAULT_NAME = "there"


def _first_name(full_name: str | None) -> str | None:
    """Pull the first token of a full name. Falls back to the whole
    string if there's no whitespace. Returns None on empty."""
    if not full_name:
        return None
    parts = full_name.strip().split()
    return parts[0] if parts else None


def _within_quiet_hours_window(now_utc: datetime | None = None) -> bool:
    """True if current IST time is within QUIET_HOURS_START_IST..END."""
    now = now_utc or datetime.now(timezone.utc)
    ist = now + IST_OFFSET
    return time(QUIET_HOURS_START_IST, 0) <= ist.time() < time(QUIET_HOURS_END_IST, 0)


async def _recent_whatsapp_send(
    session,
    *,
    patient_id: UUID,
    rec_type:   str,
):
    """Returns the timestamp of the most recent WhatsApp dispatch for
    this (patient, rec_type) within THROTTLE_DAYS, or None.

    Pull from recommendation_interactions where detail_jsonb has
    channel='whatsapp'. We use the JSONB containment operator (@>)
    so the index on detail_jsonb (if present) can be used.
    """
    from app.db.models.recommendation import (
        Recommendation, RecommendationInteraction,
        RecommendationInteractionKind,
    )

    cutoff = datetime.now(timezone.utc) - timedelta(days=THROTTLE_DAYS)
    q = (
        select(RecommendationInteraction.occurred_at)
        .join(Recommendation,
              Recommendation.id == RecommendationInteraction.recommendation_id)
        .where(
            Recommendation.patient_id == patient_id,
            Recommendation.recommendation_type == rec_type,
            RecommendationInteraction.kind == RecommendationInteractionKind.SHOWN,
            RecommendationInteraction.detail_jsonb["channel"].astext == "whatsapp",
            RecommendationInteraction.occurred_at >= cutoff,
        )
        .order_by(RecommendationInteraction.occurred_at.desc())
        .limit(1)
    )
    return (await session.execute(q)).scalar_one_or_none()


def _log_skip(rec_id: str, reason: str) -> None:
    """Centralised skip logging — easier to grep by reason later."""
    logger.info("Recommendation %s WhatsApp skipped: %s", rec_id, reason)


# ── Registration ──────────────────────────────────────────────────────────


def register(dispatcher) -> None:
    """Wire this handler into the automation dispatcher."""
    dispatcher.subscribe(
        EventName.RECOMMENDATION_GENERATED,
        handle_recommendation_generated,
    )
