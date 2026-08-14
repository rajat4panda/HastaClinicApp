/**
 * BranchSwitcher — P3-15
 *
 * Dropdown visible only to SUPER_ADMIN users. Fetches all active branches
 * from GET /api/v1/admin/branches, lets the admin pick one, and sets
 * activeBranchId in the auth store. The axios interceptor then injects
 * X-Branch-Id on every subsequent request.
 *
 * After switching, TanStack Query cache is invalidated so all data refetches
 * against the new branch context.
 */
import { useQueryClient }  from '@tanstack/react-query'
import { useQuery }         from '@tanstack/react-query'
import { Building2, ChevronDown, Check } from 'lucide-react'

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Button }           from '@/components/ui/button'
import { useAuthStore, selectActiveBranch } from '@/stores/authStore'
import api                  from '@/lib/axios'

interface BranchOption {
  id:        string
  name:      string
  code:      string
  is_active: boolean
}

async function fetchBranches(): Promise<BranchOption[]> {
  const { data } = await api.get<BranchOption[]>('/admin/branches')
  return data
}

export function BranchSwitcher() {
  const { user, setActiveBranch } = useAuthStore()
  const activeBranchId            = useAuthStore(selectActiveBranch)
  const queryClient               = useQueryClient()

  const { data: branches = [], isLoading } = useQuery({
    queryKey: ['admin', 'branches'],
    queryFn:  fetchBranches,
    staleTime: 5 * 60_000,
    enabled:  user?.role === 'SUPER_ADMIN',
  })

  if (user?.role !== 'SUPER_ADMIN') return null

  const activeBranch = branches.find(b => b.id === activeBranchId)
  const displayName  = activeBranch?.name ?? activeBranch?.code ?? 'All Branches'

  function handleSelect(branchId: string) {
    setActiveBranch(branchId)
    // Flush all cached queries so every page refetches with the new branch context
    queryClient.invalidateQueries()
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="outline"
          size="sm"
          className="h-8 gap-1.5 border-dashed border-red-200 bg-red-50
                     text-red-700 hover:bg-red-100 hover:border-red-300
                     text-xs font-medium max-w-[160px]"
          disabled={isLoading}
        >
          <Building2 size={13} strokeWidth={2} className="shrink-0" />
          <span className="truncate">{displayName}</span>
          <ChevronDown size={12} strokeWidth={2} className="shrink-0 opacity-60" />
        </Button>
      </DropdownMenuTrigger>

      <DropdownMenuContent align="end" className="w-52">
        <DropdownMenuLabel className="text-xs text-gray-500">
          Switch branch context
        </DropdownMenuLabel>
        <DropdownMenuSeparator />

        {isLoading && (
          <DropdownMenuItem disabled>
            <span className="text-xs text-gray-400">Loading branches…</span>
          </DropdownMenuItem>
        )}

        {branches.map(branch => (
          <DropdownMenuItem
            key={branch.id}
            onSelect={() => handleSelect(branch.id)}
            className="gap-2 cursor-pointer"
          >
            <Check
              size={13}
              className={activeBranchId === branch.id ? 'opacity-100 text-teal-600' : 'opacity-0'}
            />
            <div className="flex flex-col min-w-0">
              <span className="text-sm font-medium truncate">{branch.name}</span>
              <span className="text-xs text-gray-400 font-mono">{branch.code}</span>
            </div>
          </DropdownMenuItem>
        ))}

        {!isLoading && branches.length === 0 && (
          <DropdownMenuItem disabled>
            <span className="text-xs text-gray-400">No branches found</span>
          </DropdownMenuItem>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
