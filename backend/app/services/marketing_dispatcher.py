"""
Marketing dispatcher (S16-06).

Single entry point for sending one campaign step to one patient on one
channel. Generalises the S15.7 recommendation-WhatsApp handler across
WhatsApp + email + SMS, with these additions:

  * Per-channel opt-out gates (whatsapp / email / sms)
  * Per-campaign quiet hours + throttle window + per-day cap
  * A/B variant selection (deterministic per (enrollment, step))
  * WhatsApp → SMS fallback on send failure (when sms_fallback=True)
  * Audit row in campaign_sends for every attempt (SENT/FAILED/SKIPPED)

Why one dispatcher (vs three per-channel modules)
-------------------------------------------------
The gating logic — opt-out, quiet hours, throttle, daily cap, audit —
is identical across channels. Only the leaf send (WABAClient,
SendGridClient, TwilioClient) differs. One module keeps the policy in
one place and the leaf differs by a 6-line switch.

Skip-reason vocabulary (recorded on campaign_sends.skip_reason)
---------------------------------------------------------------
  branch_disabled     branch.marketing_campaigns_enabled = false
  campaign_paused     campaign.status != ACTIVE at send time
  campaign_window     before start_at or after end_at
  patient_opted_out   per-channel opt-out flag set
  quiet_hours         outside campaign.quiet_hours window in IST
  throttled           same template_key sent within throttle_days
  daily_cap_reached   campaign.sent_today_count >= max_per_day
  no_phone            channel=whatsapp/sms and patient has no phone
  no_email            channel=email and patient has no email
  template_missing    template_key not in registry
  prev_step_engaged   step.skip_if_engaged and prior send had engagement
  prev_step_not_sent  step N attempted but step N-1 was not SENT
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.comms.clients import SendGridClient, TwilioClient, WABAClient
from app.config import settings
from app.db.models.branch import Branch
from app.db.models.marketing import (
    CampaignEngagement, CampaignEnrollment, CampaignSend, MarketingCampaign,
)
from app.db.models.patient import Patient
from app.services.marketing_templates import (
    MarketingTemplate, RenderedMessage, get_template,
)

logger = logging.getLogger(__name__)


IST_OFFSET = timedelta(hours=5, minutes=30)

# Engagement kinds that count as "the patient engaged with step N".
# Used by skip_if_engaged on step N+1.
ENGAGED_KINDS = {"READ", "CLICKED", "REPLIED"}


@dataclass
class DispatchResult:
    """Return value of dispatch_step — also captured in the campaign_sends row."""
    send_id:        Optional[UUID]
    status:         str    # SENT | FAILED | SKIPPED
    skip_reason:    Optional[str]
    channel:        str
    variant_id:     Optional[str]
    template_key:   str
    fallback_used:  bool   # True if WABA failed and SMS retry happened
    fallback_send_id: Optional[UUID] = None


# ── Public entry point ─────────────────────────────────────────────────────


async def dispatch_step(
    session:    AsyncSession,
    *,
    enrollment: CampaignEnrollment,
    step:       dict,
    now:        Optional[datetime] = None,
) -> DispatchResult:
    """Attempt to send one step for one enrollment.

    Steps:
      1. Load campaign + patient + branch (single SELECTs; lazy is fine)
      2. Apply gates (branch toggle, paused, window, opt-out, quiet hours,
         throttle, daily cap)
      3. Render template
      4. Send via channel client
      5. On WABA failure with sms_fallback=True: retry via SMS
      6. Persist CampaignSend audit row (always, even on SKIP)

    The caller (Beat task or enroller) advances the enrollment's
    current_step + next_step_due_at AFTER this function returns based
    on the result.
    """
    now = now or datetime.now(timezone.utc)
    step_index    = step.get("step_index")
    channel       = step.get("channel")
    sms_fallback  = bool(step.get("sms_fallback", False))
    skip_if_engaged = bool(step.get("skip_if_engaged", False))

    # ── Load related rows ──
    campaign = await session.get(MarketingCampaign, enrollment.campaign_id)
    patient  = await session.get(Patient,           enrollment.patient_id)
    branch   = await session.get(Branch,            enrollment.branch_id)

    if campaign is None or patient is None or branch is None:
        return await _record_skip(
            session, enrollment, step_index, channel, "missing_entity",
            template_key="?", variant_id=None,
        )

    # ── Variant selection (deterministic per enrollment × step) ──
    variants     = step.get("variants") or []
    variant_id, template_key = _pick_variant(variants, enrollment.id, step_index)
    if template_key is None:
        return await _record_skip(
            session, enrollment, step_index, channel, "no_variants",
            template_key="?", variant_id=None,
        )

    # ── Gating checks (cheapest first) ──
    skip = _check_gates(
        campaign=campaign, branch=branch, patient=patient,
        channel=channel, now=now,
    )
    if skip is None:
        # Per-template-key throttle is a DB lookup; do it after the cheap gates.
        if await _is_throttled(
            session,
            patient_id=patient.id,
            template_key=template_key,
            throttle_days=campaign.throttle_days,
            now=now,
        ):
            skip = "throttled"

    if skip is None and skip_if_engaged and step_index > 0:
        if await _prev_step_engaged(session, enrollment.id, step_index):
            skip = "prev_step_engaged"
        elif not await _prev_step_was_sent(session, enrollment.id, step_index):
            # If step N-1 was SKIPPED/FAILED, step N has no basis to fire.
            # This is a meaningful state — record it so the report shows
            # why a drip stalled.
            skip = "prev_step_not_sent"

    if skip is not None:
        return await _record_skip(
            session, enrollment, step_index, channel, skip,
            template_key=template_key, variant_id=variant_id,
        )

    # ── Render template ──
    try:
        template = get_template(template_key)
        if channel not in template.channels:
            return await _record_skip(
                session, enrollment, step_index, channel,
                "channel_not_supported_by_template",
                template_key=template_key, variant_id=variant_id,
            )
        ctx = _build_ctx(campaign, patient, branch, enrollment, step_index)
        # Defensive: ensure required keys are present even if blank
        for k in template.required_ctx:
            ctx.setdefault(k, "")
        msg = template.render(channel, ctx)
    except KeyError:
        return await _record_skip(
            session, enrollment, step_index, channel, "template_missing",
            template_key=template_key, variant_id=variant_id,
        )
    except Exception as e:
        logger.exception("Template render failed: %s", e)
        return await _record_skip(
            session, enrollment, step_index, channel, "template_render_error",
            template_key=template_key, variant_id=variant_id,
        )

    # ── Send + audit ──
    send_id, status, provider_id, error = await _send_via_channel(
        channel=channel, patient=patient, msg=msg, template=template,
    )

    audit = CampaignSend(
        enrollment_id       = enrollment.id,
        campaign_id         = campaign.id,
        patient_id          = patient.id,
        branch_id           = branch.id,
        step_index          = step_index,
        channel             = channel,
        variant_id          = variant_id,
        status              = status,
        skip_reason         = None,
        template_key        = template_key,
        provider_message_id = provider_id,
        to_phone_suffix     = (patient.phone or "")[-4:] if patient.phone else None,
        to_email_redacted   = _redact_email(patient.email) if patient.email else None,
        error               = error,
    )
    session.add(audit)
    await session.flush()  # need audit.id for fallback link

    # Tick daily counter on SENT only
    if status == "SENT":
        _bump_daily_count(campaign, now)

    # ── WABA → SMS fallback ──
    fallback_send_id = None
    fallback_used    = False
    if status == "FAILED" and channel == "whatsapp" and sms_fallback:
        if patient.marketing_sms_opted_out:
            logger.info(
                "WABA-failure SMS fallback skipped for patient %s: sms opted out",
                patient.id,
            )
        elif not patient.phone:
            logger.info(
                "WABA-failure SMS fallback skipped for patient %s: no phone",
                patient.id,
            )
        else:
            fb_send_id, fb_status, fb_provider, fb_error = await _send_via_channel(
                channel="sms",
                patient=patient,
                msg=_render_sms_fallback(campaign, patient, branch),
                template=get_template("sms_fallback_generic"),
            )
            fb_audit = CampaignSend(
                enrollment_id         = enrollment.id,
                campaign_id           = campaign.id,
                patient_id            = patient.id,
                branch_id             = branch.id,
                step_index            = step_index,
                channel               = "sms",
                variant_id            = variant_id,
                status                = fb_status,
                skip_reason           = None,
                template_key          = "sms_fallback_generic",
                provider_message_id   = fb_provider,
                to_phone_suffix       = (patient.phone or "")[-4:],
                to_email_redacted     = None,
                fallback_from_send_id = audit.id,
                error                 = fb_error,
            )
            session.add(fb_audit)
            await session.flush()
            fallback_send_id = fb_audit.id
            fallback_used    = True
            # Note: we don't bump daily_count for the fallback. It's a
            # retry of the same intended communication, not a new send.

    return DispatchResult(
        send_id=audit.id, status=status, skip_reason=None,
        channel=channel, variant_id=variant_id,
        template_key=template_key,
        fallback_used=fallback_used, fallback_send_id=fallback_send_id,
    )


# ── Gating ─────────────────────────────────────────────────────────────────


def _check_gates(
    *,
    campaign: MarketingCampaign,
    branch:   Branch,
    patient:  Patient,
    channel:  str,
    now:      datetime,
) -> Optional[str]:
    """Return skip reason string or None if all gates pass.

    Order is deliberate: cheapest / most-likely-to-skip first.
    """
    if not branch.marketing_campaigns_enabled:
        return "branch_disabled"

    if campaign.status != "ACTIVE":
        return "campaign_paused"

    if campaign.start_at and now < campaign.start_at:
        return "campaign_window"
    if campaign.end_at and now > campaign.end_at:
        return "campaign_window"

    # Per-channel opt-out
    if channel == "whatsapp" and patient.marketing_whatsapp_opted_out:
        return "patient_opted_out"
    if channel == "email" and patient.marketing_email_opted_out:
        return "patient_opted_out"
    if channel == "sms" and patient.marketing_sms_opted_out:
        return "patient_opted_out"

    # Contact details exist
    if channel in ("whatsapp", "sms") and not patient.phone:
        return "no_phone"
    if channel == "email" and not patient.email:
        return "no_email"

    # Quiet hours in IST
    ist = now + IST_OFFSET
    hour = ist.hour
    if hour < campaign.quiet_hours_start or hour >= campaign.quiet_hours_end:
        return "quiet_hours"

    # Daily cap
    today_ist = (now + IST_OFFSET).date()
    if campaign.sent_today_date == today_ist and \
       campaign.sent_today_count >= campaign.max_per_day:
        return "daily_cap_reached"

    return None


def _bump_daily_count(campaign: MarketingCampaign, now: datetime) -> None:
    """Tick sent_today_count, resetting if the date rolled over."""
    today_ist = (now + IST_OFFSET).date()
    if campaign.sent_today_date != today_ist:
        campaign.sent_today_date  = today_ist
        campaign.sent_today_count = 1
    else:
        campaign.sent_today_count = (campaign.sent_today_count or 0) + 1


async def _is_throttled(
    session,
    *,
    patient_id:    UUID,
    template_key:  str,
    throttle_days: int,
    now:           datetime,
) -> bool:
    """True if a SENT row for this (patient, template_key) exists within
    the throttle window. Catches both same-campaign re-triggers and
    cross-campaign overlap (two campaigns using the same template won't
    double-message in the throttle window)."""
    if throttle_days <= 0:
        return False
    cutoff = now - timedelta(days=throttle_days)
    q = (
        select(func.count(CampaignSend.id))
        .where(
            CampaignSend.patient_id   == patient_id,
            CampaignSend.template_key == template_key,
            CampaignSend.status       == "SENT",
            CampaignSend.sent_at      >= cutoff,
        )
    )
    return bool((await session.execute(q)).scalar_one() or 0)


async def _prev_step_engaged(
    session,
    enrollment_id: UUID,
    step_index:    int,
) -> bool:
    """Did step N-1 record any engagement of kind in ENGAGED_KINDS?"""
    prev_send_subq = (
        select(CampaignSend.id)
        .where(
            CampaignSend.enrollment_id == enrollment_id,
            CampaignSend.step_index    == step_index - 1,
            CampaignSend.status        == "SENT",
        )
        .scalar_subquery()
    )
    q = (
        select(func.count(CampaignEngagement.id))
        .where(
            CampaignEngagement.send_id == prev_send_subq,
            CampaignEngagement.kind.in_(list(ENGAGED_KINDS)),
        )
    )
    return bool((await session.execute(q)).scalar_one() or 0)


async def _prev_step_was_sent(
    session,
    enrollment_id: UUID,
    step_index:    int,
) -> bool:
    q = (
        select(func.count(CampaignSend.id))
        .where(
            CampaignSend.enrollment_id == enrollment_id,
            CampaignSend.step_index    == step_index - 1,
            CampaignSend.status        == "SENT",
        )
    )
    return bool((await session.execute(q)).scalar_one() or 0)


# ── Variant selection ─────────────────────────────────────────────────────


def _pick_variant(
    variants:      list[dict],
    enrollment_id: UUID,
    step_index:    int,
) -> tuple[Optional[str], Optional[str]]:
    """Return (variant_id, template_key). Deterministic per enrollment.

    Uses a stable hash of (enrollment_id, step_index) → modulo total
    weight. The same patient always sees the same variant at the same
    step, even if the dispatcher retries.
    """
    if not variants:
        return None, None
    if len(variants) == 1:
        v = variants[0]
        return v.get("variant_id") or "_", v.get("template_key")

    total = sum(v.get("weight", 1) for v in variants)
    if total <= 0:
        v = variants[0]
        return v.get("variant_id"), v.get("template_key")

    seed = f"{enrollment_id}:{step_index}"
    h    = int(hashlib.sha1(seed.encode()).hexdigest()[:8], 16)
    pick = h % total

    running = 0
    for v in variants:
        running += v.get("weight", 1)
        if pick < running:
            return v.get("variant_id"), v.get("template_key")
    # Unreachable in practice
    v = variants[-1]
    return v.get("variant_id"), v.get("template_key")


# ── Channel-leaf sends ─────────────────────────────────────────────────────


async def _send_via_channel(
    *,
    channel:  str,
    patient:  Patient,
    msg:      RenderedMessage,
    template: MarketingTemplate,
) -> tuple[Optional[UUID], str, Optional[str], Optional[str]]:
    """Returns (send_id_placeholder, status, provider_message_id, error).
    The caller persists the send_id row."""
    try:
        if channel == "whatsapp":
            client = WABAClient(
                token           = settings.WABA_ACCESS_TOKEN,
                phone_number_id = settings.WABA_PHONE_NUMBER_ID,
            )
            # If template has a Meta-approved name, use template send (works
            # outside 24h reply window). Else fall back to text (only works
            # inside the window — best-effort).
            if template.waba_template_name:
                result = await client.send_template(
                    to=patient.phone,
                    template_name=template.waba_template_name,
                    language_code="en",
                )
            else:
                result = await client.send_text(to=patient.phone, body=msg.body)

        elif channel == "email":
            client = SendGridClient(
                api_key=settings.SENDGRID_API_KEY,
                from_email=getattr(settings, "SENDGRID_FROM_EMAIL",
                                   "noreply@hasta.clinic"),
            )
            result = await client.send_email(
                to=patient.email,
                subject=msg.subject or "(no subject)",
                body=msg.body,
            )

        elif channel == "sms":
            client = TwilioClient(
                account_sid = settings.TWILIO_ACCOUNT_SID,
                auth_token  = settings.TWILIO_AUTH_TOKEN,
                from_number = getattr(settings, "TWILIO_FROM_NUMBER", ""),
            )
            result = await client.send_sms(to=patient.phone, body=msg.body)

        else:
            return None, "FAILED", None, f"unknown channel {channel!r}"

        if result.success:
            return None, "SENT", result.message_id, None
        return None, "FAILED", None, result.error or "unknown error"

    except Exception as e:  # pragma: no cover — defensive
        logger.exception("Send failed on %s: %s", channel, e)
        return None, "FAILED", None, str(e)


def _render_sms_fallback(
    campaign: MarketingCampaign,
    patient:  Patient,
    branch:   Branch,
) -> RenderedMessage:
    template = get_template("sms_fallback_generic")
    ctx = {
        "patient_name": patient.first_name or "there",
        "clinic_name":  branch.name or "the clinic",
    }
    return template.render("sms", ctx)


# ── Context builder ────────────────────────────────────────────────────────


def _build_ctx(
    campaign:    MarketingCampaign,
    patient:     Patient,
    branch:      Branch,
    enrollment:  CampaignEnrollment,
    step_index:  int,
) -> dict:
    """Build the rendering context.

    Pulls from:
      * patient (name, dob)
      * branch  (clinic_name)
      * enrollment.source_payload (event-driven payload — e.g. new_bucket,
        package_name, recommended_item_name, last_visit_months)

    The campaign's trigger_config may also stamp static values
    (discount_code, festival_name, expiry_date) — these live in
    trigger_config['context_defaults'] and are merged in.
    """
    payload = enrollment.source_payload or {}
    defaults = (campaign.trigger_config or {}).get("context_defaults", {})

    ctx = dict(defaults)        # static per-campaign values
    ctx.update(payload)         # dynamic per-trigger values

    # Always-available keys
    ctx["patient_name"] = patient.first_name or "there"
    ctx["clinic_name"]  = branch.name or "the clinic"
    ctx["step_index"]   = step_index

    return ctx


# ── Audit helpers ──────────────────────────────────────────────────────────


async def _record_skip(
    session,
    enrollment:  CampaignEnrollment,
    step_index:  int,
    channel:     str,
    reason:      str,
    *,
    template_key: str,
    variant_id:   Optional[str],
) -> DispatchResult:
    """Insert a SKIPPED row + return the result."""
    audit = CampaignSend(
        enrollment_id = enrollment.id,
        campaign_id   = enrollment.campaign_id,
        patient_id    = enrollment.patient_id,
        branch_id     = enrollment.branch_id,
        step_index    = step_index,
        channel       = channel,
        variant_id    = variant_id,
        status        = "SKIPPED",
        skip_reason   = reason,
        template_key  = template_key,
    )
    session.add(audit)
    await session.flush()
    return DispatchResult(
        send_id=audit.id, status="SKIPPED", skip_reason=reason,
        channel=channel, variant_id=variant_id, template_key=template_key,
        fallback_used=False,
    )


def _redact_email(email: str) -> str:
    """Convert 'alice@example.com' → 'a***@example.com' for the audit log."""
    if "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    if len(local) <= 1:
        return f"*@{domain}"
    return f"{local[0]}***@{domain}"
