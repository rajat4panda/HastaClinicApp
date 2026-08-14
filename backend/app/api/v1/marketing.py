"""
Marketing automation — HTTP router (S16-11).

Endpoints:

Segments
  GET    /branches/{bid}/marketing/segments
  POST   /branches/{bid}/marketing/segments
  GET    /marketing/segments/{sid}
  PATCH  /marketing/segments/{sid}
  GET    /marketing/segments/{sid}/preview

Static lists
  GET    /branches/{bid}/marketing/lists
  POST   /branches/{bid}/marketing/lists
  POST   /marketing/lists/{lid}/members
  GET    /marketing/lists/{lid}/members

Campaigns
  GET    /branches/{bid}/marketing/campaigns
  POST   /branches/{bid}/marketing/campaigns
  GET    /marketing/campaigns/{cid}
  PATCH  /marketing/campaigns/{cid}
  POST   /marketing/campaigns/{cid}/activate
  POST   /marketing/campaigns/{cid}/pause
  POST   /marketing/campaigns/{cid}/archive
  GET    /marketing/campaigns/{cid}/performance

Templates
  GET    /marketing/templates

Authorisation
-------------
All write endpoints require BRANCH_MGR or SUPER_ADMIN. Reads available
to any branch staff member.
"""
from __future__ import annotations

from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.db.models.marketing import (
    CampaignConversion, CampaignEngagement, CampaignEnrollment, CampaignSend,
    MarketingCampaign, MarketingSegment, MarketingStaticList,
)
from app.db.models.user import User, UserRole
from app.schemas.marketing import (
    CampaignCreate, CampaignPerformance, CampaignResponse, CampaignUpdate,
    SegmentCreate, SegmentPreview, SegmentPreviewRequest,
    SegmentResponse, SegmentUpdate,
    StaticListAddMembers, StaticListCreate, StaticListResponse,
)
from app.services import marketing_campaigns as mc_svc
from app.services.marketing_templates import list_templates

router = APIRouter(prefix="/marketing", tags=["Marketing"])
branch_router = APIRouter(prefix="/branches", tags=["Marketing"])

DbDep      = Annotated[AsyncSession, Depends(get_db)]
UserDep    = Annotated[User,         Depends(get_current_user)]
ManagerDep = Annotated[User,         Depends(require_roles(UserRole.BRANCH_MGR, UserRole.SUPER_ADMIN))]


# ── Branch-scope guard ────────────────────────────────────────────────────


def _check_branch_access(user: User, branch_id: UUID) -> None:
    if user.role == UserRole.SUPER_ADMIN:
        return
    if user.branch_id != branch_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Branch access denied",
        )


# ── Segments ──────────────────────────────────────────────────────────────


@branch_router.get(
    "/{branch_id}/marketing/segments",
    response_model=list[SegmentResponse],
)
async def list_segments(branch_id: UUID, user: UserDep, db: DbDep):
    _check_branch_access(user, branch_id)
    rows = (await db.execute(
        select(MarketingSegment)
        .where(MarketingSegment.branch_id == branch_id,
               MarketingSegment.is_archived.is_(False))
        .order_by(MarketingSegment.created_at.desc())
    )).scalars().all()
    return list(rows)


@branch_router.post(
    "/{branch_id}/marketing/segments",
    response_model=SegmentResponse, status_code=201,
)
async def create_segment(
    branch_id: UUID,
    payload:   SegmentCreate,
    user:      ManagerDep,
    db:        DbDep,
):
    _check_branch_access(user, branch_id)
    try:
        seg = await mc_svc.create_segment(
            db,
            branch_id   = branch_id,
            name        = payload.name,
            description = payload.description,
            rules       = [r.model_dump() for r in payload.rules],
            created_by  = user.id,
        )
        await db.commit()
        return seg
    except ValueError as e:
        await db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@branch_router.post(
    "/{branch_id}/marketing/segments/preview",
    response_model=SegmentPreview,
)
async def preview_segment_rules(
    branch_id: UUID,
    payload:   SegmentPreviewRequest,
    user:      UserDep,
    db:        DbDep,
):
    """S16.6 — ad-hoc segment preview against unsaved rules.

    Powers the live "X patients match" count in the segment editor.
    Returns segment_id=None because nothing is persisted. Reads are
    open to any branch staff (not just managers) — exploring the
    audience is a low-stakes action.
    """
    _check_branch_access(user, branch_id)
    return await mc_svc.preview_adhoc_rules(
        db, branch_id,
        rules       = [r.model_dump() for r in payload.rules],
        sample_size = payload.sample_size,
    )


