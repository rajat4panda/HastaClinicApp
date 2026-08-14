// src/components/booking/StepBranch.tsx
import React, { useEffect, useState } from "react";
import { bookingApi, PublicBranch, PublicService } from "@/lib/bookingApi";

interface Props {
  service: PublicService;
  selected: PublicBranch | null;
  onSelect: (b: PublicBranch) => void;
}

export function StepBranch({ service, selected, onSelect }: Props) {
  const [branches, setBranches] = useState<PublicBranch[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    bookingApi
      .getBranches(service.id)
      .then(setBranches)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [service.id]);

  if (loading) return <LoadingList />;
  if (error)
    return (
      <div className="rounded-xl border border-red-800 bg-red-900/20 p-4 text-red-400 text-sm">
        Failed to load branches: {error}
      </div>
    );

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-xl font-semibold text-white">Choose a branch</h2>
        <p className="text-slate-400 text-sm mt-1">
          Showing branches that offer <span className="text-teal-400">{service.name}</span>
        </p>
      </div>

      <div className="space-y-3">
        {branches.map((b) => (
          <button
            key={b.id}
            onClick={() => onSelect(b)}
            className={`w-full text-left rounded-xl border p-4 transition-all ${
              selected?.id === b.id
                ? "border-teal-500 bg-teal-500/10 ring-1 ring-teal-500"
                : "border-slate-700 bg-slate-800/60 hover:border-slate-500 hover:bg-slate-800"
            }`}
          >
            <div className="flex items-center gap-3">
              {/* Icon */}
              <div className="w-10 h-10 rounded-lg bg-slate-700 flex items-center justify-center shrink-0">
                <LocationIcon />
              </div>
              <div className="min-w-0 flex-1">
                <p className="font-medium text-white">{b.name}</p>
                <p className="text-xs text-slate-400 mt-0.5 truncate">{b.address}, {b.city}</p>
                <p className="text-xs text-slate-500 mt-0.5">{b.phone}</p>
              </div>
              {selected?.id === b.id && (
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

      {branches.length === 0 && (
        <p className="text-center text-slate-500 py-8">
          No branches available for this service.
        </p>
      )}
    </div>
  );
}

function LocationIcon() {
  return (
    <svg className="w-5 h-5 text-teal-400" viewBox="0 0 20 20" fill="none">
      <path
        d="M10 2C7.24 2 5 4.24 5 7c0 3.75 5 11 5 11s5-7.25 5-11c0-2.76-2.24-5-5-5zm0 6.5A1.5 1.5 0 1110 5a1.5 1.5 0 010 3.5z"
        fill="currentColor"
      />
    </svg>
  );
}

function LoadingList() {
  return (
    <div className="space-y-3">
      {Array.from({ length: 3 }).map((_, i) => (
        <div key={i} className="h-20 rounded-xl bg-slate-800 animate-pulse" />
      ))}
    </div>
  );
}
