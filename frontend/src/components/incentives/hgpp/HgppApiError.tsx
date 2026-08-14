/**
 * HgppApiError.tsx — shared error panel for the HGPP tab.
 *
 * The HGPP endpoints only exist after the 077 migration + backend
 * restart, and stale dist/ assets are a recurring deploy trap — so the
 * error panel names the likely cause per status code instead of a
 * generic "something went wrong".
 */
import { AlertCircle } from 'lucide-react'

const HINTS: Record<number, string> = {
  404: 'The HGPP endpoints are not mounted — the backend is likely running pre-S31 code. Redeploy the backend and restart the container.',
  500: 'Server error — most likely migration 077_hgpp_doctor_pay has not been applied. Run `alembic upgrade head` and restart the backend.',
  403: 'Your account is not a manager of this branch. HGPP requires BRANCH_MGR of the branch or SUPER_ADMIN.',
  401: 'Session expired — log in again.',
}

export function HgppApiError({ error, what }: { error: unknown; what: string }) {
  const status: number | undefined = (error as any)?.response?.status
  const detail: string | undefined = (error as any)?.response?.data?.detail
  const hint = status !== undefined ? HINTS[status] : undefined

  return (
    <div className="flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3.5 text-sm text-rose-800">
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
      <div>
        <p className="font-medium">
          Couldn't load the {what}
          {status !== undefined && <span className="font-normal"> (HTTP {status})</span>}
        </p>
        {detail && <p className="mt-0.5">{detail}</p>}
        {hint && <p className="mt-1 text-rose-700">{hint}</p>}
        {status === undefined && (
          <p className="mt-0.5">
            No response from the API — check that the backend is reachable.
          </p>
        )}
      </div>
    </div>
  )
}