@router.get("/segments/{segment_id}", response_model=SegmentResponse)
async def get_segment(segment_id: UUID, user: UserDep, db: DbDep):
    seg = await db.get(MarketingSegment, segment_id)
    if seg is None:
        raise HTTPException(status_code=404, detail="Segment not found")
    _check_branch_access(user, seg.branch_id)
    return seg


@router.patch("/segments/{segment_id}", response_model=SegmentResponse)
async def update_segment(
    segment_id: UUID,
    payload:    SegmentUpdate,
    user:       ManagerDep,
    db:         DbDep,
):
    seg = await db.get(MarketingSegment, segment_id)
    if seg is None:
        raise HTTPException(status_code=404, detail="Segment not found")
    _check_branch_access(user, seg.branch_id)
    try:
        await mc_svc.update_segment(
            db, seg,
            name=payload.name, description=payload.description,
            rules=[r.model_dump() for r in payload.rules] if payload.rules else None,
            is_archived=payload.is_archived,
        )
        await db.commit()
        return seg
    except ValueError as e:
        await db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/segments/{segment_id}/preview", response_model=SegmentPreview)
async def preview_segment(segment_id: UUID, user: UserDep, db: DbDep):
    seg = await db.get(MarketingSegment, segment_id)
    if seg is None:
        raise HTTPException(status_code=404, detail="Segment not found")
    _check_branch_access(user, seg.branch_id)
    return await mc_svc.preview_segment(db, seg)


# ── Static lists ──────────────────────────────────────────────────────────


@branch_router.get(
    "/{branch_id}/marketing/lists",
    response_model=list[StaticListResponse],
)
async def list_static_lists(branch_id: UUID, user: UserDep, db: DbDep):
    _check_branch_access(user, branch_id)
    rows = (await db.execute(
        select(MarketingStaticList)
        .where(MarketingStaticList.branch_id == branch_id)
        .order_by(MarketingStaticList.created_at.desc())
    )).scalars().all()
    return list(rows)


@branch_router.post(
    "/{branch_id}/marketing/lists",
    response_model=StaticListResponse, status_code=201,
)
async def create_static_list(
    branch_id: UUID,
    payload:   StaticListCreate,
    user:      ManagerDep,
    db:        DbDep,
):
    _check_branch_access(user, branch_id)
    lst = await mc_svc.create_static_list(
        db,
        branch_id   = branch_id,
        name        = payload.name,
        description = payload.description,
        created_by  = user.id,
    )
    await db.commit()
    return lst


@router.post("/lists/{list_id}/members", response_model=StaticListResponse)
async def add_members_to_list(
    list_id: UUID,
    payload: StaticListAddMembers,
    user:    ManagerDep,
    db:      DbDep,
):
    lst = await db.get(MarketingStaticList, list_id)
    if lst is None:
        raise HTTPException(status_code=404, detail="List not found")
    _check_branch_access(user, lst.branch_id)
    await mc_svc.add_members(db, lst, payload.patient_ids)
    await db.commit()
    return lst


@router.get("/lists/{list_id}/members")
async def get_list_members(list_id: UUID, user: UserDep, db: DbDep):
    lst = await db.get(MarketingStaticList, list_id)
    if lst is None:
        raise HTTPException(status_code=404, detail="List not found")
    _check_branch_access(user, lst.branch_id)
    ids = await mc_svc.list_members(db, lst)
    return {"list_id": list_id, "member_count": len(ids),
            "patient_ids": [str(i) for i in ids]}


# ── Campaigns ─────────────────────────────────────────────────────────────


@branch_router.get(
    "/{branch_id}/marketing/campaigns",
    response_model=list[CampaignResponse],
)
async def list_campaigns(branch_id: UUID, user: UserDep, db: DbDep):
    _check_branch_access(user, branch_id)
    rows = (await db.execute(
        select(MarketingCampaign)
        .where(MarketingCampaign.branch_id == branch_id)
        .order_by(MarketingCampaign.created_at.desc())
    )).scalars().all()
    return list(rows)


@branch_router.post(
    "/{branch_id}/marketing/campaigns",
    response_model=CampaignResponse, status_code=201,
)
async def create_campaign(
    branch_id: UUID,
    payload:   CampaignCreate,
    user:      ManagerDep,
    db:        DbDep,
):
    _check_branch_access(user, branch_id)
    try:
        c = await mc_svc.create_campaign(
            db,
            branch_id  = branch_id,
            created_by = user.id,
            payload    = payload.model_dump(),
        )
        await db.commit()
        return c
    except ValueError as e:
        await db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/campaigns/{campaign_id}", response_model=CampaignResponse)
