/**
 * ForcePasswordChange — S23.
 *
 * Shown (via ProtectedRoute) whenever the logged-in user has
 * must_change_password = true — i.e. an admin-created account on first login,
 * or after an admin password reset. Blocks the rest of the app until they set
 * their own password via POST /auth/change-password, which clears the flag.
 */
import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { KeyRound, Loader2 } from 'lucide-react'

import api from '@/lib/axios'
import { useAuthStore } from '@/stores/authStore'

export default function ForcePasswordChange() {
  const user      = useAuthStore((s) => s.user)
  const patchUser = useAuthStore((s) => s.patchUser)
  const clearAuth = useAuthStore((s) => s.clearAuth)

  const [oldPassword, setOldPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirm, setConfirm]         = useState('')
  const [error, setError]             = useState<string | undefined>()

  const mut = useMutation({
    mutationFn: () =>
      api.post('/auth/change-password', {
        old_password: oldPassword,
        new_password: newPassword,
      }),
    onSuccess: () => {
      // Clear the flag locally so ProtectedRoute lets the app through.
      patchUser({ must_change_password: false })
    },
    onError: (e: any) => {
      setError(e?.response?.data?.detail ?? 'Could not update password. Please try again.')
    },
  })

  const submit = () => {
    setError(undefined)
    if (newPassword.length < 8) {
      setError('New password must be at least 8 characters.')
      return
    }
    if (newPassword !== confirm) {
      setError('New password and confirmation do not match.')
      return
    }
    if (newPassword === oldPassword) {
      setError('New password must be different from the temporary one.')
      return
    }
    mut.mutate()
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-gray-50 p-6">
      <div className="w-full max-w-md rounded-2xl border bg-white p-8 shadow-sm">
        <div className="mb-5 flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-full bg-teal-50 text-teal-600">
            <KeyRound className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-semibold">Set a new password</h1>
            <p className="text-sm text-muted-foreground">
              {user?.full_name ? `Hi ${user.full_name.split(' ')[0]} — ` : ''}
              please choose your own password to continue.
            </p>
          </div>
        </div>

        <div className="flex flex-col gap-3">
          <label className="text-sm font-medium">
            Temporary password
            <input
              type="password"
              autoComplete="current-password"
              className="mt-1 w-full rounded-lg border px-3 py-2 text-sm"
              value={oldPassword}
              onChange={(e) => setOldPassword(e.target.value)}
            />
          </label>
          <label className="text-sm font-medium">
            New password
            <input
              type="password"
              autoComplete="new-password"
              className="mt-1 w-full rounded-lg border px-3 py-2 text-sm"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
            />
          </label>
          <label className="text-sm font-medium">
            Confirm new password
            <input
              type="password"
              autoComplete="new-password"
              className="mt-1 w-full rounded-lg border px-3 py-2 text-sm"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
            />
          </label>

          {error && <p className="text-sm text-red-600">{error}</p>}

          <button
            onClick={submit}
            disabled={mut.isPending || !oldPassword || !newPassword || !confirm}
            className="mt-2 inline-flex items-center justify-center gap-2 rounded-lg bg-teal-600 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-teal-700 disabled:opacity-50"
          >
            {mut.isPending ? <><Loader2 className="h-4 w-4 animate-spin" /> Updating…</> : 'Update password'}
          </button>

          <button
            onClick={() => clearAuth()}
            className="mt-1 text-center text-xs text-muted-foreground hover:underline"
          >
            Sign out instead
          </button>
        </div>
      </div>
    </div>
  )
}
