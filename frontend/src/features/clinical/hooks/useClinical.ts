import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from '@/hooks/use-toast';
import { encounterApi, treatmentPlanApi, dentalSittingApi } from '../api/clinicalApi';
import type {
  CreateEncounterRequest,
  UpdateEncounterStatusRequest,
  SaveSoapNoteRequest,
  CreateTreatmentPlanRequest,
  UpdatePlanStatusRequest,
  CreateDentalSittingRequest,
  UpdateSittingStatusRequest,
} from '../types/clinical.types';

// ── Query Keys ────────────────────────────────────────────
export const clinicalKeys = {
  all:                   ['clinical'] as const,
  encounters:            () => [...clinicalKeys.all, 'encounters'] as const,
  encounterById:         (id: string) => [...clinicalKeys.encounters(), id] as const,
  encounterByAppt:       (id: string) => [...clinicalKeys.encounters(), 'appt', id] as const,
  encountersByPatient:   (id: string) => [...clinicalKeys.encounters(), 'patient', id] as const,
  encountersByBranch:    (id: string, s?: string) => [...clinicalKeys.encounters(), 'branch', id, s] as const,
  soapNote:              (encId: string) => [...clinicalKeys.all, 'soap', encId] as const,
  plans:                 () => [...clinicalKeys.all, 'plans'] as const,
  planById:              (id: string) => [...clinicalKeys.plans(), id] as const,
  plansByPatient:        (id: string, s?: string) => [...clinicalKeys.plans(), 'patient', id, s] as const,
  plansByEncounter:      (id: string) => [...clinicalKeys.plans(), 'encounter', id] as const,
  sittings:              () => [...clinicalKeys.all, 'sittings'] as const,
  sittingsByPlan:        (id: string) => [...clinicalKeys.sittings(), 'plan', id] as const,
  sittingsByPatient:     (id: string) => [...clinicalKeys.sittings(), 'patient', id] as const,
};

// ══════════════════════════════════════════════════════════
// ENCOUNTER HOOKS
// ══════════════════════════════════════════════════════════

export const useEncounterByAppointment = (appointmentId: string | undefined) =>
  useQuery({
    queryKey: clinicalKeys.encounterByAppt(appointmentId!),
    queryFn: () => encounterApi.getByAppointment(appointmentId!),
    enabled: !!appointmentId,
    retry: (count, err: any) => err?.response?.status !== 404 && count < 2,
  });

export const useEncounterById = (encounterId: string | undefined) =>
  useQuery({
    queryKey: clinicalKeys.encounterById(encounterId!),
    queryFn: () => encounterApi.getById(encounterId!),
    enabled: !!encounterId,
  });

export const useEncountersByPatient = (patientId: string | undefined) =>
  useQuery({
    queryKey: clinicalKeys.encountersByPatient(patientId!),
    queryFn: () => encounterApi.getByPatient(patientId!),
    enabled: !!patientId,
  });

export const useCreateEncounter = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: CreateEncounterRequest) => encounterApi.create(data),
    onSuccess: (enc) => {
      qc.invalidateQueries({ queryKey: clinicalKeys.encountersByPatient(enc.patientId) });
      toast({ title: 'Clinical encounter started' });
    },
    onError: () => toast({ title: 'Failed to create encounter', variant: 'destructive' }),
  });
};

export const useUpdateEncounterStatus = (encounterId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: UpdateEncounterStatusRequest) => encounterApi.updateStatus(encounterId, data),
    onSuccess: (enc) => {
      qc.setQueryData(clinicalKeys.encounterById(encounterId), enc);
      qc.invalidateQueries({ queryKey: clinicalKeys.encountersByPatient(enc.patientId) });
      toast({ title: 'Encounter status updated' });
    },
    onError: () => toast({ title: 'Failed to update status', variant: 'destructive' }),
  });
};

// ── SOAP Note hooks ───────────────────────────────────────

export const useSoapNote = (encounterId: string | undefined) =>
  useQuery({
    queryKey: clinicalKeys.soapNote(encounterId!),
    queryFn: () => encounterApi.getSoap(encounterId!),
    enabled: !!encounterId,
    retry: (count, err: any) => err?.response?.status !== 404 && count < 2,
  });

export const useSaveSoapNote = (encounterId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: SaveSoapNoteRequest) => encounterApi.saveSoap(encounterId, data),
    onSuccess: (note) => {
      qc.setQueryData(clinicalKeys.soapNote(encounterId), note);
      qc.invalidateQueries({ queryKey: clinicalKeys.encounterById(encounterId) });
      toast({ title: 'SOAP note saved' });
    },
    onError: () => toast({ title: 'Failed to save SOAP note', variant: 'destructive' }),
  });
};

// ══════════════════════════════════════════════════════════
// TREATMENT PLAN HOOKS
// ══════════════════════════════════════════════════════════

