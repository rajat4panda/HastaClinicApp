"""
Lead CRM routers — S4.4 (staff) + S4.5 (public intake).

  public_leads_router  — POST /api/v1/public/leads  (rate-limited, no auth)
                       Used by ad landing pages, Meta lead forms, partners

  staff_leads_router   — full CRUD + pipeline operations under /api/v1/leads
                       Requires authenticated staff user
"""
# Note: NO `from __future__ import annotations` here — same Pydantic/slowapi
# interaction bug that bit the GDPR router would bite this one.

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.limiter import limiter
from app.db.models.user import User
from app.schemas.lead import (
    LeadActivityCreate,
    LeadActivityOut,
    LeadConvertToPatient,
    LeadCreate,
    LeadDetailOut,
    LeadMarkLost,
    LeadOut,
    LeadPipelineCount,
    LeadPipelineSummary,
    LeadStageTransition,
    LeadUpdate,
    PublicLeadCreate,
)
from app.services.lead_service import LeadError, LeadService
from app.schemas.allocation import BulkAssignBody, BulkAssignResult, LeadAssignBody  # S17-A
from app.services.allocation_service import AllocationError, AllocationService       # S17-A


# ─── Public intake ──────────────────────────────────────────────────────────


public_leads_router = APIRouter(
    prefix="/public",
    tags=["public-leads"],
)


@public_leads_router.post(
    "/leads",
    response_model=LeadOut,
    status_code=status.HTTP_201_CREATED,
    summary="Public lead intake (no auth) — for ad landing pages",
)
@limiter.limit("10/hour")
async def public_create_lead(
    request: Request,
    body: PublicLeadCreate,
    db: AsyncSession = Depends(get_db),
) -> LeadOut:
    svc = LeadService(db)
    branch_id = await svc.resolve_branch_by_code(body.branch_code)
    lead, created = await svc.create_lead(
        full_name = body.full_name,
        phone     = body.phone,
        email     = body.email,
        branch_id = branch_id,
        source    = body.source,
        utm_source   = body.utm_source,
        utm_medium   = body.utm_medium,
        utm_campaign = body.utm_campaign,
        utm_term     = body.utm_term,
        utm_content  = body.utm_content,
        gclid        = body.gclid,
        fbclid       = body.fbclid,
        fbp          = body.fbp,
        fbc          = body.fbc,
        referrer     = body.referrer,
        landing_url  = body.landing_url,
        interested_service_ids = body.interested_service_ids,
        notes     = body.notes,
        actor_user_id = None,   # no authenticated user
    )
    # Return 201 either way — duplicate detection is a feature, not an error.
    # The created flag is observable via creation timestamp if needed.
    return LeadOut.model_validate(lead)


# ─── Staff CRUD ─────────────────────────────────────────────────────────────


staff_leads_router = APIRouter(
    prefix="/leads",
    tags=["leads"],
)


def _require_staff(current_user: User = Depends(get_current_user)) -> User:
    """Any authenticated staff member can use lead routes. The pipeline is
    a clinic-wide shared resource; gating per role makes more sense at the
    UI level than at the API level."""
    if current_user is None or not current_user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    return current_user


def _map_err(exc: LeadError) -> HTTPException:
    msg = str(exc)
    if "not found" in msg:
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)


