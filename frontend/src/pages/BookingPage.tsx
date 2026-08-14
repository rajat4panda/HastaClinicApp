// src/pages/BookingPage.tsx
// Public page — no RoleGuard, no sidebar.
// Route: /book   (add to routes.tsx outside the authenticated layout)

import React, { useState } from "react";
import { BookingOut, PublicBranch, PublicService, PublicStaff } from "@/lib/bookingApi";
import { bookingApi } from "@/lib/bookingApi";
import { BookingProgress } from "@/components/booking/BookingProgress";
import { StepService } from "@/components/booking/StepService";
import { StepBranch } from "@/components/booking/StepBranch";
import { StepStaff, ANY_STAFF } from "@/components/booking/StepStaff";
import { StepSlot } from "@/components/booking/StepSlot";
import { StepDetails, PatientDetails } from "@/components/booking/StepDetails";
import { StepConfirm } from "@/components/booking/StepConfirm";

// ─── State ─────────────────────────────────────────────────────────────────────
interface WizardState {
  step: 1 | 2 | 3 | 4 | 5 | 6;
  service: PublicService | null;
  branch: PublicBranch | null;
  staff: PublicStaff | null;
  slot: string | null; // ISO datetime
  details: PatientDetails;
  booking: BookingOut | null;
}

const EMPTY_DETAILS: PatientDetails = { name: "", phone: "", email: "", notes: "" };
const INITIAL: WizardState = {
  step: 1,
  service: null,
  branch: null,
  staff: null,
  slot: null,
  details: EMPTY_DETAILS,
  booking: null,
};

// ─── Validation ────────────────────────────────────────────────────────────────
function validateDetails(d: PatientDetails): Partial<PatientDetails> {
  const errors: Partial<PatientDetails> = {};
  if (!d.name.trim()) errors.name = "Name is required";
  if (!d.phone.trim()) errors.phone = "Phone number is required";
  else if (!/^[+\d\s\-()]{7,15}$/.test(d.phone.trim()))
    errors.phone = "Enter a valid phone number";
  if (d.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(d.email))
    errors.email = "Enter a valid email address";
  return errors;
}

