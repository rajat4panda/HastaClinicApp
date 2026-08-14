"""
ClinicalService — Step 8 enhancements.

Added methods:
  upload_photo()       — save UploadFile to volume, update before/after JSONB
  delete_photo()       — remove from JSONB list + disk
  list_photos()        — return before/after photo lists for an encounter
  save_body_map()      — persist body map annotations
  list_templates()     — return template catalogue
  get_template()       — return single template by code

Modified methods:
  save_soap()          — persists followUpDays, followUpDate,
                         prescriptionText, bodyMapAnnotations
  _to_soap_response()  — includes new Step 8 fields

All existing methods are preserved unchanged.
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import date
from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.user import User
from app.clinical.templates import TEMPLATES, TEMPLATE_BY_CODE

from .repository import ClinicalRepository
from .schemas import (
    CreateDentalSittingRequest,
    CreateEncounterRequest,
    CreateTreatmentPlanRequest,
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

# ── Constants ─────────────────────────────────────────────────────────────────

UPLOADS_ROOT = Path(os.getenv("UPLOADS_DIR", "/app/uploads"))
CLINICAL_DIR = UPLOADS_ROOT / "clinical"
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_PHOTO_SIZE_MB = 10
_ALLOWED_PLAN_TYPES = {"GENERAL", "DENTAL", "SKIN", "HAIR"}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _parse_json(text: str | None) -> dict:
    if not text:
        return {}
    try:
        return json.loads(text)
    except Exception:
        return {}


def _safe_list(val) -> list:
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        try:
            return json.loads(val)
        except Exception:
            return []
    return []


class ClinicalService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = ClinicalRepository(session)
        self.session = session

    # ── Encounters ────────────────────────────────────────────────────────────

    async def create_encounter(self, branch_id: UUID, data: CreateEncounterRequest, current_user: User) -> EncounterResponse:
        appt = await self.repo.get_appointment(data.appointmentId, branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail='Appointment not found')
        existing = await self.repo.get_soap_by_appointment(appt.id)
        if existing:
            return await self.get_encounter(appt.id, branch_id)
        enc_date = data.encounterDate or date.today()
        note = await self.repo.create_soap(
            appointment_id=appt.id,
            patient_id=appt.patient_id,
            doctor_id=current_user.id,
            subjective=data.chiefComplaint or '',
            objective='', assessment='', plan='',
            prescription=json.dumps({'vitals': {}, 'allergies': '', 'currentMeds': ''}),
        )
        return await self.get_encounter(appt.id, branch_id)

    async def get_encounter(self, encounter_id: UUID, branch_id: UUID) -> EncounterResponse:
        appt = await self.repo.get_appointment(encounter_id, branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail='Encounter not found')
        return self._to_encounter_response(appt)

    async def get_encounter_by_appointment(self, appointment_id: UUID, branch_id: UUID) -> EncounterResponse:
        appt = await self.repo.get_appointment(appointment_id, branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail='Encounter not found')
        return self._to_encounter_response(appt)

    async def get_encounters_by_patient(self, patient_id: UUID, branch_id: UUID) -> list[EncounterResponse]:
        appts = await self.repo.list_appointments_by_patient(patient_id, branch_id)
        return [self._to_encounter_response(a) for a in appts]

    async def get_encounters_by_branch(self, branch_id: UUID, status: str | None = None) -> list[EncounterResponse]:
        appts = await self.repo.list_appointments_by_branch(branch_id, status)
        return [self._to_encounter_response(a) for a in appts]

    async def update_encounter_status(self, encounter_id: UUID, branch_id: UUID, data: UpdateEncounterStatusRequest) -> EncounterResponse:
        appt = await self.repo.get_appointment(encounter_id, branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail='Encounter not found')
        meta = {
            'status': data.status,
            'followUpDate': str(data.followUpDate) if data.followUpDate else None,
            'followUpNotes': data.followUpNotes,
        }
        appt.cancellation_reason = json.dumps(meta)
        await self.session.flush()
        await self.session.commit()
        return self._to_encounter_response(appt)

    # ── SOAP — Step 8 enhanced ────────────────────────────────────────────────

    async def get_soap(self, encounter_id: UUID, branch_id: UUID) -> SoapNoteResponse:
        appt = await self.repo.get_appointment(encounter_id, branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail='Encounter not found')
        note = await self.repo.get_soap_by_appointment(appt.id)
        if not note:
            raise HTTPException(status_code=404, detail='SOAP note not found')
        return self._to_soap_response(note)

    async def save_soap(
        self, encounter_id: UUID, branch_id: UUID,
        data: SaveSoapNoteRequest, current_user: User,
    ) -> SoapNoteResponse:
        appt = await self.repo.get_appointment(encounter_id, branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail='Encounter not found')

        note = await self.repo.get_soap_by_appointment(appt.id)

        # Vitals + metadata stored in prescription JSON (legacy pattern kept)
        meta = {
            'vitals': {
                'vitalBpSys':    data.vitalBpSys,
                'vitalBpDia':    data.vitalBpDia,
                'vitalPulse':    data.vitalPulse,
                'vitalTemp':     data.vitalTemp,
                'vitalWeight':   data.vitalWeight,
                'vitalHeight':   data.vitalHeight,
                'vitalSpo2':     data.vitalSpo2,
                'vitalRr':       data.vitalRr,
            },
            'allergies':         data.allergies or '',
            'currentMeds':       data.currentMeds or '',
            'prescriptionText':  data.prescriptionText or '',
        }

        # Compute follow_up_date if followUpDays provided and no explicit date
        follow_up_date = data.followUpDate
        if not follow_up_date and data.followUpDays and appt.appointment_date:
            from datetime import timedelta
            follow_up_date = appt.appointment_date + timedelta(days=data.followUpDays)

        if note:
            note.subjective            = data.subjective or ''
            note.objective             = data.objective  or ''
            note.assessment            = data.assessment or ''
            note.plan                  = data.plan       or ''
            note.prescription          = json.dumps(meta)
            note.follow_up_days        = data.followUpDays
            note.follow_up_date        = follow_up_date
            note.body_map_annotations  = [a.model_dump() for a in data.bodyMapAnnotations] \
                                         if hasattr(data.bodyMapAnnotations[0], 'model_dump') \
                                         else data.bodyMapAnnotations \
                                         if data.bodyMapAnnotations else note.body_map_annotations
            note.doctor_id             = current_user.id
            note = await self.repo.save_soap(note)
        else:
            note = await self.repo.create_soap(
                appointment_id        = appt.id,
                patient_id            = appt.patient_id,
                doctor_id             = current_user.id,
                subjective            = data.subjective or '',
                objective             = data.objective  or '',
                assessment            = data.assessment or '',
                plan                  = data.plan       or '',
                prescription          = json.dumps(meta),
                follow_up_days        = data.followUpDays,
                follow_up_date        = follow_up_date,
                body_map_annotations  = data.bodyMapAnnotations or [],
            )

        await self.session.commit()
        return self._to_soap_response(note)

    # ── Photos (Step 8) ───────────────────────────────────────────────────────

    async def upload_photo(
        self,
        encounter_id: UUID,
        branch_id:    UUID,
        photo_type:   str,
        file:         UploadFile,
        current_user: Optional[User] = None,
    ) -> PhotoUploadResponse:
        appt = await self.repo.get_appointment(encounter_id, branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail='Encounter not found')

        if file.content_type not in ALLOWED_IMAGE_TYPES:
            raise HTTPException(status_code=422, detail=f"File type not allowed. Use: {', '.join(ALLOWED_IMAGE_TYPES)}")

        content = await file.read()
        if len(content) > MAX_PHOTO_SIZE_MB * 1024 * 1024:
            raise HTTPException(status_code=413, detail=f"File exceeds {MAX_PHOTO_SIZE_MB}MB limit")

        # Build path: clinical/{branch_id}/{encounter_id}/{photo_type}_{uuid}.{ext}
        ext = (file.filename or "photo.jpg").rsplit(".", 1)[-1].lower()
        if ext not in ("jpg", "jpeg", "png", "webp"):
            ext = "jpg"
        unique_name = f"{photo_type}_{uuid.uuid4().hex[:8]}.{ext}"
        rel_path = f"clinical/{branch_id}/{encounter_id}/{unique_name}"
        dest = CLINICAL_DIR / str(branch_id) / str(encounter_id)
        dest.mkdir(parents=True, exist_ok=True)
        (dest / unique_name).write_bytes(content)

        note = await self.repo.get_soap_by_appointment(appt.id)
        if not note:
            # Create blank note to attach photos to
            note = await self.repo.create_soap(
                appointment_id=appt.id, patient_id=appt.patient_id,
                doctor_id=None, subjective='', objective='',
                assessment='', plan='',
                prescription=json.dumps({'vitals': {}, 'allergies': '', 'currentMeds': ''}),
            )

        if photo_type == "before":
            photos = _safe_list(note.before_photos)
            photos.append(rel_path)
            note.before_photos = photos
        else:
            photos = _safe_list(note.after_photos)
            photos.append(rel_path)
            note.after_photos = photos

        await self.session.flush()

        # ── P3-02 Turn 2: dual-write to clinical_photos table ────────────────
        # Existing JSONB write above is preserved so reads still work
        # unchanged during the rollout period. A future migration drops
        # the JSONB columns once the table is the unambiguous source of truth.
        from app.clinical.photo_dual_write import record_photo_row
        from app.db.models.clinical_photo import PhotoType, StorageBackendName

        photo_row = await record_photo_row(
            self.session,
            branch_id         = branch_id,
            encounter_id      = appt.id,
            patient_id        = appt.patient_id,
            clinical_note_id  = note.id,
            storage_key       = rel_path,
            storage_backend   = StorageBackendName.LOCAL,  # Fresh uploads still land locally
                                                           # until an S3 cutover flips settings.
            content_type      = file.content_type or "image/jpeg",
            size_bytes        = len(content),
            original_filename = file.filename,
            photo_type        = (PhotoType.BEFORE if photo_type == "before"
                                 else PhotoType.AFTER),
            uploaded_by       = current_user,
        )
        await self.session.commit()

        # Enqueue watermark rendering OUTSIDE the transaction so a broker
        # outage doesn't roll back the row. The sweep task picks up anything
        # we fail to enqueue here.
        try:
            from app.tasks.watermark_tasks import watermark_photo
            watermark_photo.delay(str(photo_row.id))
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "upload_photo: watermark enqueue failed for %s (sweep will retry)",
                photo_row.id,
            )

        return PhotoUploadResponse(
            photoType=photo_type, url=rel_path,
            filename=unique_name, encounterId=encounter_id,
        )

    async def delete_photo(
        self, encounter_id: UUID, branch_id: UUID, data: DeletePhotoRequest
    ) -> PhotoListResponse:
        appt = await self.repo.get_appointment(encounter_id, branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail='Encounter not found')
        note = await self.repo.get_soap_by_appointment(appt.id)
        if not note:
            raise HTTPException(status_code=404, detail='No clinical note for this encounter')

        # Remove from JSONB
        if data.photoType == "before":
            photos = _safe_list(note.before_photos)
            photos = [p for p in photos if p != data.url]
            note.before_photos = photos
        else:
            photos = _safe_list(note.after_photos)
            photos = [p for p in photos if p != data.url]
            note.after_photos = photos

        # Delete file from disk (ignore if already gone)
        disk_path = UPLOADS_ROOT / data.url
        try:
            disk_path.unlink(missing_ok=True)
        except Exception:
            pass

        # ── P3-02 Turn 2: also soft-delete the matching row + remove the
        #    watermark derivative. If no row exists (pre-backfill photo
        #    that lived only in JSONB), we silently accept — removing
        #    from JSONB is enough.
        from app.clinical.photo_dual_write import soft_delete_photo_row_by_key
        from app.integrations.storage import get_storage

        deleted_row = await soft_delete_photo_row_by_key(
            self.session, branch_id=branch_id, storage_key=data.url,
        )
        if deleted_row and deleted_row.watermark_key:
            try:
                await get_storage().delete(deleted_row.watermark_key)
            except Exception:
                import logging
                logging.getLogger(__name__).exception(
                    "delete_photo: failed to remove watermark derivative %s",
                    deleted_row.watermark_key,
                )

        await self.session.flush()
        await self.session.commit()
        return PhotoListResponse(
            encounterId=encounter_id,
            beforePhotos=_safe_list(note.before_photos),
            afterPhotos=_safe_list(note.after_photos),
        )

    async def list_photos(self, encounter_id: UUID, branch_id: UUID) -> PhotoListResponse:
        appt = await self.repo.get_appointment(encounter_id, branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail='Encounter not found')
        note = await self.repo.get_soap_by_appointment(appt.id)
        return PhotoListResponse(
            encounterId=encounter_id,
            beforePhotos=_safe_list(note.before_photos) if note else [],
            afterPhotos=_safe_list(note.after_photos)   if note else [],
        )

    # ── Signed URL (P3-02 Turn 2) ─────────────────────────────────────────────

    async def get_signed_url_for_photo(
        self,
        *,
        photo_id:    UUID,
        branch_id:   UUID,
        user:        Optional[User],
        ip_address:  Optional[str] = None,
        user_agent:  Optional[str] = None,
        http_path:   Optional[str] = None,
        ttl_seconds: Optional[int] = None,
        prefer_watermark: bool = True,
    ) -> dict:
        """Mint a short-lived URL for reading the photo.

        By default we hand out the watermarked variant — that's what
        staff and external reviewers should ever see. A caller that
        genuinely needs the unwatermarked original (e.g. a doctor
        preparing a case file for legal review) passes
        ``prefer_watermark=False``; the request is still audited and
        the distinction is recorded so Ops can tell which were
        original-vs-watermark reads.
        """
        from sqlalchemy import select
        from app.clinical.photo_dual_write import audit_photo_url_mint
        from app.core.config import settings
        from app.db.models.clinical_photo import ClinicalPhoto, WatermarkStatus
        from app.integrations.storage import get_storage

        q = select(ClinicalPhoto).where(
            ClinicalPhoto.id        == photo_id,
            ClinicalPhoto.branch_id == branch_id,
            ClinicalPhoto.deleted_at.is_(None),
        )
        photo = (await self.session.execute(q)).scalar_one_or_none()
        if photo is None:
            raise HTTPException(status_code=404, detail="Photo not found")

        # Variant selection: watermark if available AND caller asked for it.
        wm_ready = (
            photo.watermark_status == WatermarkStatus.COMPLETED.value
            and photo.watermark_key
        )
        if prefer_watermark and wm_ready:
            variant = "watermark"
            key     = photo.watermark_key
        else:
            variant = "original"
            key     = photo.storage_key

        ttl = ttl_seconds or settings.STORAGE_SIGNED_URL_TTL_SECONDS
        url = get_storage().signed_url(key, ttl_seconds=ttl)

        await audit_photo_url_mint(
            self.session,
            user        = user,
            branch_id   = branch_id,
            photo       = photo,
            variant     = variant,
            ttl_seconds = ttl,
            ip_address  = ip_address,
            user_agent  = user_agent,
            http_path   = http_path,
        )
        await self.session.commit()

        return {
            "photo_id":    str(photo.id),
            "variant":     variant,
            "url":         url,
            "ttl_seconds": ttl,
            "watermark_ready": wm_ready,
        }

    # ── Body map (Step 8) ─────────────────────────────────────────────────────

    async def save_body_map(
        self, encounter_id: UUID, branch_id: UUID, data: SaveBodyMapRequest
    ) -> SoapNoteResponse:
        appt = await self.repo.get_appointment(encounter_id, branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail='Encounter not found')
        note = await self.repo.get_soap_by_appointment(appt.id)
        if not note:
            raise HTTPException(status_code=404, detail='SOAP note not found — save SOAP first')
        note.body_map_annotations = [a.model_dump() for a in data.annotations]
        await self.session.flush()
        await self.session.commit()
        return self._to_soap_response(note)

    # ── Templates (Step 8) ────────────────────────────────────────────────────

    def list_templates(self, department: str | None = None) -> list[TemplateListItem]:
        items = TEMPLATES
        if department:
            items = [t for t in items if t["department"].upper() == department.upper()]
        return [TemplateListItem(code=t["code"], name=t["name"], department=t["department"]) for t in items]

    def get_template(self, code: str) -> TemplateResponse:
        t = TEMPLATE_BY_CODE.get(code.upper())
        if not t:
            raise HTTPException(status_code=404, detail=f"Template '{code}' not found")
        return TemplateResponse(
            code=t["code"], name=t["name"], department=t["department"],
            subjective=t["subjective"], objective=t["objective"],
            assessment=t["assessment"], plan=t["plan"],
            followUpDays=t["follow_up_days"],
        )

    # ── Treatment plans (unchanged) ───────────────────────────────────────────

    async def create_plan(self, branch_id: UUID, data: CreateTreatmentPlanRequest, current_user: User) -> TreatmentPlanResponse:
        if data.patientId is None:
            raise HTTPException(status_code=422, detail='patientId is required')
        mapped_items = [
            {
                'service_name': item.serviceName, 'service_code': item.serviceCode,
                'quantity': item.quantity, 'unit_price': item.unitPrice or 0,
                'discount_pct': item.discountPct or 0, 'status': item.status or 'PENDING',
                'session_number': item.seqNo, 'notes': item.notes,
            }
            for item in data.items
        ]
        plan_type = (data.planType or 'GENERAL').upper()
        if plan_type not in _ALLOWED_PLAN_TYPES:
            plan_type = 'GENERAL'
        plan = await self.repo.create_plan(
            patient_id=data.patientId,
            doctor_id=data.doctorId or current_user.id,
            branch_id=data.branchId or branch_id,
            encounter_id=data.encounterId,
            title=data.planName, description=data.notes,
            department=plan_type, items=mapped_items,
        )
        await self.session.commit()
        return self._to_plan_response(plan)

    async def get_plan(self, plan_id: UUID, branch_id: UUID) -> TreatmentPlanResponse:
        plan = await self.repo.get_plan(plan_id, branch_id)
        if not plan:
            raise HTTPException(status_code=404, detail='Treatment plan not found')
        return self._to_plan_response(plan)

    async def list_plans_by_patient(self, patient_id: UUID, branch_id: UUID, status: str | None) -> list[TreatmentPlanResponse]:
        plans = await self.repo.list_plans_by_patient(patient_id, branch_id, status)
        return [self._to_plan_response(p) for p in plans]

    async def list_plans_by_encounter(self, encounter_id: UUID, branch_id: UUID) -> list[TreatmentPlanResponse]:
        plans = await self.repo.list_plans_by_encounter(encounter_id, branch_id)
        return [self._to_plan_response(p) for p in plans]

    async def update_plan(self, plan_id: UUID, branch_id: UUID, data: CreateTreatmentPlanRequest, current_user: User) -> TreatmentPlanResponse:
        plan = await self.repo.get_plan(plan_id, branch_id)
        if not plan:
            raise HTTPException(status_code=404, detail='Treatment plan not found')
        mapped_items = [
            {
                'id': item.itemId, 'service_name': item.serviceName, 'service_code': item.serviceCode,
                'quantity': item.quantity, 'unit_price': item.unitPrice or 0,
                'discount_pct': item.discountPct or 0, 'status': item.status or 'PENDING',
                'session_number': item.seqNo, 'notes': item.notes,
            }
            for item in data.items
        ]
        plan_type = (data.planType or 'GENERAL').upper()
        if plan_type not in _ALLOWED_PLAN_TYPES:
            plan_type = 'GENERAL'
        plan = await self.repo.update_plan(plan_id, branch_id, {
            'title': data.planName, 'description': data.notes,
            'department': plan_type,
        }, mapped_items)
        await self.session.commit()
        return self._to_plan_response(plan)

    async def update_plan_status(self, plan_id: UUID, branch_id: UUID, data: UpdatePlanStatusRequest) -> TreatmentPlanResponse:
        plan = await self.repo.update_plan_status(plan_id, branch_id, data.status)
        if not plan:
            raise HTTPException(status_code=404, detail='Treatment plan not found')
        await self.session.commit()
        return self._to_plan_response(plan)

    async def delete_plan(self, plan_id: UUID, branch_id: UUID) -> None:
        ok = await self.repo.delete_plan(plan_id, branch_id)
        if not ok:
            raise HTTPException(status_code=404, detail='Treatment plan not found')
        await self.session.commit()

    # ── Dental sittings (unchanged) ───────────────────────────────────────────

    async def create_sitting(self, branch_id: UUID, data: CreateDentalSittingRequest, current_user: User) -> DentalSittingResponse:
        items = [
            {
                'tooth_number': i.toothNumber, 'quadrant': i.quadrant, 'surface': i.surface,
                'procedure_name': i.procedureName, 'procedure_code': i.procedureCode,
                'status': i.status, 'notes': i.notes, 'amount': float(i.amount),
            }
            for i in data.sittingItems
        ]
        sitting = await self.repo.create_sitting(
            plan_id=data.planId, appointment_id=data.encounterId,
            patient_id=data.patientId, branch_id=data.branchId or branch_id,
            doctor_id=data.doctorId or current_user.id,
            sitting_date=data.sittingDate, duration_mins=data.durationMins,
            chief_complaint=data.chiefComplaint, clinical_notes=data.clinicalNotes,
            next_sitting_notes=data.nextVisitNotes, items=items,
        )
        await self.session.commit()
        return await self._to_sitting_response(sitting)

    async def get_sitting(self, sitting_id: UUID, branch_id: UUID) -> DentalSittingResponse:
        sitting = await self.repo.get_sitting(sitting_id, branch_id)
        if not sitting:
            raise HTTPException(status_code=404, detail='Sitting not found')
        return await self._to_sitting_response(sitting)

    async def list_sittings_by_plan(self, plan_id: UUID, branch_id: UUID) -> list[DentalSittingResponse]:
        sittings = await self.repo.list_sittings_by_plan(plan_id, branch_id)
        return [await self._to_sitting_response(s) for s in sittings]

    async def list_sittings_by_patient(self, patient_id: UUID, branch_id: UUID) -> list[DentalSittingResponse]:
        sittings = await self.repo.list_sittings_by_patient(patient_id, branch_id)
        return [await self._to_sitting_response(s) for s in sittings]

    async def update_sitting(self, sitting_id: UUID, branch_id: UUID, data: CreateDentalSittingRequest, current_user: User) -> DentalSittingResponse:
        items = [
            {
                'id': i.itemId, 'tooth_number': i.toothNumber, 'quadrant': i.quadrant,
                'surface': i.surface, 'procedure_name': i.procedureName,
                'procedure_code': i.procedureCode, 'status': i.status,
                'notes': i.notes, 'amount': float(i.amount),
            }
            for i in data.sittingItems
        ]
        sitting = await self.repo.update_sitting(sitting_id, branch_id, {
            'sitting_date': data.sittingDate, 'duration_mins': data.durationMins,
            'chief_complaint': data.chiefComplaint, 'clinical_notes': data.clinicalNotes,
            'next_sitting_notes': data.nextVisitNotes,
        }, items)
        if not sitting:
            raise HTTPException(status_code=404, detail='Sitting not found')
        await self.session.commit()
        return await self._to_sitting_response(sitting)

    async def update_sitting_status(self, sitting_id: UUID, branch_id: UUID, data: UpdateSittingStatusRequest) -> DentalSittingResponse:
        sitting = await self.repo.update_sitting_status(sitting_id, branch_id, data.status)
        if not sitting:
            raise HTTPException(status_code=404, detail='Sitting not found')
        await self.session.commit()
        return await self._to_sitting_response(sitting)

    async def delete_sitting(self, sitting_id: UUID, branch_id: UUID) -> None:
        ok = await self.repo.delete_sitting(sitting_id, branch_id)
        if not ok:
            raise HTTPException(status_code=404, detail='Sitting not found')
        await self.session.commit()

    # ── Serialisation helpers ─────────────────────────────────────────────────

    def _to_encounter_response(self, appt) -> EncounterResponse:
        follow_meta = _parse_json(appt.cancellation_reason)
        status = follow_meta.get('status', 'IN_PROGRESS')
        if status not in ('IN_PROGRESS', 'COMPLETED', 'CANCELLED'):
            status = 'IN_PROGRESS'
        patient = appt.patient if hasattr(appt, 'patient') else None
        doctor  = appt.doctor  if hasattr(appt, 'doctor')  else None
        branch  = appt.branch  if hasattr(appt, 'branch')  else None
        return EncounterResponse(
            encounterId=appt.id, appointmentId=appt.id,
            patientId=appt.patient_id,
            patientName=patient.full_name if patient else '—',
            branchId=appt.branch_id,
            branchName=branch.name if branch else '—',
            doctorId=appt.doctor_id,
            doctorName=doctor.full_name if doctor else None,
            encounterDate=str(appt.appointment_date),
            chiefComplaint=(appt.clinical_note.subjective if appt.clinical_note and appt.clinical_note.subjective else (appt.notes or '')),
            status=status,
            followUpDate=follow_meta.get('followUpDate'),
            followUpNotes=follow_meta.get('followUpNotes'),
            hasSoapNote=bool(appt.clinical_note),
            treatmentPlanCount=0,
            createdAt=appt.created_at,
            updatedAt=appt.updated_at,
        )

    def _to_soap_response(self, note) -> SoapNoteResponse:
        meta    = _parse_json(note.prescription)
        vitals  = meta.get('vitals', {}) if isinstance(meta, dict) else {}
        return SoapNoteResponse(
            noteId=note.id,
            encounterId=note.appointment_id,
            subjective=note.subjective   or '',
            objective=note.objective     or '',
            assessment=note.assessment   or '',
            plan=note.plan               or '',
            allergies=meta.get('allergies', '') if isinstance(meta, dict) else '',
            currentMeds=meta.get('currentMeds', '') if isinstance(meta, dict) else '',
            prescriptionText=meta.get('prescriptionText', '') if isinstance(meta, dict) else '',
            followUpDays=note.follow_up_days,
            followUpDate=note.follow_up_date,
            bodyMapAnnotations=_safe_list(note.body_map_annotations),
            beforePhotos=_safe_list(note.before_photos),
            afterPhotos=_safe_list(note.after_photos),
            createdAt=note.created_at,
            updatedAt=note.updated_at,
            **{k: vitals.get(k) for k in ['vitalBpSys','vitalBpDia','vitalPulse',
                                           'vitalTemp','vitalWeight','vitalHeight',
                                           'vitalSpo2','vitalRr']},
        )

    def _to_plan_response(self, plan) -> TreatmentPlanResponse:
        plan_type = (plan.department or 'GENERAL').upper()
        if plan_type not in _ALLOWED_PLAN_TYPES:
            plan_type = 'GENERAL'
        items = []
        total = 0.0
        for idx, item in enumerate(plan.items or [], start=1):
            gross = float((item.quantity or 1) * float(item.unit_price or 0))
            disc  = gross * (float(item.discount_pct or 0) / 100)
            net   = gross - disc
            total += net
            items.append({
                'itemId': item.id, 'planId': plan.id, 'seqNo': idx,
                'serviceName': item.service_name, 'serviceCode': item.service_code or '',
                'description': item.notes or '', 'quantity': item.quantity or 1,
                'unitPrice': float(item.unit_price or 0),
                'discountPct': float(item.discount_pct or 0),
                'netAmount': round(net, 2), 'status': item.status or 'PENDING',
                'notes': item.notes or '',
            })
        patient = plan.patient if hasattr(plan, 'patient') else None
        doctor  = plan.doctor  if hasattr(plan, 'doctor')  else None
        return TreatmentPlanResponse(
            planId=plan.id, encounterId=plan.encounter_id, patientId=plan.patient_id,
            patientName=patient.full_name if patient else '—',
            branchId=plan.branch_id, doctorId=plan.doctor_id,
            doctorName=doctor.full_name if doctor else None,
            planName=plan.title, planType=plan_type, status=plan.status.value if hasattr(plan.status, 'value') else str(plan.status),
            notes=plan.description or '', totalAmount=round(total, 2), items=items,
            dentalSittingCount=0, createdAt=plan.created_at, updatedAt=plan.updated_at,
        )

    async def _to_sitting_response(self, sitting) -> DentalSittingResponse:
        patient = sitting.patient if hasattr(sitting, 'patient') else None
        doctor  = sitting.doctor  if hasattr(sitting, 'doctor')  else None
        plan    = sitting.plan    if hasattr(sitting, 'plan')     else None
        items = [
            {
                'itemId': i.id, 'sittingId': sitting.id,
                'toothNumber': i.tooth_number or '', 'quadrant': i.quadrant or '',
                'surface': i.surface or '', 'procedureName': i.procedure_name,
                'procedureCode': i.procedure_code or '', 'status': i.status or 'PENDING',
                'notes': i.notes or '', 'amount': float(i.amount or 0),
            }
            for i in (sitting.items or [])
        ]
        return DentalSittingResponse(
            sittingId=sitting.id, planId=sitting.treatment_plan_id,
            planName=plan.title if plan else '',
            encounterId=sitting.appointment_id, patientId=sitting.patient_id,
            patientName=patient.full_name if patient else '—',
            branchId=sitting.branch_id, doctorId=sitting.doctor_id,
            doctorName=doctor.full_name if doctor else None,
            sittingNo=sitting.sitting_number, sittingDate=str(sitting.sitting_date or ''),
            durationMins=sitting.duration_mins or 30, status=sitting.status or 'SCHEDULED',
            chiefComplaint=sitting.chief_complaint or '',
            clinicalNotes=sitting.clinical_notes or '',
            nextVisitNotes=sitting.next_sitting_notes or '',
            sittingItems=items,
            createdAt=sitting.created_at, updatedAt=sitting.updated_at,
        )
