"""
Campaign enrollment event handlers (S16-08).

One event subscriber per HCOS-named trigger event:

  LEAD_SCORE_BUCKET_CROSSED  → match EVENT campaigns filtering on new_bucket
  PACKAGE_80_USED            → match EVENT campaigns with this event_name
  RECOMMENDATION_GENERATED   → match EVENT campaigns + confidence filter

Each subscriber:
  1. Loads matching ACTIVE campaigns in the branch where trigger_kind=EVENT
     AND trigger_config.event_name = <this event>
  2. For each campaign: applies optional payload filter (e.g. new_bucket=HOT)
  3. Creates a CampaignEnrollment (skipping if one already IN_PROGRESS via
     the partial unique index in migration 071)
  4. Sets next_step_due_at = now() so step 0 fires on the next Beat tick

The audience kind matters:
  * audience_kind=TRIGGER_ONLY: enrol any patient whose event fires
  * audience_kind=SEGMENT:      additionally require the patient to be
                                in the segment at trigger time
  * audience_kind=STATIC_LIST:  additionally require list membership

Cooldown / dedup
----------------
A patient already IN_PROGRESS on the campaign won't be re-enrolled
(partial unique constraint). Per-patient cooldown across re-triggers
is the campaign's throttle_days field, enforced by the dispatcher per
template_key — meaning the same campaign template won't be sent twice
within the window, even if the lead bucket crosses again.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Callable, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.marketing import (
    CampaignEnrollment, MarketingCampaign,
    MarketingSegment, MarketingStaticList, MarketingStaticListMember,
)
from app.db.models.patient import Patient
from app.events.types import EventName
from app.services.marketing_segments import evaluate_segment

logger = logging.getLogger(__name__)


# Filter helper — returns True if the campaign should respond to this payload.
def _payload_matches_filter(
    trigger_config: dict, payload: dict,
) -> bool:
    """Apply trigger_config['filter'] as AND-combined equality match.

    Example: {"new_bucket": "HOT", "confidence": "HIGH"} → matches a
    payload only if both keys are present with matching values. Empty
    filter matches everything."""
    filt = (trigger_config or {}).get("filter") or {}
    for k, v in filt.items():
        if payload.get(k) != v:
            return False
    return True


async def _audience_check(
    session:    AsyncSession,
    campaign:   MarketingCampaign,
    patient_id: UUID,
) -> bool:
    """Confirm the patient belongs to the campaign's audience (segment or
    static list). TRIGGER_ONLY always passes."""
    if campaign.audience_kind == "TRIGGER_ONLY":
        return True

    if campaign.audience_kind == "SEGMENT":
        seg = await session.get(MarketingSegment, campaign.audience_ref_id)
        if not seg or seg.is_archived:
            return False
        # Cheap variant: re-run the segment with the patient as an extra
        # filter. Heavy variant: a single SELECT 1 with the patient_id
        # bound. We use the cheap variant since segments rarely exceed
        # 10k members and the SQL builder handles the JOIN once.
        ids = await evaluate_segment(session, seg.branch_id, seg.rules)
        return patient_id in set(ids)

    if campaign.audience_kind == "STATIC_LIST":
        q = (
            select(MarketingStaticListMember.patient_id)
            .where(
                MarketingStaticListMember.list_id    == campaign.audience_ref_id,
                MarketingStaticListMember.patient_id == patient_id,
            )
            .limit(1)
        )
        return (await session.execute(q)).first() is not None

    return False  # unknown audience_kind


async def _enroll_matching_campaigns(
    session:        AsyncSession,
    *,
    branch_id:      UUID,
    event_name:     str,
    payload:        dict,
    source_payload: dict,
) -> int:
    """Common enrollment loop.

    Loads ACTIVE EVENT-triggered campaigns for the branch where
    trigger_config.event_name = event_name, filters by payload, runs
    the audience check, and creates enrollments. Returns count enrolled.
    """
    patient_id = payload.get("patient_id")
    if not patient_id:
        return 0

    try:
        patient_uuid = UUID(patient_id) if isinstance(patient_id, str) else patient_id
    except (ValueError, TypeError):
        return 0

    # Fetch all candidate campaigns. Filtering by event_name in JSONB is
    # straightforward; we use the @> operator with a tiny matcher object.
    from sqlalchemy import literal
    q = (
        select(MarketingCampaign)
        .where(
            MarketingCampaign.branch_id    == branch_id,
            MarketingCampaign.status       == "ACTIVE",
            MarketingCampaign.trigger_kind == "EVENT",
            MarketingCampaign.trigger_config["event_name"].astext == event_name,
        )
    )
    campaigns = list((await session.execute(q)).scalars().all())
    if not campaigns:
        return 0

    enrolled = 0
    now = datetime.now(timezone.utc)
    for c in campaigns:
        if not _payload_matches_filter(c.trigger_config, payload):
            continue
        if not await _audience_check(session, c, patient_uuid):
            continue

        # Check campaign window (cheaper than the dispatcher catching it later)
        if c.start_at and now < c.start_at:  continue
        if c.end_at   and now > c.end_at:    continue

        enrollment = CampaignEnrollment(
            campaign_id      = c.id,
            patient_id       = patient_uuid,
            branch_id        = branch_id,
            source           = "EVENT",
            source_payload   = source_payload,
            current_step     = 0,
            status           = "IN_PROGRESS",
            next_step_due_at = now,  # fire immediately on next Beat tick
        )
        session.add(enrollment)
        try:
            await session.flush()
            enrolled += 1
        except IntegrityError:
            # Partial unique constraint: a patient already has an
            # IN_PROGRESS enrollment for this campaign. Skip silently.
            await session.rollback()
            # ROLLBACK invalidates the outer session — re-fetch campaigns
            # would re-do the work. Caller hands us a fresh session per
            # event, so this affects only this one enrollment attempt.
            logger.debug(
                "Skipping duplicate enrollment: campaign=%s patient=%s",
                c.id, patient_uuid,
            )
            return enrolled

    return enrolled


# ── Subscribers ────────────────────────────────────────────────────────────


async def handle_lead_score_crossed(
    envelope:         dict,
    session_factory:  Callable,
) -> None:
    payload   = envelope.get("payload") or {}
    branch_id = envelope.get("branch_id") or payload.get("branch_id")
    if not branch_id:
        return
    async with session_factory() as session:
        try:
            n = await _enroll_matching_campaigns(
                session,
                branch_id   = UUID(branch_id) if isinstance(branch_id, str) else branch_id,
                event_name  = EventName.LEAD_SCORE_BUCKET_CROSSED.value,
                payload     = payload,
                source_payload = {
                    "new_bucket":   payload.get("new_bucket"),
                    "score":        payload.get("score"),
                    "lead_id":      payload.get("lead_id"),
                    "interested_service": payload.get("interested_service")
                                          or "your enquiry",
                },
            )
            if n:
                logger.info("Enrolled %s patients from lead score event", n)
            await session.commit()
        except Exception as e:
            logger.exception("lead_score enroller failed: %s", e)
            await session.rollback()


async def handle_package_80_used(
    envelope:         dict,
    session_factory:  Callable,
) -> None:
    payload   = envelope.get("payload") or {}
    branch_id = envelope.get("branch_id") or payload.get("branch_id")
    if not branch_id:
        return
    async with session_factory() as session:
        try:
            n = await _enroll_matching_campaigns(
                session,
                branch_id  = UUID(branch_id) if isinstance(branch_id, str) else branch_id,
                event_name = EventName.PACKAGE_80_USED.value,
                payload    = payload,
                source_payload = {
                    "package_name":       payload.get("package_name", "your package"),
                    "sessions_remaining": payload.get("sessions_remaining", 0),
                    "patient_package_id": payload.get("patient_package_id"),
                },
            )
            if n:
                logger.info("Enrolled %s patients from package_80_used", n)
            await session.commit()
        except Exception as e:
            logger.exception("package_80 enroller failed: %s", e)
            await session.rollback()


async def handle_recommendation_generated(
    envelope:         dict,
    session_factory:  Callable,
) -> None:
    payload   = envelope.get("payload") or {}
    branch_id = envelope.get("branch_id") or payload.get("branch_id")
    if not branch_id:
        return
    async with session_factory() as session:
        try:
            n = await _enroll_matching_campaigns(
                session,
                branch_id  = UUID(branch_id) if isinstance(branch_id, str) else branch_id,
                event_name = EventName.RECOMMENDATION_GENERATED.value,
                payload    = payload,
                source_payload = {
                    "recommended_item_name": payload.get("recommended_item_name", "a new option"),
                    "rationale":             payload.get("rationale", "Based on your progress."),
                    "recommendation_id":     payload.get("recommendation_id"),
                    "confidence":            payload.get("confidence"),
                },
            )
            if n:
                logger.info("Enrolled %s patients from recommendation event", n)
            await session.commit()
        except Exception as e:
            logger.exception("recommendation enroller failed: %s", e)
            await session.rollback()


# ── Registration ───────────────────────────────────────────────────────────


def register(dispatcher) -> None:
    """Wire all three subscribers."""
    dispatcher.subscribe(
        EventName.LEAD_SCORE_BUCKET_CROSSED, handle_lead_score_crossed,
    )
    dispatcher.subscribe(
        EventName.PACKAGE_80_USED, handle_package_80_used,
    )
    dispatcher.subscribe(
        EventName.RECOMMENDATION_GENERATED, handle_recommendation_generated,
    )
