// ─── Encounter ───────────────────────────────────────────
export type EncounterStatus = 'IN_PROGRESS' | 'COMPLETED' | 'CANCELLED';

export interface EncounterResponse {
  encounterId: string;
  appointmentId: string;
  patientId: string;
  patientName: string;
  branchId: string;
  branchName: string;
  doctorId: string;
  doctorName: string;
  encounterDate: string;
  chiefComplaint: string;
  status: EncounterStatus;
  followUpDate: string | null;
  followUpNotes: string | null;
  hasSoapNote: boolean;
  treatmentPlanCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface CreateEncounterRequest {
  appointmentId: string;
  patientId: string;
  branchId: string;
  doctorId: string;
  encounterDate: string;
  chiefComplaint?: string;
}

export interface UpdateEncounterStatusRequest {
  status: EncounterStatus;
  followUpDate?: string;
  followUpNotes?: string;
}

// ─── SOAP Note ────────────────────────────────────────────
export interface VitalsData {
  vitalBpSys?: number;
  vitalBpDia?: number;
  vitalPulse?: number;
  vitalTemp?: number;
  vitalWeight?: number;
  vitalHeight?: number;
  vitalSpo2?: number;
  vitalRr?: number;
}

export interface SoapNoteResponse extends VitalsData {
  noteId: string;
  encounterId: string;
  subjective: string;
  objective: string;
  assessment: string;
  plan: string;
  allergies: string;
  currentMeds: string;
  createdAt: string;
  updatedAt: string;
}

export interface SaveSoapNoteRequest extends VitalsData {
  subjective?: string;
  objective?: string;
  assessment?: string;
  plan?: string;
  allergies?: string;
  currentMeds?: string;
}

// ─── Treatment Plan ───────────────────────────────────────
export type PlanType    = 'GENERAL' | 'DENTAL' | 'SKIN' | 'HAIR';
export type PlanStatus  = 'DRAFT' | 'ACTIVE' | 'COMPLETED' | 'CANCELLED';
export type ItemStatus  = 'PENDING' | 'IN_PROGRESS' | 'COMPLETED' | 'CANCELLED';

export interface TreatmentPlanItemResponse {
  itemId: number;
  planId: string;
  seqNo: number;
  serviceName: string;
  serviceCode: string;
  description: string;
  quantity: number;
  unitPrice: number;
  discountPct: number;
  netAmount: number;
  status: ItemStatus;
  notes: string;
}

export interface TreatmentPlanResponse {
  planId: string;
  encounterId: string | null;
  patientId: string;
  patientName: string;
  branchId: string;
  doctorId: string;
  doctorName: string;
  planName: string;
  planType: PlanType;
  status: PlanStatus;
  notes: string;
  totalAmount: number;
  items: TreatmentPlanItemResponse[];
  dentalSittingCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface TreatmentPlanItemRequest {
  itemId?: number;
  seqNo?: number;
  serviceName: string;
  serviceCode?: string;
  description?: string;
  quantity: number;
  unitPrice: number;
  discountPct?: number;
  notes?: string;
  status?: ItemStatus;
}

export interface CreateTreatmentPlanRequest {
  encounterId?: string;
  patientId: string;
  branchId: string;
  doctorId: string;
  planName: string;
  planType: PlanType;
  notes?: string;
  items?: TreatmentPlanItemRequest[];
}

export interface UpdatePlanStatusRequest {
  status: PlanStatus;
}

// ─── Dental Sitting ───────────────────────────────────────
export type SittingStatus = 'SCHEDULED' | 'IN_PROGRESS' | 'COMPLETED' | 'MISSED' | 'CANCELLED';
export type ProcedureStatus = 'PENDING' | 'COMPLETED' | 'DEFERRED';

export interface DentalSittingItemResponse {
  itemId: number;
  sittingId: string;
  toothNumber: string;
  quadrant: string;
  surface: string;
  procedureName: string;
  procedureCode: string;
  status: ProcedureStatus;
  notes: string;
  amount: number;
}

export interface DentalSittingResponse {
  sittingId: string;
  planId: string;
  planName: string;
  encounterId: string | null;
  patientId: string;
  patientName: string;
  branchId: string;
  doctorId: string;
  doctorName: string;
  sittingNo: number;
  sittingDate: string;
  durationMins: number;
  status: SittingStatus;
  chiefComplaint: string;
  clinicalNotes: string;
  nextVisitNotes: string;
  sittingItems: DentalSittingItemResponse[];
  createdAt: string;
  updatedAt: string;
}

export interface DentalSittingItemRequest {
  itemId?: number;
  toothNumber?: string;
  quadrant?: string;
  surface?: string;
  procedureName: string;
  procedureCode?: string;
  status?: ProcedureStatus;
  notes?: string;
  amount?: number;
}

export interface CreateDentalSittingRequest {
  planId: string;
  encounterId?: string;
  patientId: string;
  branchId: string;
  doctorId: string;
  sittingDate: string;
  durationMins?: number;
  chiefComplaint?: string;
  clinicalNotes?: string;
  nextVisitNotes?: string;
  sittingItems?: DentalSittingItemRequest[];
}

export interface UpdateSittingStatusRequest {
  status: SittingStatus;
}
