import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { dentalCourseApi } from './api';
import type { CreateDentalCourseRequest } from './types';

const key = {
  all: ['dental-courses'] as const,
  list: (patientId?: string, status?: string) => [...key.all, patientId || 'all', status || 'all'] as const,
  detail: (courseId: string) => [...key.all, 'detail', courseId] as const,
};

export const useDentalCourses = (params?: { patientId?: string; status?: string }) =>
  useQuery({ queryKey: key.list(params?.patientId, params?.status), queryFn: () => dentalCourseApi.list({ patientId: params?.patientId, status: (params?.status || '') as any }) });

export const useCreateDentalCourse = () => {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (payload: CreateDentalCourseRequest) => dentalCourseApi.create(payload), onSuccess: () => qc.invalidateQueries({ queryKey: key.all }) });
};

export const useUpdateDentalCourseStatus = () => {
  const qc = useQueryClient();
  return useMutation({ mutationFn: ({ courseId, ...payload }: { courseId: string; status: any; completedSittings?: number; currentPhase?: string; nextVisitDate?: string }) => dentalCourseApi.updateStatus(courseId, payload), onSuccess: (data) => { qc.invalidateQueries({ queryKey: key.all }); qc.setQueryData(key.detail(data.courseId), data); } });
};

export const useUpdateDentalMilestone = () => {
  const qc = useQueryClient();
  return useMutation({ mutationFn: ({ courseId, milestoneId, ...payload }: { courseId: string; milestoneId: number; status: any; completedAt?: string; notes?: string }) => dentalCourseApi.updateMilestone(courseId, milestoneId, payload), onSuccess: (data) => { qc.invalidateQueries({ queryKey: key.all }); qc.setQueryData(key.detail(data.courseId), data); } });
};
