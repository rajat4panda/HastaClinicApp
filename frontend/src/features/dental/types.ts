export type DentalCourseStatus = "PLANNED" | "ACTIVE" | "COMPLETED" | "ON_HOLD" | "CANCELLED";
export type DentalMilestoneStatus = "PENDING" | "IN_PROGRESS" | "COMPLETED" | "SKIPPED";

export interface DentalCourseMilestone {
  milestoneId: number;
  courseId: string;
  seqNo: number;
  title: string;
  description?: string;
  sittingNumber?: number | null;
  dueDate?: string | null;
  completedAt?: string | null;
  status: DentalMilestoneStatus;
  reminderOffsetHours?: number | null;
  notes?: string;
}

export interface DentalCourse {
  courseId: string;
  patientId: string;
  patientName: string;
  treatmentPlanId?: string | null;
  treatmentPlanName?: string | null;
  branchId: string;
  doctorId?: string | null;
  doctorName?: string | null;
  courseName: string;
  protocolName?: string | null;
  status: DentalCourseStatus;
  totalPlannedSittings: number;
  completedSittings: number;
  progressPercent: number;
  currentPhase?: string | null;
  startDate?: string | null;
  targetEndDate?: string | null;
  nextVisitDate?: string | null;
  reminderEnabled: boolean;
  progressNotes?: string;
  milestones: DentalCourseMilestone[];
  createdAt: string;
  updatedAt: string;
}

export interface DentalCourseMilestoneInput {
  milestoneId?: number;
  seqNo?: number;
  title: string;
  description?: string;
  sittingNumber?: number;
  dueDate?: string;
  reminderOffsetHours?: number;
  status?: DentalMilestoneStatus;
  notes?: string;
}

export interface CreateDentalCourseRequest {
  patientId: string;
  treatmentPlanId?: string;
  doctorId?: string;
  courseName: string;
  protocolName?: string;
  totalPlannedSittings: number;
  currentPhase?: string;
  startDate?: string;
  targetEndDate?: string;
  nextVisitDate?: string;
  reminderEnabled?: boolean;
  progressNotes?: string;
  milestones?: DentalCourseMilestoneInput[];
}