async def get_campaign(campaign_id: UUID, user: UserDep, db: DbDep):
    c = await db.get(MarketingCampaign, campaign_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    _check_branch_access(user, c.branch_id)
    return c


@router.patch("/campaigns/{campaign_id}", response_model=CampaignResponse)
async def update_campaign(
    campaign_id: UUID,
    payload:     CampaignUpdate,
    user:        ManagerDep,
    db:          DbDep,
):
    c = await db.get(MarketingCampaign, campaign_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    _check_branch_access(user, c.branch_id)
    await mc_svc.update_campaign(db, c, payload=payload.model_dump(exclude_unset=True))
    await db.commit()
    return c


@router.post("/campaigns/{campaign_id}/activate", response_model=CampaignResponse)
async def activate_campaign(campaign_id: UUID, user: ManagerDep, db: DbDep):
    c = await db.get(MarketingCampaign, campaign_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    _check_branch_access(user, c.branch_id)
    try:
        await mc_svc.activate_campaign(db, c)
        await db.commit()
        return c
    except ValueError as e:
        await db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/campaigns/{campaign_id}/pause", response_model=CampaignResponse)
async def pause_campaign(campaign_id: UUID, user: ManagerDep, db: DbDep):
    c = await db.get(MarketingCampaign, campaign_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    _check_branch_access(user, c.branch_id)
    try:
        await mc_svc.pause_campaign(db, c)
        await db.commit()
        return c
    except ValueError as e:
        await db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/campaigns/{campaign_id}/archive", response_model=CampaignResponse)
async def archive_campaign(campaign_id: UUID, user: ManagerDep, db: DbDep):
    c = await db.get(MarketingCampaign, campaign_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    _check_branch_access(user, c.branch_id)
    await mc_svc.archive_campaign(db, c)
    await db.commit()
    return c


@router.post(
    "/campaigns/{campaign_id}/clone",
    response_model=CampaignResponse, status_code=201,
)
async def clone_campaign(
    campaign_id: UUID, user: ManagerDep, db: DbDep,
):
    """S16.6 — Duplicate a campaign as a DRAFT. Copies steps, audience,
    trigger, and policy. Status, dates, and counters are reset."""
    src = await db.get(MarketingCampaign, campaign_id)
    if src is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    _check_branch_access(user, src.branch_id)
    clone = await mc_svc.clone_campaign(db, src, created_by=user.id)
    await db.commit()
    return clone


class TestSendRequest(BaseModel):
    """S16.6 — body for the test-send endpoint."""
    step_index:  int = Field(..., ge=0, le=4)
    variant_id:  Optional[str] = Field(
        None,
        description="If the step has variants, which one to render. "
                    "Defaults to the first variant.",
    )
    to_channel:  Optional[str] = Field(
        None,
        description="Override the step's channel for this test send "
                    "(useful for previewing the email variant of a "
                    "WhatsApp step before activating).",
    )
    to_user:     bool = Field(
        True,
        description="If true, send to the calling staff member's own "
                    "phone/email. If false, requires explicit to_phone "
                    "or to_email.",
    )
    to_phone:    Optional[str] = None
    to_email:    Optional[str] = None


class TestSendResponse(BaseModel):
    sent:            bool
    channel:         str
    template_key:    str
    variant_id:      Optional[str]
    provider_message_id: Optional[str] = None
    rendered_body:   str
    rendered_subject: Optional[str] = None
    error:           Optional[str] = None


@router.post(
    "/campaigns/{campaign_id}/test-send",
    response_model=TestSendResponse,
)
async def test_send_campaign_step(
    campaign_id: UUID,
    payload:     TestSendRequest,
    user:        ManagerDep,
    db:          DbDep,
):
    """S16.6 — render + send one step of a campaign to a test recipient.

    Useful before activating a campaign:
      * confirms the template renders correctly with the campaign's
        default context
      * confirms the channel credentials are working
      * lets the marketing manager see exactly what a patient would
        see

    Does NOT write a CampaignSend audit row — this is out-of-band and
    must not count against the campaign's analytics. Does NOT bump the
    daily cap.
    """
    c = await db.get(MarketingCampaign, campaign_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    _check_branch_access(user, c.branch_id)

    steps = c.steps or []
    if payload.step_index >= len(steps):
        raise HTTPException(
            status_code=400,
            detail=f"step_index {payload.step_index} out of range (campaign has {len(steps)} steps)",
        )
    step = steps[payload.step_index]

    # Resolve channel + variant + template
    channel = payload.to_channel or step.get("channel")
    variants = step.get("variants") or []
    if not variants:
        raise HTTPException(status_code=400, detail="step has no variants")

    chosen = None
    if payload.variant_id:
        chosen = next((v for v in variants if v.get("variant_id") == payload.variant_id), None)
        if chosen is None:
            raise HTTPException(
                status_code=400,
                detail=f"variant_id {payload.variant_id!r} not found in step",
            )
    else:
        chosen = variants[0]

    template_key = chosen.get("template_key")
    if not template_key:
        raise HTTPException(status_code=400, detail="variant missing template_key")

    # Resolve recipient
    to_phone = payload.to_phone
    to_email = payload.to_email
    if payload.to_user:
        # Staff user — fall back to their own phone/email
        if channel in ("whatsapp", "sms") and not to_phone:
            to_phone = getattr(user, "phone", None)
        if channel == "email" and not to_email:
            to_email = getattr(user, "email", None)

    if channel in ("whatsapp", "sms") and not to_phone:
        raise HTTPException(
            status_code=400,
            detail=f"no recipient phone for {channel} test",
        )
    if channel == "email" and not to_email:
        raise HTTPException(status_code=400, detail="no recipient email for email test")

    # Render
    from app.services.marketing_templates import get_template
    try:
        template = get_template(template_key)
    except KeyError:
        raise HTTPException(
            status_code=400, detail=f"unknown template_key: {template_key!r}",
        )
    if channel not in template.channels:
        raise HTTPException(
            status_code=400,
            detail=f"template {template_key!r} does not support channel {channel!r}",
        )

    # Build a synthetic context — uses defaults from the campaign config
    # plus realistic-but-clearly-test placeholder values for the rest.
    ctx_defaults = (c.trigger_config or {}).get("context_defaults", {})
    ctx = {
        "patient_name":         "[Test recipient]",
        "clinic_name":          "(test)",
        "discount_code":        "TEST",
        "expiry_date":          "31 Dec",
        "last_visit_months":    "8",
        "discount_pct":         "10",
        "interested_service":   "[test service]",
        "package_name":         "[test package]",
        "sessions_remaining":   "1",
        "recommended_item_name": "[test item]",
        "rationale":            "[test rationale]",
        "festival_name":        "[test festival]",
    }
    ctx.update(ctx_defaults)
    msg = template.render(channel, ctx)

    # Send
    from app.config import settings
    from app.comms.clients import SendGridClient, TwilioClient, WABAClient

    try:
        if channel == "whatsapp":
            client = WABAClient(
                token=settings.WABA_ACCESS_TOKEN,
                phone_number_id=settings.WABA_PHONE_NUMBER_ID,
            )
            if template.waba_template_name:
                result = await client.send_template(
                    to=to_phone, template_name=template.waba_template_name,
                    language_code="en",
                )
            else:
                result = await client.send_text(to=to_phone, body=msg.body)
        elif channel == "email":
            client = SendGridClient(
                api_key=settings.SENDGRID_API_KEY,
                from_email=getattr(settings, "SENDGRID_FROM_EMAIL", "noreply@hasta.clinic"),
            )
            result = await client.send_email(
                to=to_email,
                subject=msg.subject or "(test)",
                body=msg.body,
            )
        elif channel == "sms":
            client = TwilioClient(
                account_sid=settings.TWILIO_ACCOUNT_SID,
                auth_token=settings.TWILIO_AUTH_TOKEN,
                from_number=getattr(settings, "TWILIO_FROM_NUMBER", ""),
            )
            result = await client.send_sms(to=to_phone, body=msg.body)
        else:
            raise HTTPException(status_code=400, detail=f"unknown channel {channel!r}")
    except HTTPException:
        raise
    except Exception as e:
        return TestSendResponse(
            sent=False, channel=channel, template_key=template_key,
            variant_id=chosen.get("variant_id"),
            rendered_body=msg.body, rendered_subject=msg.subject,
            error=str(e),
        )

    return TestSendResponse(
        sent=result.success,
        channel=channel,
        template_key=template_key,
        variant_id=chosen.get("variant_id"),
        provider_message_id=result.message_id if result.success else None,
        rendered_body=msg.body,
        rendered_subject=msg.subject,
        error=None if result.success else (result.error or "send failed"),
    )


@router.get(
    "/campaigns/{campaign_id}/performance",
    response_model=CampaignPerformance,
)
async def campaign_performance(campaign_id: UUID, user: UserDep, db: DbDep):
    c = await db.get(MarketingCampaign, campaign_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    _check_branch_access(user, c.branch_id)
    return await _build_performance(db, c)


async def _build_performance(
    db: AsyncSession, c: MarketingCampaign,
) -> CampaignPerformance:
    """Compute the per-campaign rollup. All queries scoped to the
    campaign — no cross-campaign leakage."""
    from sqlalchemy import func as _f

    enrolled = (await db.execute(
        select(_f.count(CampaignEnrollment.id))
        .where(CampaignEnrollment.campaign_id == c.id)
    )).scalar_one() or 0

    sends_total = (await db.execute(
        select(_f.count(CampaignSend.id))
        .where(CampaignSend.campaign_id == c.id)
    )).scalar_one() or 0

    by_status_rows = (await db.execute(
        select(CampaignSend.status, _f.count(CampaignSend.id))
        .where(CampaignSend.campaign_id == c.id)
        .group_by(CampaignSend.status)
    )).all()
    by_status = {r[0]: int(r[1]) for r in by_status_rows}

    by_channel_rows = (await db.execute(
        select(CampaignSend.channel, _f.count(CampaignSend.id))
        .where(CampaignSend.campaign_id == c.id,
               CampaignSend.status == "SENT")
        .group_by(CampaignSend.channel)
    )).all()
    by_channel = {r[0]: int(r[1]) for r in by_channel_rows}

    skip_rows = (await db.execute(
        select(CampaignSend.skip_reason, _f.count(CampaignSend.id))
        .where(CampaignSend.campaign_id == c.id,
               CampaignSend.status == "SKIPPED")
        .group_by(CampaignSend.skip_reason)
    )).all()
    skip_reasons = {(r[0] or "unknown"): int(r[1]) for r in skip_rows}

    eng_rows = (await db.execute(
        select(CampaignEngagement.kind, _f.count(CampaignEngagement.id))
        .join(CampaignSend, CampaignSend.id == CampaignEngagement.send_id)
        .where(CampaignSend.campaign_id == c.id)
        .group_by(CampaignEngagement.kind)
    )).all()
    engagement = {r[0]: int(r[1]) for r in eng_rows}

    conv_row = (await db.execute(
        select(_f.count(CampaignConversion.id),
               _f.coalesce(_f.sum(CampaignConversion.attributed_value), 0))
        .where(CampaignConversion.campaign_id == c.id)
    )).first()
    conversions        = int(conv_row[0] or 0)
    attributed_revenue = float(conv_row[1] or 0)

    # Variant breakdown — keyed "step:variant"
    var_rows = (await db.execute(
        select(
            CampaignSend.step_index,
            CampaignSend.variant_id,
            _f.count(CampaignSend.id),
        )
        .where(
            CampaignSend.campaign_id == c.id,
            CampaignSend.status == "SENT",
            CampaignSend.variant_id.isnot(None),
        )
        .group_by(CampaignSend.step_index, CampaignSend.variant_id)
    )).all()
    variant_breakdown: dict[str, dict[str, int]] = {}
    for step_idx, var_id, n in var_rows:
        variant_breakdown[f"{step_idx}:{var_id}"] = {"sends": int(n)}

    # Fallback chain stats
    fb_attempts = (await db.execute(
        select(_f.count(CampaignSend.id))
        .where(
            CampaignSend.campaign_id == c.id,
            CampaignSend.fallback_from_send_id.isnot(None),
        )
    )).scalar_one() or 0
    fb_succeeded = (await db.execute(
        select(_f.count(CampaignSend.id))
        .where(
            CampaignSend.campaign_id == c.id,
            CampaignSend.fallback_from_send_id.isnot(None),
            CampaignSend.status == "SENT",
        )
    )).scalar_one() or 0

    return CampaignPerformance(
        campaign_id        = c.id,
        enrolled_count     = int(enrolled),
        sends_total        = int(sends_total),
        sends_by_status    = by_status,
        sends_by_channel   = by_channel,
        skip_reasons       = skip_reasons,
        engagement         = engagement,
        conversions        = conversions,
        attributed_revenue = attributed_revenue,
        variant_breakdown  = variant_breakdown,
        fallback_attempts  = int(fb_attempts),
        fallback_succeeded = int(fb_succeeded),
    )


# ── Templates ─────────────────────────────────────────────────────────────


@router.get("/templates")
async def get_templates(user: UserDep):
    """Return all registered marketing templates with their channels and
    required context keys. Used by the campaign-builder UI dropdown."""
    return [
        {
            "key":          t.key,
            "name":         t.name,
            "channels":     sorted(list(t.channels)),
            "required_ctx": sorted(list(t.required_ctx)),
            "waba_template_name": t.waba_template_name,
        }
        for t in list_templates()
    ]
