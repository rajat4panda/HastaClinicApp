import { useMemo, useState } from 'react';
import { CalendarDays, CheckCircle2, Clock3, Plus, RefreshCcw, Stethoscope } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Badge } from '@/components/ui/badge';
import { useDentalCourses, useCreateDentalCourse, useUpdateDentalCourseStatus, useUpdateDentalMilestone } from '../hooks';
import type { DentalCourse, DentalCourseStatus } from '../types';

const statusOptions: DentalCourseStatus[] = ['PLANNED', 'ACTIVE', 'COMPLETED', 'ON_HOLD', 'CANCELLED'];

function ProgressBar({ value }: { value: number }) {
  return <div className="h-2 rounded-full bg-slate-100"><div className="h-2 rounded-full bg-teal-500 transition-all" style={{ width: `${Math.max(0, Math.min(100, value))}%` }} /></div>;
}

export default function DentalCoursesPage() {
  const [patientId, setPatientId] = useState('');
  const [courseName, setCourseName] = useState('Smile Makeover Course');
  const [protocolName, setProtocolName] = useState('Root Canal + Crown Protocol');
  const [totalPlannedSittings, setTotalPlannedSittings] = useState(4);
  const [statusFilter, setStatusFilter] = useState<DentalCourseStatus | ''>('');
  const [selectedCourseId, setSelectedCourseId] = useState<string>('');

  const { data: courses = [], isLoading, refetch } = useDentalCourses({ status: statusFilter });
  const createCourse = useCreateDentalCourse();
  const updateCourseStatus = useUpdateDentalCourseStatus();
  const updateMilestone = useUpdateDentalMilestone();

  const selectedCourse = useMemo(() => courses.find(item => item.courseId === selectedCourseId) || courses[0], [courses, selectedCourseId]);

  const createQuickCourse = async () => {
    if (!patientId.trim()) return;
    const payload = {
      patientId: patientId.trim(),
      courseName,
      protocolName,
      totalPlannedSittings,
      currentPhase: 'Diagnosis',
      reminderEnabled: true,
      milestones: Array.from({ length: Math.max(totalPlannedSittings, 1) }, (_, index) => ({
        seqNo: index + 1,
        title: `Sitting ${index + 1}`,
        sittingNumber: index + 1,
        reminderOffsetHours: 24,
        status: 'PENDING' as const,
      })),
    };
    const created = await createCourse.mutateAsync(payload);
    setSelectedCourseId(created.courseId);
    setPatientId('');
  };

  return (
    <div className="space-y-6 p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[#2E4057]">Dental Courses</h1>
          <p className="text-sm text-muted-foreground">Batch D: protocol-based courses, milestone tracking, reminder hooks, and progress view.</p>
        </div>
        <Button variant="outline" onClick={() => refetch()}><RefreshCcw className="mr-2 h-4 w-4" /> Refresh</Button>
      </div>

      <div className="grid gap-6 xl:grid-cols-[360px_minmax(0,1fr)]">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Plus className="h-4 w-4" /> Quick course setup</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-2"><Label>Patient ID</Label><Input value={patientId} onChange={(e) => setPatientId(e.target.value)} placeholder="Paste patient UUID" /></div>
            <div className="space-y-2"><Label>Course name</Label><Input value={courseName} onChange={(e) => setCourseName(e.target.value)} /></div>
            <div className="space-y-2"><Label>Protocol</Label><Input value={protocolName} onChange={(e) => setProtocolName(e.target.value)} /></div>
            <div className="space-y-2"><Label>Planned sittings</Label><Input type="number" min={1} value={totalPlannedSittings} onChange={(e) => setTotalPlannedSittings(Number(e.target.value) || 1)} /></div>
            <Button className="w-full" onClick={createQuickCourse} disabled={createCourse.isPending || !patientId.trim()}>
              <Stethoscope className="mr-2 h-4 w-4" /> Create dental course
            </Button>
            <p className="text-xs text-muted-foreground">This creates a course shell plus auto-generated milestones. The doctor can then update milestone completion and next visit planning.</p>
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <CardTitle>Course tracker</CardTitle>
                <select className="h-9 rounded-md border bg-white px-3 text-sm" value={statusFilter} onChange={(e) => setStatusFilter((e.target.value || '') as DentalCourseStatus | '')}>
                  <option value="">All statuses</option>
                  {statusOptions.map((status) => <option key={status} value={status}>{status.replace('_', ' ')}</option>)}
                </select>
              </div>
            </CardHeader>
            <CardContent>
              <div className="grid gap-3 md:grid-cols-2">
                {isLoading && <div className="text-sm text-muted-foreground">Loading courses…</div>}
                {!isLoading && courses.length === 0 && <div className="text-sm text-muted-foreground">No dental courses created yet.</div>}
                {courses.map((course) => (
                  <button key={course.courseId} className={`rounded-xl border p-4 text-left transition hover:border-teal-300 hover:shadow-sm ${selectedCourse?.courseId === course.courseId ? 'border-teal-500 bg-teal-50/40' : 'border-slate-200 bg-white'}`} onClick={() => setSelectedCourseId(course.courseId)}>
                    <div className="mb-2 flex items-center justify-between gap-3">
                      <div>
                        <div className="font-semibold text-slate-900">{course.courseName}</div>
                        <div className="text-xs text-muted-foreground">{course.patientName}</div>
                      </div>
                      <Badge variant="outline">{course.status}</Badge>
                    </div>
                    <div className="space-y-2 text-sm text-slate-600">
                      <div className="flex items-center gap-2"><CalendarDays className="h-4 w-4" /> Next visit: {course.nextVisitDate || 'Not scheduled'}</div>
                      <div className="flex items-center gap-2"><Clock3 className="h-4 w-4" /> {course.completedSittings}/{course.totalPlannedSittings} sittings completed</div>
                      <ProgressBar value={course.progressPercent} />
                    </div>
                  </button>
                ))}
              </div>
            </CardContent>
          </Card>

          {selectedCourse && (
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <CardTitle>{selectedCourse.courseName}</CardTitle>
                    <p className="text-sm text-muted-foreground">{selectedCourse.protocolName || 'Protocol pending'} • Dr. {selectedCourse.doctorName || 'Unassigned'}</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {statusOptions.map((status) => (
                      <Button key={status} size="sm" variant={selectedCourse.status === status ? 'default' : 'outline'} onClick={() => updateCourseStatus.mutate({ courseId: selectedCourse.courseId, status, completedSittings: selectedCourse.completedSittings, currentPhase: selectedCourse.currentPhase || undefined, nextVisitDate: selectedCourse.nextVisitDate || undefined })}>{status}</Button>
                    ))}
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-5">
                <div className="grid gap-4 md:grid-cols-4">
                  <div className="rounded-lg border p-4"><div className="text-xs uppercase text-muted-foreground">Progress</div><div className="mt-2 text-2xl font-semibold">{selectedCourse.progressPercent}%</div></div>
                  <div className="rounded-lg border p-4"><div className="text-xs uppercase text-muted-foreground">Current phase</div><div className="mt-2 text-sm font-medium">{selectedCourse.currentPhase || 'Not set'}</div></div>
                  <div className="rounded-lg border p-4"><div className="text-xs uppercase text-muted-foreground">Next visit</div><div className="mt-2 text-sm font-medium">{selectedCourse.nextVisitDate || 'Pending'}</div></div>
                  <div className="rounded-lg border p-4"><div className="text-xs uppercase text-muted-foreground">Reminder hooks</div><div className="mt-2 text-sm font-medium">{selectedCourse.reminderEnabled ? 'Enabled' : 'Disabled'}</div></div>
                </div>
                <ProgressBar value={selectedCourse.progressPercent} />
                <div className="space-y-3">
                  <h3 className="font-semibold text-slate-900">Milestone tracker</h3>
                  {selectedCourse.milestones.map((milestone) => (
                    <div key={milestone.milestoneId} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4">
                      <div>
                        <div className="font-medium">{milestone.seqNo}. {milestone.title}</div>
                        <div className="text-sm text-muted-foreground">Sitting #{milestone.sittingNumber || '—'} • Due {milestone.dueDate || 'TBD'} • Reminder {milestone.reminderOffsetHours ?? 24}h before</div>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {['PENDING', 'IN_PROGRESS', 'COMPLETED', 'SKIPPED'].map((status) => (
                          <Button key={status} size="sm" variant={milestone.status === status ? 'default' : 'outline'} onClick={() => updateMilestone.mutate({ courseId: selectedCourse.courseId, milestoneId: milestone.milestoneId, status: status as any, completedAt: status === 'COMPLETED' ? new Date().toISOString().slice(0, 10) : undefined })}>
                            {status === 'COMPLETED' ? <CheckCircle2 className="mr-1 h-4 w-4" /> : null}{status}
                          </Button>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