@staff_leads_router.get(
    "",
    response_model=list[LeadOut],
    summary="List leads (filters: stage, owner, source, branch)",
)
async def list_leads(
    branch_id: Optional[UUID] = Query(default=None),
    stage:     Optional[str]  = Query(default=None),
    owner_id:  Optional[UUID] = Query(default=None),
    source:    Optional[str]  = Query(default=None),
    q:         Optional[str]  = Query(default=None,
                                        description="Name fuzzy search (S8)"),
    sort_by:   str            = Query(default="created_at",
                                        pattern="^(created_at|score)$",
                                        description="S12: sort by created_at (default) or score (DESC, hottest first)"),
    limit:     int = Query(default=50, ge=1, le=200),
    offset:    int = Query(default=0, ge=0),
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> list[LeadOut]:
    svc = LeadService(db)
    # Non-super-admin staff can only see their branch's leads + global (NULL).
    # For simplicity we pass the filter through but the UI is expected to
    # default to the user's branch.
    try:
        leads = await svc.list_leads(
            branch_id=branch_id,
            stage=stage,
            owner_id=owner_id,
            source=source,
            q=q,
            sort_by=sort_by,
            limit=limit,
            offset=offset,
        )
    except LeadError as exc:
        raise _map_err(exc)
    return [LeadOut.model_validate(le) for le in leads]


@staff_leads_router.get(
    "/pipeline",
    response_model=LeadPipelineSummary,
    summary="Aggregate count of leads in each pipeline stage",
)
async def lead_pipeline(
    branch_id: Optional[UUID] = Query(default=None),
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> LeadPipelineSummary:
    svc = LeadService(db)
    counts = await svc.pipeline_summary(branch_id=branch_id)
    return LeadPipelineSummary(
        counts=[LeadPipelineCount(stage=k, count=v) for k, v in counts.items()],
        total=sum(counts.values()),
    )


@staff_leads_router.post(
    "",
    response_model=LeadOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a lead (e.g. from a walk-in enquiry at front desk)",
)
async def staff_create_lead(
    body: LeadCreate,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> LeadOut:
    svc = LeadService(db)
    branch_id = body.branch_id or current_user.branch_id
    try:
        lead, _ = await svc.create_lead(
            full_name = body.full_name,
            phone     = body.phone,
            email     = body.email,
            branch_id = branch_id,
            source    = body.source,
            owner_id  = body.owner_id,
            interested_service_ids = body.interested_service_ids,
            notes     = body.notes,
            actor_user_id = current_user.id,
        )
    except LeadError as exc:
        raise _map_err(exc)
    return LeadOut.model_validate(lead)


@staff_leads_router.get(
    "/{lead_id}",
    response_model=LeadDetailOut,
    summary="Lead detail with activity log",
)
async def get_lead(
    lead_id: UUID,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> LeadDetailOut:
    svc = LeadService(db)
    lead = await svc.get_lead(lead_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="lead not found")
    # SQLAlchemy lazy="dynamic" or default lazy loading might not preload
    # activities; we force a refresh of the relationship.
    await db.refresh(lead, attribute_names=["activities"])
    return LeadDetailOut.model_validate(lead)


@staff_leads_router.patch(
    "/{lead_id}",
    response_model=LeadOut,
    summary="Update lead fields (name, email, owner, notes, ...)",
)
async def update_lead(
    lead_id: UUID,
    body: LeadUpdate,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> LeadOut:
    svc = LeadService(db)
    try:
        lead = await svc.update_lead(
            lead_id,
            actor_user_id=current_user.id,
            **body.model_dump(exclude_unset=True),
        )
    except LeadError as exc:
        raise _map_err(exc)
    return LeadOut.model_validate(lead)


@staff_leads_router.post(
    "/{lead_id}/transition",
    response_model=LeadOut,
    summary="Move a lead through the pipeline (NEW → CONTACTED → QUALIFIED → CONSULTED)",
)
async def transition_lead(
    lead_id: UUID,
    body: LeadStageTransition,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> LeadOut:
    svc = LeadService(db)
    try:
        lead = await svc.transition_stage(
            lead_id,
            new_stage=body.new_stage,
            actor_user_id=current_user.id,
            summary=body.summary,
        )
    except LeadError as exc:
        raise _map_err(exc)
    return LeadOut.model_validate(lead)


@staff_leads_router.post(
    "/{lead_id}/lost",
    response_model=LeadOut,
    summary="Mark lead as LOST with a reason (terminal stage)",
)
async def mark_lead_lost(
    lead_id: UUID,
    body: LeadMarkLost,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> LeadOut:
    svc = LeadService(db)
    try:
        lead = await svc.mark_lost(
            lead_id,
            reason=body.reason,
            notes=body.notes,
            actor_user_id=current_user.id,
        )
    except LeadError as exc:
        raise _map_err(exc)
    return LeadOut.model_validate(lead)


@staff_leads_router.post(
    "/{lead_id}/convert",
    response_model=LeadDetailOut,
    summary="Convert lead to a Patient (marks WON in same transaction)",
)
async def convert_lead(
    lead_id: UUID,
    body: LeadConvertToPatient,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> LeadDetailOut:
    svc = LeadService(db)
    try:
        lead, _patient = await svc.convert_to_patient(
            lead_id,
            branch_id=body.branch_id,
            first_name=body.first_name,
            last_name=body.last_name,
            dob=body.dob,
            gender=body.gender,
            address=body.address,
            medical_history=body.medical_history,
            actor_user_id=current_user.id,
        )
    except LeadError as exc:
        raise _map_err(exc)
    await db.refresh(lead, attribute_names=["activities"])
    return LeadDetailOut.model_validate(lead)


@staff_leads_router.post(
    "/{lead_id}/activities",
    response_model=LeadActivityOut,
    status_code=status.HTTP_201_CREATED,
    summary="Log a touch on a lead (call, WhatsApp, email, note)",
)
async def add_lead_activity(
    lead_id: UUID,
    body: LeadActivityCreate,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> LeadActivityOut:
    svc = LeadService(db)
    try:
        activity = await svc.add_activity(
            lead_id,
            activity_type=body.activity_type,
            channel=body.channel,
            summary=body.summary,
            actor_user_id=current_user.id,
        )
    except LeadError as exc:
        raise _map_err(exc)
    return LeadActivityOut.model_validate(activity)


# ─── S17-A: manual + bulk assignment ─────────────────────────────────────────
# Any staff member may assign — same policy as the rest of the lead routes
# (_require_staff): the pipeline is a clinic-wide shared resource and front
# desk routinely hands enquiries to counselors.


@staff_leads_router.post(
    "/bulk-assign",
    response_model=BulkAssignResult,
    summary="Assign many leads to one user, or distribute across a user list",
)
async def bulk_assign_leads(
    body: BulkAssignBody,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> BulkAssignResult:
    svc = AllocationService(db)
    try:
        result = await svc.bulk_assign(
            body.lead_ids,
            owner_id=body.owner_id,
            user_ids=body.user_ids,
            actor_user_id=current_user.id,
        )
    except AllocationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return BulkAssignResult(**result)


@staff_leads_router.post(
    "/{lead_id}/assign",
    response_model=LeadOut,
    summary="Set or clear a lead's owner (owner_id=null unassigns)",
)
async def assign_lead(
    lead_id: UUID,
    body: LeadAssignBody,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> LeadOut:
    svc = AllocationService(db)
    try:
        lead = await svc.assign_lead(lead_id, body.owner_id,
                                     actor_user_id=current_user.id)
    except AllocationError as exc:
        code = (status.HTTP_404_NOT_FOUND if "not found" in str(exc)
                else status.HTTP_400_BAD_REQUEST)
        raise HTTPException(status_code=code, detail=str(exc))
    return LeadOut.model_validate(lead)
