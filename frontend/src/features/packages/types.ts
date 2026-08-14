export type PackageCategory = 'SKIN' | 'HAIR' | 'DENTAL' | 'AESTHETIC' | 'WELLNESS'
export type PackageStatus = 'ACTIVE' | 'EXPIRED' | 'EXHAUSTED' | 'CANCELLED'

export interface PackageItem {
  itemId: string
  serviceName: string
  serviceCode?: string | null
  sessionsIncluded: number
  sortOrder: number
  notes?: string | null
}

export interface PackageMaster {
  packageId: string
  branchId: string
  name: string
  description?: string | null
  category: PackageCategory
  totalSessions: number
  validityDays: number
  price: number
  gstRate: number
  isActive: boolean
  items: PackageItem[]
  createdAt: string
  updatedAt: string
}

export interface PatientPackageSession {
  sessionId: string
  sessionNumber: number
  consumedAt: string
  consultationId?: string | null
  serviceName?: string | null
  notes?: string | null
  createdAt: string
}

export interface PatientPackage {
  patientPackageId: string
  patientId: string
  patientName: string
  packageId: string
  packageName: string
  category: PackageCategory
  purchaseDate: string
  expiryDate: string
  sessionsTotal: number
  sessionsUsed: number
  sessionsRemaining: number
  status: PackageStatus
  notes?: string | null
  sessions: PatientPackageSession[]
  createdAt: string
  updatedAt: string
}
