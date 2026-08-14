"""
Consent router — P3-16.

Endpoints
---------
POST   /api/v1/consents
GET    /api/v1/consents/{id}
GET    /api/v1/consents/{id}/signature        → PNG
GET    /api/v1/consents/{id}/pdf              → PDF (409 while rendering)
GET    /api/v1/consents/patient/{patient_id}  → list
GET    /api/v1/consents/templates             → catalogue

All endpoints are branch-scoped via ``get_branch_id`` — Super Admin can
switch branches via the ``X-Branch-Id`` header, same pattern as every
other staff route in the codebase.
"""
from __future__ import annotations

from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.user import User

from .schemas import (
    ConsentKind,
    ConsentListResponse,
    ConsentResponse,
    ConsentTemplateInfo,
    CreateConsentRequest,
)
from .service import CREATE_ROLES, READ_ROLES, ConsentService
from .templates import list_templates


router = APIRouter(prefix="/consents", tags=["Consents"])

SessionDep  = Annotated[AsyncSession, Depends(get_db)]
BranchIdDep = Annotated[UUID,         Depends(get_branch_id)]
CurrentUser = Annotated[User,         Depends(get_current_user)]


def _svc(session: SessionDep) -> ConsentService:
    return ConsentService(session)


# ── Templates catalogue ───────────────────────────────────────────────────────


@router.get(
    "/templates",
    response_model=list[ConsentTemplateInfo],
    dependencies=[Depends(require_roles(*READ_ROLES))],
    summary="List consent templates available for signing",
)
async def get_templates() -> list[ConsentTemplateInfo]:
    return [
        ConsentTemplateInfo(
            code=t.code, kind=ConsentKind(t.kind.value),
            title=t.title, summary=t.summary,
        )
        for t in list_templates()
    ]


# ── Create consent ────────────────────────────────────────────────────────────


@router.post(
    "",
    response_model=ConsentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*CREATE_ROLES))],
    summary="Capture a signed per-treatment consent",
)
async def create_consent(
    body:         CreateConsentRequest,
    request:      Request,
    branch_id:    BranchIdDep,
    current_user: CurrentUser,
    svc:          ConsentService = Depends(_svc),
    user_agent:   Optional[str]  = Header(default=None, alias="User-Agent"),
) -> ConsentResponse:
    # Trust the reverse proxy for client IP (we already run behind nginx).
    # Fall back to request.client to keep local dev working without headers.
    xff = request.headers.get("x-forwarded-for", "")
    client_ip = (xff.split(",")[0].strip() if xff else None) \
        or (request.client.host if request.client else None)

    return await svc.create_consent(
        branch_id    = branch_id,
        current_user = current_user,
        payload      = body,
        ip_address   = client_ip,
        user_agent   = user_agent,
    )


# ── Read / list consents ──────────────────────────────────────────────────────


@router.get(
    "/patient/{patient_id}",
    response_model=ConsentListResponse,
    dependencies=[Depends(require_roles(*READ_ROLES))],
    summary="List consents signed by a patient",
)
async def list_patient_consents(
    patient_id: UUID,
    branch_id:  BranchIdDep,
    svc:        ConsentService = Depends(_svc),
    kind:       Optional[ConsentKind] = Query(default=None),
    limit:      int = Query(default=50, ge=1, le=200),
    offset:     int = Query(default=0,  ge=0),
) -> ConsentListResponse:
    items, total = await svc.list_by_patient(
        patient_id = patient_id,
        branch_id  = branch_id,
        kind       = kind,
        limit      = limit,
        offset     = offset,
    )
    return ConsentListResponse(items=items, total=total)


@router.get(
    "/{consent_id}",
    response_model=ConsentResponse,
    dependencies=[Depends(require_roles(*READ_ROLES))],
    summary="Fetch a single consent record",
)
async def get_consent(
    consent_id: UUID,
    branch_id:  BranchIdDep,
    svc:        ConsentService = Depends(_svc),
) -> ConsentResponse:
    return await svc.get(consent_id, branch_id)


# ── File serving (signature + rendered PDF) ───────────────────────────────────


@router.get(
    "/{consent_id}/signature",
    dependencies=[Depends(require_roles(*READ_ROLES))],
    summary="Fetch the signature image for a consent",
)
async def get_signature(
    consent_id: UUID,
    branch_id:  BranchIdDep,
    svc:        ConsentService = Depends(_svc),
) -> FileResponse:
    path = await svc.signature_path(consent_id, branch_id)
    # Short cache TTL — the file is immutable but we never want a stale
    # cached response to outlive a role-change on the user.
    return FileResponse(
        path,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=60"},
    )


@router.get(
    "/{consent_id}/pdf",
    dependencies=[Depends(require_roles(*READ_ROLES))],
    summary="Fetch the rendered consent PDF (409 while still rendering)",
)
async def get_consent_pdf(
    consent_id: UUID,
    branch_id:  BranchIdDep,
    svc:        ConsentService = Depends(_svc),
) -> FileResponse:
    path = await svc.pdf_path(consent_id, branch_id)
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"consent-{consent_id}.pdf",
        headers={"Cache-Control": "private, max-age=60"},
    )