// ─── Component ─────────────────────────────────────────────────────────────────
export default function BookingPage() {
  const [state, setState] = useState<WizardState>(INITIAL);
  const [detailErrors, setDetailErrors] = useState<Partial<PatientDetails>>({});
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const update = (patch: Partial<WizardState>) =>
    setState((prev) => ({ ...prev, ...patch }));

  // ── Step navigation ──────────────────────────────────────────────────────────
  const goBack = () => {
    if (state.step > 1 && state.step < 6) {
      update({ step: (state.step - 1) as WizardState["step"] });
    }
  };

  // Step 1 → 2
  const onServiceSelect = (service: PublicService) =>
    update({ service, branch: null, staff: null, slot: null, step: 2 });

  // Step 2 → 3
  const onBranchSelect = (branch: PublicBranch) =>
    update({ branch, staff: null, slot: null, step: 3 });

  // Step 3 → 4
  const onStaffSelect = (staff: PublicStaff) =>
    update({ staff, slot: null, step: 4 });

  // Step 4 → 5  (slot already locked)
  const onSlotSelect = (slot: string) => update({ slot, step: 5 });

  // Step 5 → confirm
  const onDetailsChange = (details: PatientDetails) => {
    update({ details });
    if (Object.keys(detailErrors).length) {
      setDetailErrors(validateDetails(details));
    }
  };

  const onSubmit = async () => {
    const errors = validateDetails(state.details);
    if (Object.keys(errors).length) {
      setDetailErrors(errors);
      return;
    }

    if (!state.service || !state.branch || !state.staff || !state.slot) return;

    // Resolve staff: if "any", we'd ideally re-query — for now, send id=-1
    // and let the backend assign. Alternatively, require real staff selection.
    // Here we guard against it:
    if (state.staff.id === -1) {
      setSubmitError("Please select a specific practitioner before confirming.");
      return;
    }

    setSubmitting(true);
    setSubmitError(null);
    try {
      const booking = await bookingApi.createBooking({
        service_id: state.service.id,
        branch_id: state.branch.id,
        staff_id: state.staff.id,
        slot_datetime: state.slot,
        patient_name: state.details.name.trim(),
        patient_phone: state.details.phone.trim(),
        patient_email: state.details.email.trim() || undefined,
        notes: state.details.notes.trim() || undefined,
      });
      update({ booking, step: 6 });
    } catch (e: any) {
      setSubmitError(e.message ?? "Booking failed. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  const onNewBooking = () => setState(INITIAL);

  // ── Render ───────────────────────────────────────────────────────────────────
  const showBackButton = state.step > 1 && state.step < 6;

  return (
    <div className="min-h-screen bg-slate-900 flex flex-col">
      {/* Header */}
      <header className="border-b border-slate-800 bg-slate-900/80 backdrop-blur-sm sticky top-0 z-10">
        <div className="max-w-2xl mx-auto px-4 py-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-teal-500 flex items-center justify-center">
              <svg className="w-4 h-4 text-white" viewBox="0 0 16 16" fill="none">
                <path d="M8 1L2 4v5c0 3.3 2.6 6.4 6 7 3.4-.6 6-3.7 6-7V4L8 1z" fill="currentColor" opacity=".3"/>
                <path d="M5 8l2 2 4-4" stroke="white" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
              </svg>
            </div>
            <span className="font-semibold text-white tracking-tight">HASTA</span>
            <span className="text-slate-500 text-sm hidden sm:inline">· Online Booking</span>
          </div>
          {state.step < 6 && (
            <span className="text-xs text-slate-500">Step {state.step} of 5</span>
          )}
        </div>
      </header>

      {/* Main */}
      <main className="flex-1 max-w-2xl w-full mx-auto px-4 py-8">
        {/* Progress (steps 1-5 only) */}
        {state.step < 6 && <BookingProgress current={state.step} />}

        {/* Step content */}
        <div className="bg-slate-800/40 border border-slate-700/50 rounded-2xl p-5 sm:p-6">
          {state.step === 1 && (
            <StepService selected={state.service} onSelect={onServiceSelect} />
          )}

          {state.step === 2 && state.service && (
            <StepBranch
              service={state.service}
              selected={state.branch}
              onSelect={onBranchSelect}
            />
          )}

          {state.step === 3 && state.service && state.branch && (
            <StepStaff
              service={state.service}
              branch={state.branch}
              selected={state.staff}
              onSelect={onStaffSelect}
            />
          )}

          {state.step === 4 && state.service && state.staff && (
            <StepSlot
              service={state.service}
              staff={state.staff}
              selectedSlot={state.slot}
              onSelect={onSlotSelect}
            />
          )}

          {state.step === 5 && (
            <div className="space-y-5">
              {/* Booking summary bar */}
              {state.service && state.branch && state.staff && state.slot && (
                <BookingSummaryBar
                  service={state.service}
                  branch={state.branch}
                  staff={state.staff}
                  slot={state.slot}
                />
              )}
              <StepDetails
                details={state.details}
                onChange={onDetailsChange}
                errors={detailErrors}
              />
              {submitError && (
                <div className="rounded-lg bg-red-900/20 border border-red-800 text-red-400 text-sm px-4 py-3">
                  {submitError}
                </div>
              )}
            </div>
          )}

          {state.step === 6 && state.booking && (
            <StepConfirm booking={state.booking} onNewBooking={onNewBooking} />
          )}
        </div>

        {/* Navigation footer */}
        {state.step < 6 && (
          <div className="flex items-center justify-between mt-6">
            <button
              onClick={goBack}
              disabled={!showBackButton}
              className={`flex items-center gap-1.5 px-4 py-2 rounded-xl text-sm transition-all ${
                showBackButton
                  ? "text-slate-300 hover:text-white hover:bg-slate-700"
                  : "invisible"
              }`}
            >
              <svg className="w-4 h-4" viewBox="0 0 16 16" fill="none">
                <path d="M10 12L6 8l4-4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
              </svg>
              Back
            </button>

            {/* Step 5 confirm button */}
            {state.step === 5 && (
              <button
                onClick={onSubmit}
                disabled={submitting}
                className="flex items-center gap-2 px-6 py-2.5 rounded-xl bg-teal-500 hover:bg-teal-400 text-white font-medium text-sm transition-all disabled:opacity-60 disabled:cursor-not-allowed"
              >
                {submitting ? (
                  <>
                    <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                    Confirming…
                  </>
                ) : (
                  "Confirm Booking"
                )}
              </button>
            )}
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="border-t border-slate-800 py-4 text-center text-xs text-slate-600">
        Powered by HASTA · Secure & Encrypted
      </footer>
    </div>
  );
}

// ── Mini summary bar shown above the details form ──────────────────────────────
function BookingSummaryBar({
  service,
  branch,
  staff,
  slot,
}: {
  service: PublicService;
  branch: PublicBranch;
  staff: PublicStaff;
  slot: string;
}) {
  // Parse the ISO datetime string as local time by replacing the separator
  // so it's unambiguous across all browsers (no trailing 'Z' = local time).
  const dt = new Date(slot.replace('T', ' '))
  const formatted = dt.toLocaleString("en-IN", {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });

  return (
    <div className="rounded-xl bg-slate-900/60 border border-slate-700 p-4 space-y-2">
      <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Your Booking</p>
      <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
        <SummaryItem label="Service" value={service.name} />
        <SummaryItem label="Branch" value={branch.name} />
        <SummaryItem label="With" value={staff.full_name} />
        <SummaryItem label="When" value={formatted} highlight />
      </div>
    </div>
  );
}

function SummaryItem({ label, value, highlight }: { label: string; value: string; highlight?: boolean }) {
  return (
    <div>
      <p className="text-xs text-slate-500">{label}</p>
      <p className={`font-medium truncate ${highlight ? "text-teal-300" : "text-white"}`}>{value}</p>
    </div>
  );
}
