"""
Clinical API Router — Step 8 additions.

New endpoints:
  POST   /clinical/encounters/{id}/photos            Upload before/after photo
  DELETE /clinical/encounters/{id}/photos            Delete a photo
  GET    /clinical/encounters/{id}/photos            List photos for encounter
  PUT    /clinical/encounters/{id}/body-map          Save body map annotations
  GET    /clinical/photos/{file_path:path}           Serve photo file
  GET    /clinical/templates                         List procedure templates
  GET    /clinical/templates/{code}                  Get template by code

All existing endpoints preserved exactly.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.user import User, UserRole

from .schemas import (
    CreateEncounterRequest,
    CreateTreatmentPlanRequest,
    CreateDentalSittingRequest,
    DeletePhotoRequest,
    DentalSittingResponse,
    EncounterResponse,
    PhotoListResponse,
    PhotoUploadResponse,
    SaveBodyMapRequest,
    SaveSoapNoteRequest,
    SoapNoteResponse,
    TemplateListItem,
    TemplateResponse,
    TreatmentPlanResponse,
    UpdateEncounterStatusRequest,
    UpdatePlanStatusRequest,
    UpdateSittingStatusRequest,
)
from .service import ClinicalService, UPLOADS_ROOT

router = APIRouter(prefix='/clinical', tags=['Clinical'])
SessionDep  = Annotated[AsyncSession, Depends(get_db)]
BranchIdDep = Annotated[UUID, Depends(get_branch_id)]
CurrentUser = Annotated[User, Depends(get_current_user)]

_ALLOWED = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.DOCTOR]


def _svc(session: SessionDep) -> ClinicalService:
    return ClinicalService(session)


# ── Encounters ─────────────────────────────────────────────────────────────────

@router.post('/encounters', response_model=EncounterResponse,
             status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_roles(*_ALLOWED))])
async def create_encounter(body: CreateEncounterRequest, branch_id: BranchIdDep,
                           current_user: CurrentUser, svc: ClinicalService = Depends(_svc)):
    return await svc.create_encounter(branch_id, body, current_user)


@router.get('/encounters/{encounter_id}', response_model=EncounterResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def get_encounter(encounter_id: UUID, branch_id: BranchIdDep,
                        svc: ClinicalService = Depends(_svc)):
    return await svc.get_encounter(encounter_id, branch_id)


@router.get('/encounters/by-appointment/{appointment_id}', response_model=EncounterResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def get_encounter_by_appt(appointment_id: UUID, branch_id: BranchIdDep,
                                svc: ClinicalService = Depends(_svc)):
    return await svc.get_encounter_by_appointment(appointment_id, branch_id)


@router.get('/encounters/by-patient/{patient_id}', response_model=list[EncounterResponse],
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def get_encounters_by_patient(patient_id: UUID, branch_id: BranchIdDep,
                                    svc: ClinicalService = Depends(_svc)):
    return await svc.get_encounters_by_patient(patient_id, branch_id)


@router.get('/encounters/by-branch/{branch_id_param}', response_model=list[EncounterResponse],
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def get_encounters_by_branch(branch_id_param: UUID,
                                   enc_status: str | None = Query(None, alias='status'),
                                   branch_id: BranchIdDep = None,
                                   svc: ClinicalService = Depends(_svc)):
    return await svc.get_encounters_by_branch(branch_id, enc_status)


@router.patch('/encounters/{encounter_id}/status', response_model=EncounterResponse,
              dependencies=[Depends(require_roles(*_ALLOWED))])
async def update_encounter_status(encounter_id: UUID, body: UpdateEncounterStatusRequest,
                                  branch_id: BranchIdDep, svc: ClinicalService = Depends(_svc)):
    return await svc.update_encounter_status(encounter_id, branch_id, body)


# ── SOAP ───────────────────────────────────────────────────────────────────────

@router.put('/encounters/{encounter_id}/soap', response_model=SoapNoteResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def save_soap(encounter_id: UUID, body: SaveSoapNoteRequest,
                    branch_id: BranchIdDep, current_user: CurrentUser,
                    svc: ClinicalService = Depends(_svc)):
    return await svc.save_soap(encounter_id, branch_id, body, current_user)


@router.get('/encounters/{encounter_id}/soap', response_model=SoapNoteResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def get_soap(encounter_id: UUID, branch_id: BranchIdDep,
                   svc: ClinicalService = Depends(_svc)):
    return await svc.get_soap(encounter_id, branch_id)


# ── Photos (Step 8) ────────────────────────────────────────────────────────────

@router.post('/encounters/{encounter_id}/photos', response_model=PhotoUploadResponse,
             status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_roles(*_ALLOWED))])
async def upload_photo(
    encounter_id: UUID,
    branch_id:    BranchIdDep,
    current_user: CurrentUser,
    photo_type:   str = Form(..., description="'before' or 'after'"),
    file:         UploadFile = File(...),
    svc:          ClinicalService = Depends(_svc),
):
    if photo_type not in ("before", "after"):
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="photo_type must be 'before' or 'after'")
    return await svc.upload_photo(encounter_id, branch_id, photo_type, file, current_user=current_user)


@router.delete('/encounters/{encounter_id}/photos',
               response_model=PhotoListResponse,
               dependencies=[Depends(require_roles(*_ALLOWED))])
async def delete_photo(encounter_id: UUID, body: DeletePhotoRequest,
                       branch_id: BranchIdDep, svc: ClinicalService = Depends(_svc)):
    return await svc.delete_photo(encounter_id, branch_id, body)


@router.get('/encounters/{encounter_id}/photos', response_model=PhotoListResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def list_photos(encounter_id: UUID, branch_id: BranchIdDep,
                      svc: ClinicalService = Depends(_svc)):
    return await svc.list_photos(encounter_id, branch_id)


@router.get('/photos/{photo_id}/signed-url',
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def photo_signed_url(
    photo_id:     UUID,
    request:      Request,
    branch_id:    BranchIdDep,
    current_user: CurrentUser,
    prefer_watermark: bool = True,
    svc:          ClinicalService = Depends(_svc),
):
    """Mint a short-lived URL for reading a clinical photo.

    Returns the watermarked variant by default; pass
    ``prefer_watermark=false`` to request the original (recorded
    distinctly in the audit log). Every call writes one ``AuditLog``
    row with action=``READ_SIGNED_URL``.

    **Route ordering note**: this endpoint is declared BEFORE the
    legacy ``/photos/{file_path:path}`` catch-all because FastAPI
    matches in declaration order. Swap the two and the catch-all
    swallows ``{photo_id}/signed-url`` as a file path.
    """
    xff = request.headers.get("x-forwarded-for", "")
    client_ip = (xff.split(",")[0].strip() if xff else None) \
        or (request.client.host if request.client else None)
    user_agent = request.headers.get("user-agent")

    return await svc.get_signed_url_for_photo(
        photo_id         = photo_id,
        branch_id        = branch_id,
        user             = current_user,
        ip_address       = client_ip,
        user_agent       = user_agent,
        http_path        = str(request.url.path),
        prefer_watermark = prefer_watermark,
    )


@router.get('/photos/{file_path:path}',
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def serve_photo(file_path: str, _: BranchIdDep):
    """Serve a clinical photo from the uploads volume."""
    full_path = UPLOADS_ROOT / file_path
    if not full_path.exists() or not full_path.is_file():
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Photo not found")
    # Basic path-traversal guard
    try:
        full_path.resolve().relative_to(UPLOADS_ROOT.resolve())
    except ValueError:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Access denied")
    return FileResponse(str(full_path))


# ── Body map (Step 8) ──────────────────────────────────────────────────────────

@router.put('/encounters/{encounter_id}/body-map', response_model=SoapNoteResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def save_body_map(encounter_id: UUID, body: SaveBodyMapRequest,
                        branch_id: BranchIdDep, svc: ClinicalService = Depends(_svc)):
    return await svc.save_body_map(encounter_id, branch_id, body)


# ── Templates (Step 8) ────────────────────────────────────────────────────────

@router.get('/templates', response_model=list[TemplateListItem],
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def list_templates(
    department: Optional[str] = Query(None, description="Filter: SKIN|HAIR|DENTAL|AESTHETIC|WELLNESS"),
    svc: ClinicalService = Depends(_svc),
):
    return svc.list_templates(department)


@router.get('/templates/{code}', response_model=TemplateResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def get_template(code: str, svc: ClinicalService = Depends(_svc)):
    return svc.get_template(code)


# ── Treatment plans (unchanged) ────────────────────────────────────────────────

@router.post('/treatment-plans', response_model=TreatmentPlanResponse,
             status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_roles(*_ALLOWED))])
async def create_treatment_plan(body: CreateTreatmentPlanRequest, branch_id: BranchIdDep,
                                current_user: CurrentUser, svc: ClinicalService = Depends(_svc)):
    return await svc.create_plan(branch_id, body, current_user)


@router.get('/treatment-plans/{plan_id}', response_model=TreatmentPlanResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def get_treatment_plan(plan_id: UUID, branch_id: BranchIdDep,
                             svc: ClinicalService = Depends(_svc)):
    return await svc.get_plan(plan_id, branch_id)


@router.get('/treatment-plans/by-patient/{patient_id}', response_model=list[TreatmentPlanResponse],
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def list_plans_by_patient(patient_id: UUID, branch_id: BranchIdDep,
                                plan_status: str | None = Query(None, alias='status'),
                                svc: ClinicalService = Depends(_svc)):
    return await svc.list_plans_by_patient(patient_id, branch_id, plan_status)


@router.get('/treatment-plans/by-encounter/{encounter_id}', response_model=list[TreatmentPlanResponse],
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def list_plans_by_encounter(encounter_id: UUID, branch_id: BranchIdDep,
                                  svc: ClinicalService = Depends(_svc)):
    return await svc.list_plans_by_encounter(encounter_id, branch_id)


@router.put('/treatment-plans/{plan_id}', response_model=TreatmentPlanResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def update_treatment_plan(plan_id: UUID, body: CreateTreatmentPlanRequest,
                                branch_id: BranchIdDep, current_user: CurrentUser,
                                svc: ClinicalService = Depends(_svc)):
    return await svc.update_plan(plan_id, branch_id, body, current_user)


@router.patch('/treatment-plans/{plan_id}/status', response_model=TreatmentPlanResponse,
              dependencies=[Depends(require_roles(*_ALLOWED))])
async def update_treatment_plan_status(plan_id: UUID, body: UpdatePlanStatusRequest,
                                       branch_id: BranchIdDep,
                                       svc: ClinicalService = Depends(_svc)):
    return await svc.update_plan_status(plan_id, branch_id, body)


@router.delete('/treatment-plans/{plan_id}',
               dependencies=[Depends(require_roles(*_ALLOWED))])
async def delete_treatment_plan(plan_id: UUID, branch_id: BranchIdDep,
                                svc: ClinicalService = Depends(_svc)):
    await svc.delete_plan(plan_id, branch_id)
    return Response(status_code=204)


# ── Dental sittings (unchanged) ────────────────────────────────────────────────

@router.post('/dental-sittings', response_model=DentalSittingResponse,
             status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_roles(*_ALLOWED))])
async def create_dental_sitting(body: CreateDentalSittingRequest, branch_id: BranchIdDep,
                                current_user: CurrentUser, svc: ClinicalService = Depends(_svc)):
    return await svc.create_sitting(branch_id, body, current_user)


@router.get('/dental-sittings/{sitting_id}', response_model=DentalSittingResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def get_dental_sitting(sitting_id: UUID, branch_id: BranchIdDep,
                             svc: ClinicalService = Depends(_svc)):
    return await svc.get_sitting(sitting_id, branch_id)


@router.get('/dental-sittings/by-plan/{plan_id}', response_model=list[DentalSittingResponse],
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def list_dental_sittings_by_plan(plan_id: UUID, branch_id: BranchIdDep,
                                       svc: ClinicalService = Depends(_svc)):
    return await svc.list_sittings_by_plan(plan_id, branch_id)


@router.get('/dental-sittings/by-patient/{patient_id}', response_model=list[DentalSittingResponse],
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def list_dental_sittings_by_patient(patient_id: UUID, branch_id: BranchIdDep,
                                          svc: ClinicalService = Depends(_svc)):
    return await svc.list_sittings_by_patient(patient_id, branch_id)


@router.put('/dental-sittings/{sitting_id}', response_model=DentalSittingResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def update_dental_sitting(sitting_id: UUID, body: CreateDentalSittingRequest,
                                branch_id: BranchIdDep, current_user: CurrentUser,
                                svc: ClinicalService = Depends(_svc)):
    return await svc.update_sitting(sitting_id, branch_id, body, current_user)


@router.patch('/dental-sittings/{sitting_id}/status', response_model=DentalSittingResponse,
              dependencies=[Depends(require_roles(*_ALLOWED))])
async def update_dental_sitting_status(sitting_id: UUID, body: UpdateSittingStatusRequest,
                                       branch_id: BranchIdDep,
                                       svc: ClinicalService = Depends(_svc)):
    return await svc.update_sitting_status(sitting_id, branch_id, body)


@router.delete('/dental-sittings/{sitting_id}',
               dependencies=[Depends(require_roles(*_ALLOWED))])
async def delete_dental_sitting(sitting_id: UUID, branch_id: BranchIdDep,
                                svc: ClinicalService = Depends(_svc)):
    await svc.delete_sitting(sitting_id, branch_id)
    return Response(status_code=204)
