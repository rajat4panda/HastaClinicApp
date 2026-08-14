import api from '@/lib/axios';
import type { CreateDentalCourseRequest, DentalCourse, DentalCourseStatus, DentalMilestoneStatus } from './types';

const BASE = '/dental';

export const dentalCourseApi = {
  list: (params?: { patientId?: string; status?: DentalCourseStatus | '' }) => api.get<DentalCourse[]>(`${BASE}/courses`, { params: { patient_id: params?.patientId || undefined, status: params?.status || undefined } }).then(r => r.data),
  get: (courseId: string) => api.get<DentalCourse>(`${BASE}/courses/${courseId}`).then(r => r.data),
  create: (payload: CreateDentalCourseRequest) => api.post<DentalCourse>(`${BASE}/courses`, payload).then(r => r.data),
  update: (courseId: string, payload: CreateDentalCourseRequest) => api.put<DentalCourse>(`${BASE}/courses/${courseId}`, payload).then(r => r.data),
  updateStatus: (courseId: string, payload: { status: DentalCourseStatus; completedSittings?: number; currentPhase?: string; nextVisitDate?: string }) => api.patch<DentalCourse>(`${BASE}/courses/${courseId}/status`, payload).then(r => r.data),
  updateMilestone: (courseId: string, milestoneId: number, payload: { status: DentalMilestoneStatus; completedAt?: string; notes?: string }) => api.patch<DentalCourse>(`${BASE}/courses/${courseId}/milestones/${milestoneId}`, payload).then(r => r.data),
};
