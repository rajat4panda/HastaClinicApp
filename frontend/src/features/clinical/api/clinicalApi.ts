import axios from '@/lib/axios';
import type {
  CreateEncounterRequest,
  UpdateEncounterStatusRequest,
  EncounterResponse,
  SaveSoapNoteRequest,
  SoapNoteResponse,
  CreateTreatmentPlanRequest,
  UpdatePlanStatusRequest,
  TreatmentPlanResponse,
  CreateDentalSittingRequest,
  UpdateSittingStatusRequest,
  DentalSittingResponse,
} from '../types/clinical.types';

const BASE = '/clinical';

// ── Encounters ────────────────────────────────────────────
export const encounterApi = {
  create: (data: CreateEncounterRequest) =>
    axios.post<EncounterResponse>(`${BASE}/encounters`, data).then(r => r.data),

  getById: (encounterId: string) =>
    axios.get<EncounterResponse>(`${BASE}/encounters/${encounterId}`).then(r => r.data),

  getByAppointment: (appointmentId: string) =>
    axios.get<EncounterResponse>(`${BASE}/encounters/by-appointment/${appointmentId}`).then(r => r.data),

  getByPatient: (patientId: string) =>
    axios.get<EncounterResponse[]>(`${BASE}/encounters/by-patient/${patientId}`).then(r => r.data),

  getByBranch: (branchId: string, status?: string) =>
    axios.get<EncounterResponse[]>(`${BASE}/encounters/by-branch/${branchId}`, {
      params: status ? { status } : undefined,
    }).then(r => r.data),

  updateStatus: (encounterId: string, data: UpdateEncounterStatusRequest) =>
    axios.patch<EncounterResponse>(`${BASE}/encounters/${encounterId}/status`, data).then(r => r.data),

  saveSoap: (encounterId: string, data: SaveSoapNoteRequest) =>
    axios.put<SoapNoteResponse>(`${BASE}/encounters/${encounterId}/soap`, data).then(r => r.data),

  getSoap: (encounterId: string) =>
    axios.get<SoapNoteResponse>(`${BASE}/encounters/${encounterId}/soap`).then(r => r.data),
};

// ── Treatment Plans ───────────────────────────────────────
export const treatmentPlanApi = {
  create: (data: CreateTreatmentPlanRequest) =>
    axios.post<TreatmentPlanResponse>(`${BASE}/treatment-plans`, data).then(r => r.data),

  getById: (planId: string) =>
    axios.get<TreatmentPlanResponse>(`${BASE}/treatment-plans/${planId}`).then(r => r.data),

  getByPatient: (patientId: string, status?: string) =>
    axios.get<TreatmentPlanResponse[]>(`${BASE}/treatment-plans/by-patient/${patientId}`, {
      params: status ? { status } : undefined,
    }).then(r => r.data),

  getByEncounter: (encounterId: string) =>
    axios.get<TreatmentPlanResponse[]>(`${BASE}/treatment-plans/by-encounter/${encounterId}`).then(r => r.data),

  update: (planId: string, data: CreateTreatmentPlanRequest) =>
    axios.put<TreatmentPlanResponse>(`${BASE}/treatment-plans/${planId}`, data).then(r => r.data),

  updateStatus: (planId: string, data: UpdatePlanStatusRequest) =>
    axios.patch<TreatmentPlanResponse>(`${BASE}/treatment-plans/${planId}/status`, data).then(r => r.data),

  delete: (planId: string) =>
    axios.delete(`${BASE}/treatment-plans/${planId}`),
};

// ── Dental Sittings ───────────────────────────────────────
export const dentalSittingApi = {
  create: (data: CreateDentalSittingRequest) =>
    axios.post<DentalSittingResponse>(`${BASE}/dental-sittings`, data).then(r => r.data),

  getById: (sittingId: string) =>
    axios.get<DentalSittingResponse>(`${BASE}/dental-sittings/${sittingId}`).then(r => r.data),

  getByPlan: (planId: string) =>
    axios.get<DentalSittingResponse[]>(`${BASE}/dental-sittings/by-plan/${planId}`).then(r => r.data),

  getByPatient: (patientId: string) =>
    axios.get<DentalSittingResponse[]>(`${BASE}/dental-sittings/by-patient/${patientId}`).then(r => r.data),

  update: (sittingId: string, data: CreateDentalSittingRequest) =>
    axios.put<DentalSittingResponse>(`${BASE}/dental-sittings/${sittingId}`, data).then(r => r.data),

  updateStatus: (sittingId: string, data: UpdateSittingStatusRequest) =>
    axios.patch<DentalSittingResponse>(`${BASE}/dental-sittings/${sittingId}/status`, data).then(r => r.data),

  delete: (sittingId: string) =>
    axios.delete(`${BASE}/dental-sittings/${sittingId}`),
};
