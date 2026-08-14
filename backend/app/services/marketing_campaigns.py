"""
Marketing campaigns service (S16-07).

CRUD + lifecycle (activate / pause / archive) + audience materialisation
for segments and static lists.

Why a service module vs putting logic in the router
---------------------------------------------------
Two reasons:
  1. The activate/pause transitions need to wake/sleep the enrollment
     engine — that's policy, not HTTP.
  2. The same operations are used by tests, the Beat refresh task, and
     potentially a future bulk-edit admin tool. One source of truth.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Iterable, Optional
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.marketing import (
    CampaignEnrollment, MarketingCampaign, MarketingSegment,
    MarketingStaticList, MarketingStaticListMember,
)
from app.db.models.patient import Patient
from app.services.marketing_segments import (
    SegmentEvaluationError, count_segment, evaluate_segment, validate_rules,
)

logger = logging.getLogger(__name__)


# ── Segments ───────────────────────────────────────────────────────────────


async def create_segment(
    session:    AsyncSession,
    *,
    branch_id:  UUID,
    name:       str,
    description: Optional[str],
    rules:      list[dict],
    created_by: Optional[UUID],
) -> MarketingSegment:
    validate_rules(rules)
    seg = MarketingSegment(
        branch_id   = branch_id,
        name        = name,
        description = description,
        rules       = rules,
        created_by  = created_by,
    )
    session.add(seg)
    await session.flush()
    return seg


async def update_segment(
    session: AsyncSession,
    seg:     MarketingSegment,
    *,
    name:        Optional[str] = None,
    description: Optional[str] = None,
    rules:       Optional[list[dict]] = None,
    is_archived: Optional[bool] = None,
) -> MarketingSegment:
    if name is not None:
        seg.name = name
    if description is not None:
        seg.description = description
    if rules is not None:
        validate_rules(rules)
        seg.rules = rules
    if is_archived is not None:
        seg.is_archived = is_archived
    await session.flush()
    return seg


async def preview_segment(
    session: AsyncSession,
    seg:     MarketingSegment,
    *,
    sample_size: int = 10,
) -> dict:
    """Return member count + first 10 patients matching the segment.

    The sample is ORDER BY id so it's deterministic across calls — staff
    looking at the same segment see the same example patients."""
    count   = await count_segment(session, seg.branch_id, seg.rules)
    sample_ids = await evaluate_segment(
        session, seg.branch_id, seg.rules, limit=sample_size,
    )
    if not sample_ids:
        return {"segment_id": seg.id, "member_count": count, "sample": []}

    rows = (await session.execute(
        select(Patient.id, Patient.hac_code, Patient.first_name, Patient.last_name)
        .where(Patient.id.in_(sample_ids))
        .order_by(Patient.id)
    )).all()
    sample = [
        {
            "id":        str(r[0]),
            "hac_code":  r[1],
            "full_name": f"{r[2]} {r[3]}",
        }
        for r in rows
    ]
    return {"segment_id": seg.id, "member_count": count, "sample": sample}


async def preview_adhoc_rules(
    session:     AsyncSession,
    branch_id:   UUID,
    rules:       list[dict],
    *,
    sample_size: int = 10,
) -> dict:
    """S16.6 — evaluate raw rules without persisting a segment.

    Used by the campaign builder for the "X patients match" live count
    that ticks as the user edits rules. Validates the rules structurally
    first; if invalid, returns {member_count: 0, sample: []} rather than
    raising — the UI prefers a quiet zero while the user is mid-edit.
    """
    try:
        validate_rules(rules)
    except SegmentEvaluationError:
        return {"segment_id": None, "member_count": 0, "sample": []}

    count = await count_segment(session, branch_id, rules)
    if count == 0 or sample_size == 0:
        return {"segment_id": None, "member_count": count, "sample": []}

    sample_ids = await evaluate_segment(
        session, branch_id, rules, limit=sample_size,
    )
    if not sample_ids:
        return {"segment_id": None, "member_count": count, "sample": []}

    from app.db.models.patient import Patient as _Patient
    rows = (await session.execute(
        select(_Patient.id, _Patient.hac_code, _Patient.first_name, _Patient.last_name)
        .where(_Patient.id.in_(sample_ids))
        .order_by(_Patient.id)
    )).all()
    sample = [
        {
            "id":        str(r[0]),
            "hac_code":  r[1],
            "full_name": f"{r[2]} {r[3]}",
        }
        for r in rows
    ]
    return {"segment_id": None, "member_count": count, "sample": sample}


# ── Static lists ───────────────────────────────────────────────────────────


async def create_static_list(
    session:     AsyncSession,
    *,
    branch_id:   UUID,
    name:        str,
    description: Optional[str],
    created_by:  Optional[UUID],
) -> MarketingStaticList:
    lst = MarketingStaticList(
        branch_id    = branch_id,
        name         = name,
        description  = description,
        created_by   = created_by,
        member_count = 0,
    )
    session.add(lst)
    await session.flush()
    return lst


async def add_members(
    session:     AsyncSession,
    lst:         MarketingStaticList,
    patient_ids: Iterable[UUID],
) -> int:
    """Add patients to a static list. Returns the new total member_count.

    Patients are filtered to the list's branch to prevent cross-branch
    membership. Dedup is handled by the composite PK on the join table —
    inserting an existing pair raises IntegrityError, which we swallow
    per pair via INSERT ... ON CONFLICT DO NOTHING (raw SQL because the
    SQLAlchemy bulk API doesn't expose ON CONFLICT cleanly).
    """
    ids = list(patient_ids)
    if not ids:
        return lst.member_count

    # Branch-scope filter — never add a patient outside this list's branch.
    in_branch = (await session.execute(
        select(Patient.id).where(
            Patient.id.in_(ids),
            Patient.branch_id == lst.branch_id,
            Patient.is_active.is_(True),
        )
    )).all()
    valid_ids = [r[0] for r in in_branch]
    if not valid_ids:
        return lst.member_count

    from sqlalchemy.dialects.postgresql import insert as pg_insert
    stmt = pg_insert(MarketingStaticListMember).values(
        [{"list_id": lst.id, "patient_id": pid} for pid in valid_ids]
    ).on_conflict_do_nothing(index_elements=["list_id", "patient_id"])
    await session.execute(stmt)

    # Refresh the count — single COUNT is cheaper than tracking insert
    # success count across the ON CONFLICT DO NOTHING ambiguity.
    from sqlalchemy import func as _f
    new_count = (await session.execute(
        select(_f.count())
        .select_from(MarketingStaticListMember)
        .where(MarketingStaticListMember.list_id == lst.id)
    )).scalar_one()
    lst.member_count = int(new_count or 0)
    return lst.member_count


async def list_members(
    session: AsyncSession,
    lst:     MarketingStaticList,
) -> list[UUID]:
    rows = (await session.execute(
        select(MarketingStaticListMember.patient_id)
        .where(MarketingStaticListMember.list_id == lst.id)
    )).all()
    return [r[0] for r in rows]


# ── Campaigns ──────────────────────────────────────────────────────────────


async def create_campaign(
    session:    AsyncSession,
    *,
    branch_id:  UUID,
    created_by: Optional[UUID],
    payload:    dict,
) -> MarketingCampaign:
    """Insert a DRAFT campaign. The router validates the payload via the
    Pydantic CampaignCreate schema before calling this — we re-do
    light structural checks here as a defense-in-depth, but skip the
    schema-level validation that already ran.
    """
    # Audience ref must exist + belong to branch
    aud_kind = payload["audience_kind"]
    aud_ref  = payload.get("audience_ref_id")
    if aud_kind == "SEGMENT":
        seg = await session.get(MarketingSegment, aud_ref)
        if not seg or seg.branch_id != branch_id:
            raise ValueError("segment not found in branch")
    elif aud_kind == "STATIC_LIST":
        lst = await session.get(MarketingStaticList, aud_ref)
        if not lst or lst.branch_id != branch_id:
            raise ValueError("static list not found in branch")
    # TRIGGER_ONLY needs no audience pre-existence check

    campaign = MarketingCampaign(
        branch_id          = branch_id,
        name               = payload["name"],
        description        = payload.get("description"),
        status             = "DRAFT",
        audience_kind      = aud_kind,
        audience_ref_id    = aud_ref,
        trigger_kind       = payload["trigger_kind"],
        trigger_config     = payload.get("trigger_config", {}),
        steps              = [_step_to_dict(s) for s in payload["steps"]],
        max_per_day        = payload.get("max_per_day", 500),
        quiet_hours_start  = payload.get("quiet_hours_start", 9),
        quiet_hours_end    = payload.get("quiet_hours_end", 21),
        throttle_days      = payload.get("throttle_days", 14),
        start_at           = payload.get("start_at"),
        end_at             = payload.get("end_at"),
        created_by         = created_by,
    )
    session.add(campaign)
    await session.flush()
    return campaign


def _step_to_dict(step) -> dict:
    """Accept either a pydantic CampaignStep or a plain dict."""
    if hasattr(step, "model_dump"):
        return step.model_dump()
    return dict(step)


async def update_campaign(
    session:  AsyncSession,
    campaign: MarketingCampaign,
    *,
    payload:  dict,
) -> MarketingCampaign:
    """Patch a campaign. Lifecycle changes (status) go through
    ``activate_campaign`` / ``pause_campaign`` / ``archive_campaign``,
    not here."""
    for k in ("name", "description", "max_per_day", "quiet_hours_start",
              "quiet_hours_end", "throttle_days", "end_at"):
        if k in payload and payload[k] is not None:
            setattr(campaign, k, payload[k])
    await session.flush()
    return campaign


async def activate_campaign(
    session:  AsyncSession,
    campaign: MarketingCampaign,
) -> MarketingCampaign:
    """DRAFT/PAUSED → ACTIVE. Idempotent."""
    if campaign.status == "ARCHIVED":
        raise ValueError("Cannot activate an archived campaign")
    campaign.status = "ACTIVE"
    if campaign.start_at is None:
        campaign.start_at = datetime.now(timezone.utc)
    await session.flush()
    return campaign


async def pause_campaign(
    session:  AsyncSession,
    campaign: MarketingCampaign,
) -> MarketingCampaign:
    if campaign.status == "ARCHIVED":
        raise ValueError("Cannot pause an archived campaign")
    campaign.status = "PAUSED"
    await session.flush()
    return campaign


async def archive_campaign(
    session:  AsyncSession,
    campaign: MarketingCampaign,
) -> MarketingCampaign:
    """Archive + stop all IN_PROGRESS enrollments."""
    campaign.status = "ARCHIVED"
    now = datetime.now(timezone.utc)
    await session.execute(
        update(CampaignEnrollment)
        .where(
            CampaignEnrollment.campaign_id == campaign.id,
            CampaignEnrollment.status == "IN_PROGRESS",
        )
        .values(status="STOPPED", stopped_at=now, stop_reason="campaign_archived")
    )
    await session.flush()
    return campaign


# ── S16.6 — Clone ──────────────────────────────────────────────────────────


async def clone_campaign(
    session:    AsyncSession,
    src:        MarketingCampaign,
    *,
    new_name:   Optional[str] = None,
    created_by: Optional[UUID] = None,
) -> MarketingCampaign:
    """Duplicate a campaign as a fresh DRAFT.

    Copies: name (with "(copy)" suffix unless overridden), description,
    audience config, trigger config, steps, sending policy. Does NOT
    copy: status (always DRAFT), start_at/end_at (cleared), enrollments
    or sends (each clone starts fresh), created_by (set to the cloner).

    The clone shares the audience reference (segment_id / list_id) with
    the source — i.e. both campaigns point at the same segment, not a
    copy of it. Editing the segment affects both. Staff who want fully-
    independent audiences should clone the segment too via the UI.
    """
    clone = MarketingCampaign(
        branch_id          = src.branch_id,
        name               = new_name or f"{src.name} (copy)",
        description        = src.description,
        status             = "DRAFT",
        audience_kind      = src.audience_kind,
        audience_ref_id    = src.audience_ref_id,
        trigger_kind       = src.trigger_kind,
        trigger_config     = dict(src.trigger_config or {}),
        steps              = [dict(s) for s in (src.steps or [])],
        max_per_day        = src.max_per_day,
        quiet_hours_start  = src.quiet_hours_start,
        quiet_hours_end    = src.quiet_hours_end,
        throttle_days      = src.throttle_days,
        start_at           = None,
        end_at             = None,
        created_by         = created_by,
    )
    session.add(clone)
    await session.flush()
    return clone
