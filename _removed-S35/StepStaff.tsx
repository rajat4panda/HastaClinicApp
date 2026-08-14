// src/components/booking/StepStaff.tsx
import React, { useEffect, useState } from "react";
import { bookingApi, PublicBranch, PublicService, PublicStaff } from "@/lib/bookingApi";

// Sentinel for "any available staff" — we pick first available at slot time
export const ANY_STAFF: PublicStaff = { id: -1, full_name: "Any Available", specialization: "We'll assign the best available practitioner" };

interface Props {
  service: PublicService;
  branch: PublicBranch;
  selected: PublicStaff | null;
  onSelect: (s: PublicStaff) => void;
}

export function StepStaff({ service, branch, selected, onSelect }: Props) {
  const [staff, setStaff] = useState<PublicStaff[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    bookingApi
      .getStaff(branch.id, service.id)
      .then(setStaff)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [branch.id, service.id]);

  if (loading) return <LoadingList />;
  if (error)
    return (
      <div className="rounded-xl border border-red-800 bg-red-900/20 p-4 text-red-400 text-sm">
        Failed to load staff: {error}
      </div>
    );

  const all = [ANY_STAFF, ...staff];

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-xl font-semibold text-white">Choose a practitioner</h2>
        <p className="text-slate-400 text-sm mt-1">
          At <span className="text-teal-400">{branch.name}</span>
        </p>
      </div>

      <div className="space-y-3">
        {all.map((s) => (
          <button
            key={s.id}
            onClick={() => onSelect(s)}
            className={`w-full text-left rounded-xl border p-4 transition-all ${
              selected?.id === s.id
                ? "border-teal-500 bg-teal-500/10 ring-1 ring-teal-500"
                : "border-slate-700 bg-slate-800/60 hover:border-slate-500 hover:bg-slate-800"
            }`}
          >
            <div className="flex items-center gap-3">
              <Avatar name={s.full_name} isAny={s.id === -1} />
              <div className="min-w-0 flex-1">
                <p className="font-medium text-white">{s.full_name}</p>
                {s.specialization && (
                  <p className="text-xs text-slate-400 mt-0.5">{s.specialization}</p>
                )}
              </div>
              {selected?.id === s.id && (
                <div className="shrink-0 w-5 h-5 rounded-full bg-teal-500 flex items-center justify-center">
                  <svg className="w-3 h-3 text-white" viewBox="0 0 12 12" fill="none">
                    <path d="M2 6l2.5 2.5L10 3.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
                  </svg>
                </div>
              )}
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}

function Avatar({ name, isAny }: { name: string; isAny: boolean }) {
  const initials = isAny
    ? "?"
    : name
        .split(" ")
        .slice(0, 2)
        .map((w) => w[0])
        .join("")
        .toUpperCase();

  return (
    <div
      className={`w-10 h-10 rounded-full flex items-center justify-center shrink-0 text-sm font-semibold ${
        isAny ? "bg-slate-600 text-slate-300 border border-dashed border-slate-500" : "bg-teal-700 text-teal-100"
      }`}
    >
      {initials}
    </div>
  );
}

function LoadingList() {
  return (
    <div className="space-y-3">
      {Array.from({ length: 3 }).map((_, i) => (
        <div key={i} className="h-16 rounded-xl bg-slate-800 animate-pulse" />
      ))}
    </div>
  );
}