export const useTreatmentPlansByPatient = (patientId: string | undefined, status?: string) =>
  useQuery({
    queryKey: clinicalKeys.plansByPatient(patientId!, status),
    queryFn: () => treatmentPlanApi.getByPatient(patientId!, status),
    enabled: !!patientId,
  });

export const useTreatmentPlansByEncounter = (encounterId: string | undefined) =>
  useQuery({
    queryKey: clinicalKeys.plansByEncounter(encounterId!),
    queryFn: () => treatmentPlanApi.getByEncounter(encounterId!),
    enabled: !!encounterId,
  });

export const useTreatmentPlanById = (planId: string | undefined) =>
  useQuery({
    queryKey: clinicalKeys.planById(planId!),
    queryFn: () => treatmentPlanApi.getById(planId!),
    enabled: !!planId,
  });

export const useCreateTreatmentPlan = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: CreateTreatmentPlanRequest) => treatmentPlanApi.create(data),
    onSuccess: (plan) => {
      qc.invalidateQueries({ queryKey: clinicalKeys.plansByPatient(plan.patientId) });
      if (plan.encounterId) qc.invalidateQueries({ queryKey: clinicalKeys.plansByEncounter(plan.encounterId) });
      toast({ title: 'Treatment plan created' });
    },
    onError: () => toast({ title: 'Failed to create treatment plan', variant: 'destructive' }),
  });
};

export const useUpdateTreatmentPlan = (planId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: CreateTreatmentPlanRequest) => treatmentPlanApi.update(planId, data),
    onSuccess: (plan) => {
      qc.setQueryData(clinicalKeys.planById(planId), plan);
      qc.invalidateQueries({ queryKey: clinicalKeys.plansByPatient(plan.patientId) });
      toast({ title: 'Treatment plan updated' });
    },
    onError: () => toast({ title: 'Failed to update treatment plan', variant: 'destructive' }),
  });
};

export const useUpdatePlanStatus = (planId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: UpdatePlanStatusRequest) => treatmentPlanApi.updateStatus(planId, data),
    onSuccess: (plan) => {
      qc.setQueryData(clinicalKeys.planById(planId), plan);
      qc.invalidateQueries({ queryKey: clinicalKeys.plansByPatient(plan.patientId) });
      toast({ title: `Plan status → ${plan.status}` });
    },
    onError: () => toast({ title: 'Failed to update status', variant: 'destructive' }),
  });
};

export const useDeleteTreatmentPlan = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (planId: string) => treatmentPlanApi.delete(planId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: clinicalKeys.plans() });
      toast({ title: 'Treatment plan deleted' });
    },
    onError: () => toast({ title: 'Failed to delete plan', variant: 'destructive' }),
  });
};

// ══════════════════════════════════════════════════════════
// DENTAL SITTING HOOKS
// ══════════════════════════════════════════════════════════

export const useDentalSittingsByPlan = (planId: string | undefined) =>
  useQuery({
    queryKey: clinicalKeys.sittingsByPlan(planId!),
    queryFn: () => dentalSittingApi.getByPlan(planId!),
    enabled: !!planId,
  });

export const useDentalSittingsByPatient = (patientId: string | undefined) =>
  useQuery({
    queryKey: clinicalKeys.sittingsByPatient(patientId!),
    queryFn: () => dentalSittingApi.getByPatient(patientId!),
    enabled: !!patientId,
  });

export const useCreateDentalSitting = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: CreateDentalSittingRequest) => dentalSittingApi.create(data),
    onSuccess: (sitting) => {
      qc.invalidateQueries({ queryKey: clinicalKeys.sittingsByPlan(sitting.planId) });
      qc.invalidateQueries({ queryKey: clinicalKeys.sittingsByPatient(sitting.patientId) });
      toast({ title: `Sitting #${sitting.sittingNo} scheduled` });
    },
    onError: () => toast({ title: 'Failed to schedule sitting', variant: 'destructive' }),
  });
};

export const useUpdateDentalSitting = (sittingId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: CreateDentalSittingRequest) => dentalSittingApi.update(sittingId, data),
    onSuccess: (sitting) => {
      qc.invalidateQueries({ queryKey: clinicalKeys.sittingsByPlan(sitting.planId) });
      toast({ title: 'Sitting updated' });
    },
    onError: () => toast({ title: 'Failed to update sitting', variant: 'destructive' }),
  });
};

export const useUpdateSittingStatus = (sittingId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: UpdateSittingStatusRequest) => dentalSittingApi.updateStatus(sittingId, data),
    onSuccess: (sitting) => {
      qc.invalidateQueries({ queryKey: clinicalKeys.sittingsByPlan(sitting.planId) });
      toast({ title: `Sitting → ${sitting.status}` });
    },
    onError: () => toast({ title: 'Failed to update status', variant: 'destructive' }),
  });
};

export const useDeleteDentalSitting = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (sittingId: string) => dentalSittingApi.delete(sittingId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: clinicalKeys.sittings() });
      toast({ title: 'Sitting deleted' });
    },
    onError: () => toast({ title: 'Failed to delete sitting', variant: 'destructive' }),
  });
};
