/**
 * HASTA — Centralised TanStack Query key factory.
 * All query keys defined here to prevent typos and enable precise invalidation.
 */
export const queryKeys = {
  // Auth
  me: ['auth', 'me'] as const,

  // Branches
  branches:       () => ['branches']          as const,
  branch:      (id: string) => ['branches', id]    as const,

  // Patients
  patients:       (filters?: object) => ['patients', filters]       as const,
  patient:     (id: string)          => ['patients', 'detail', id]  as const,

  // Appointments
  appointments:   (filters?: object) => ['appointments', filters]      as const,
  appointment: (id: string)          => ['appointments', 'detail', id] as const,
  queue:       (branchId: string)    => ['appointments', 'queue', branchId] as const,

  // Clinical
  treatmentPlans: (patientId: string) => ['clinical', 'plans', patientId]  as const,
  soapNotes:   (sessionId: string)    => ['clinical', 'soap', sessionId]   as const,

  // Packages
  packages:    (patientId: string) => ['packages', patientId] as const,

  // Invoices
  invoices:    (filters?: object) => ['invoices', filters]       as const,
  invoice:  (id: string)          => ['invoices', 'detail', id]  as const,

  // Payments
  payments:    (invoiceId: string) => ['payments', invoiceId] as const,

  // Inventory
  products:    (filters?: object) => ['inventory', 'products', filters] as const,
  stockLedger: (productId: string) => ['inventory', 'ledger', productId] as const,

  // Reports
  dsr:         (date: string, branchId: string) => ['reports', 'dsr', date, branchId] as const,
  appointmentReport: (filters?: object) => ['reports', 'appointments', filters] as const,

  // Zoho sync
  zohoSyncLog: (filters?: object) => ['zoho', 'sync-log', filters] as const,
}
