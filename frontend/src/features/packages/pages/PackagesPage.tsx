/**
 * HASTA — Packages · Editorial Wellness
 *
 * Three sections stacked vertically-on-mobile, split-on-xl:
 *
 *   ┌──────────────┬─────────────────────────────────┐
 *   │ Builder      │ Catalogue (grid of packages)    │
 *   │ 380 px       │                                 │
 *   │ ─ meta       │ ─ selected package preview       │
 *   │ ─ pricing    │                                 │
 *   │ ─ items      │ Patient utilisation             │
 *   │ ─ save CTA   │ ─ per-entitlement progress card │
 *   └──────────────┴─────────────────────────────────┘
 *
 * Hooks + payload preserved verbatim:
 *   usePackageMasters          GET  /packages
 *   usePatientPackages         GET  /patients/packages
 *   useCreatePackage           POST /packages
 *   usePurchasePackage         POST /packages/purchase
 *   useConsumePackageSession   POST /packages/entitlements/:id/consume
 */
import { useMemo, useState } from 'react'
import {
  Package2, Sparkles, TicketCheck, RefreshCcw, Plus, Trash2,
  Layers3, IndianRupee, CheckCircle2, Loader2, Calendar, Receipt,
  User as UserIcon,
} from 'lucide-react'
import {
  useCreatePackage,
  usePatientPackages,
  usePackageMasters,
  usePurchasePackage,
  useConsumePackageSession,
} from '../hooks'
import type { PackageCategory, PackageStatus, PatientPackage } from '../types'
import { cn } from '@/lib/utils'

const CATEGORIES: PackageCategory[] = ['SKIN', 'HAIR', 'DENTAL', 'AESTHETIC', 'WELLNESS']

function categoryTint(category: PackageCategory): { bg: string; text: string } {
  switch (category) {
    case 'SKIN':      return { bg: 'var(--kumkum-100)', text: 'var(--kumkum-700)' }
    case 'HAIR':      return { bg: 'var(--gold-100)',   text: 'var(--gold-800)' }
    case 'DENTAL':    return { bg: 'var(--mon-100)',    text: 'var(--mon-800)' }
    case 'AESTHETIC': return { bg: 'var(--kumkum-50)',  text: 'var(--kumkum-700)' }
    case 'WELLNESS':  return { bg: 'var(--mon-100)',    text: 'var(--mon-700)' }
    default:          return { bg: 'var(--linen-200)',  text: 'var(--ink-700)' }
  }
}

function statusTint(status: PackageStatus): { bg: string; text: string; border: string; dot: string } {
  switch (status) {
    case 'ACTIVE':
      return { bg: 'var(--mon-100)',   text: 'var(--mon-800)',    border: 'var(--mon-200)',   dot: 'var(--mon-600)' }
    case 'EXPIRED':
      return { bg: 'var(--linen-200)', text: 'var(--ink-600)',    border: 'var(--linen-400)', dot: 'var(--ink-400)' }
    case 'EXHAUSTED':
      return { bg: 'var(--gold-100)',  text: 'var(--gold-800)',   border: 'var(--gold-300)',  dot: 'var(--gold-500)' }
    case 'CANCELLED':
      return { bg: 'var(--kumkum-50)', text: 'var(--kumkum-700)', border: 'var(--kumkum-100)', dot: 'var(--kumkum-500)' }
  }
}

function fmtRupees(n: number): string {
  return `₹${Number(n).toLocaleString('en-IN')}`
}

// ═══════════════════════════════════════════════════════════════════════════
//  Page
// ═══════════════════════════════════════════════════════════════════════════

export default function PackagesPage() {
  const [categoryFilter, setCategoryFilter] = useState<PackageCategory | ''>('')
  const [statusFilter, setStatusFilter] = useState('')
  const [selectedPackageId, setSelectedPackageId] = useState('')
  const [patientId, setPatientId] = useState('')

  // Builder form
  const [packageName, setPackageName] = useState('Glow Skin Renewal Package')
  const [description, setDescription] = useState('Fixed-price skin / hair package ready for billing integration.')
  const [category, setCategory] = useState<PackageCategory>('SKIN')
  const [totalSessions, setTotalSessions] = useState(6)
  const [validityDays, setValidityDays] = useState(180)
  const [price, setPrice] = useState(12000)
  const [gstRate, setGstRate] = useState(18)
  const [items, setItems] = useState([
    { serviceName: 'Consult Session 1', serviceCode: '', sessionsIncluded: 1, sortOrder: 1, notes: '' },
    { serviceName: 'Consult Session 2', serviceCode: '', sessionsIncluded: 1, sortOrder: 2, notes: '' },
  ])

  const mastersQuery     = usePackageMasters({ category: categoryFilter || undefined })
  const entitlementsQuery = usePatientPackages({
    status: statusFilter || undefined,
    patientId: patientId.trim() || undefined,
  })
  const createPackage   = useCreatePackage()
  const purchasePackage = usePurchasePackage()
  const consumeSession  = useConsumePackageSession()

  const packages        = mastersQuery.data || []
  const patientPackages = entitlementsQuery.data || []
  const selectedPackage = useMemo(
    () => packages.find(p => p.packageId === selectedPackageId) || packages[0],
    [packages, selectedPackageId],
  )

  const submitPackage = async () => {
    const payload = {
      name: packageName, description, category,
      totalSessions, validityDays, price, gstRate,
      isActive: true,
      items: items.filter(i => i.serviceName.trim()).map((i, idx) => ({ ...i, sortOrder: idx + 1 })),
    }
    const created = await createPackage.mutateAsync(payload)
    setSelectedPackageId(created.packageId)
  }

  const purchaseSelectedPackage = async () => {
    if (!patientId.trim() || !selectedPackage) return
    await purchasePackage.mutateAsync({
      patientId: patientId.trim(),
      packageId: selectedPackage.packageId,
    })
  }

  return (
    <div className="page-fade min-h-full" style={{ background: 'var(--linen-50)' }}>
      <div className="max-w-[1500px] mx-auto px-6 lg:px-8 py-6 lg:py-8 space-y-6">
        {/* ── Header ──────────────────────────────────────────────────────── */}
        <header className="flex items-start justify-between gap-4 flex-wrap">
          <div>
            <h1
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '32px',
                fontWeight: 400,
                color: 'var(--ink-900)',
                letterSpacing: '-0.02em',
                lineHeight: 1.1,
              }}
            >
              Packages
            </h1>
            <p
              className="mt-1.5"
              style={{ fontSize: '13.5px', color: 'var(--ink-500)', letterSpacing: '-0.005em' }}
            >
              Design fixed-price packages, sell them to patients, and track session utilisation.
            </p>
          </div>
          <button
            onClick={() => { mastersQuery.refetch(); entitlementsQuery.refetch() }}
            className="inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px] transition-colors duration-considered"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-700)',
              fontWeight: 500,
              letterSpacing: '-0.005em',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
          >
            <RefreshCcw size={13} />
            Refresh
          </button>
        </header>

        <div className="grid gap-5 xl:grid-cols-[380px_minmax(0,1fr)]">
          {/* ── Builder form ──────────────────────────────────────────────── */}
          <section
            className="rounded-2xl overflow-hidden self-start"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              boxShadow: 'var(--shadow-sm)',
            }}
          >
            <div
              className="px-5 py-4"
              style={{
                background: 'linear-gradient(135deg, var(--mon-50), #F1EDE4)',
                borderBottom: '1px solid var(--mon-200)',
              }}
            >
              <div className="flex items-center gap-2">
                <span
                  className="w-7 h-7 rounded-full flex items-center justify-center"
                  style={{ background: 'var(--mon-700)', color: 'var(--linen-50)' }}
                >
                  <Sparkles size={14} />
                </span>
                <h2
                  style={{
                    fontFamily: 'var(--font-display)',
                    fontSize: '17px',
                    fontWeight: 400,
                    color: 'var(--ink-900)',
                    letterSpacing: '-0.015em',
                  }}
                >
                  Build a package
                </h2>
              </div>
              <p className="mt-1" style={{ fontSize: '11.5px', color: 'var(--mon-800)' }}>
                Fixed-price template that patients can purchase.
              </p>
            </div>

            <div className="p-5 space-y-4">
              <div>
                <FieldLabel required>Package name</FieldLabel>
                <TextInput value={packageName} onChange={setPackageName} />
              </div>
              <div>
                <FieldLabel>Description</FieldLabel>
                <TextInput value={description} onChange={setDescription} />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <FieldLabel>Category</FieldLabel>
                  <SelectInput
                    value={category}
                    onChange={(v) => setCategory(v as PackageCategory)}
                    options={CATEGORIES.map(c => ({ value: c, label: c }))}
                  />
                </div>
                <div>
                  <FieldLabel>Total sessions</FieldLabel>
                  <TextInput
                    type="number"
                    value={String(totalSessions)}
                    onChange={(v) => setTotalSessions(Number(v) || 1)}
                    mono
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <FieldLabel>Validity (days)</FieldLabel>
                  <TextInput
                    type="number"
                    value={String(validityDays)}
                    onChange={(v) => setValidityDays(Number(v) || 1)}
                    mono
                  />
                </div>
                <div>
                  <FieldLabel>Price</FieldLabel>
                  <TextInput
                    type="number"
                    value={String(price)}
                    onChange={(v) => setPrice(Number(v) || 0)}
                    mono
                    prefix="₹"
                  />
                </div>
                <div>
                  <FieldLabel>GST %</FieldLabel>
                  <TextInput
                    type="number"
                    value={String(gstRate)}
                    onChange={(v) => setGstRate(Number(v) || 0)}
                    mono
                  />
                </div>
              </div>

              {/* Items */}
              <div>
                <div className="flex items-center justify-between mb-2">
                  <SectionLabel>Package items</SectionLabel>
                  <button
                    type="button"
                    onClick={() =>
                      setItems(prev => [
                        ...prev,
                        { serviceName: `Consult Session ${prev.length + 1}`, serviceCode: '', sessionsIncluded: 1, sortOrder: prev.length + 1, notes: '' },
                      ])
                    }
                    className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[11.5px] transition-colors duration-decisive"
                    style={{
                      background: 'transparent',
                      color: 'var(--ink-600)',
                      fontWeight: 500,
                      letterSpacing: '-0.005em',
                    }}
                    onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
                    onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
                  >
                    <Plus size={11} />
                    Add item
                  </button>
                </div>

                <div className="space-y-2">
                  {items.map((item, index) => (
                    <div
                      key={index}
                      className="rounded-xl p-3 space-y-2"
                      style={{
                        background: 'var(--linen-50)',
                        border: '1px solid var(--linen-300)',
                      }}
                    >
                      <div className="flex items-center gap-2">
                        <span
                          className="shrink-0 w-6 h-6 rounded-full flex items-center justify-center"
                          style={{
                            background: 'var(--mon-100)',
                            color: 'var(--mon-800)',
                            fontFamily: 'var(--font-mono)',
                            fontSize: '11px',
                            fontWeight: 600,
                          }}
                        >
                          {index + 1}
                        </span>
                        <input
                          value={item.serviceName}
                          onChange={(e) => setItems(prev => prev.map((row, i) => i === index ? { ...row, serviceName: e.target.value } : row))}
                          placeholder="Service name"
                          className="flex-1 rounded-md px-2 py-1 text-[12.5px]"
                          style={{
                            background: 'white',
                            border: '1px solid var(--linen-300)',
                            color: 'var(--ink-900)',
                            letterSpacing: '-0.005em',
                          }}
                          onFocus={focusRing}
                          onBlur={blurRing}
                        />
                        {items.length > 1 && (
                          <button
                            type="button"
                            onClick={() => setItems(prev => prev.filter((_, i) => i !== index))}
                            className="w-6 h-6 rounded-full flex items-center justify-center transition-colors duration-decisive shrink-0"
                            style={{ color: 'var(--ink-400)' }}
                            onMouseEnter={(e) => {
                              e.currentTarget.style.background = 'var(--kumkum-50)'
                              e.currentTarget.style.color = 'var(--kumkum-600)'
                            }}
                            onMouseLeave={(e) => {
                              e.currentTarget.style.background = 'transparent'
                              e.currentTarget.style.color = 'var(--ink-400)'
                            }}
                          >
                            <Trash2 size={11} />
                          </button>
                        )}
                      </div>
                      <div className="grid grid-cols-[1fr_80px] gap-2">
                        <input
                          value={item.serviceCode}
                          onChange={(e) => setItems(prev => prev.map((row, i) => i === index ? { ...row, serviceCode: e.target.value } : row))}
                          placeholder="Service code"
                          className="rounded-md px-2 py-1 text-[11.5px]"
                          style={{
                            background: 'white',
                            border: '1px solid var(--linen-300)',
                            color: 'var(--ink-700)',
                            fontFamily: 'var(--font-mono)',
                            letterSpacing: '0.02em',
                          }}
                          onFocus={focusRing}
                          onBlur={blurRing}
                        />
                        <input
                          type="number"
                          min={1}
                          value={item.sessionsIncluded}
                          onChange={(e) => setItems(prev => prev.map((row, i) => i === index ? { ...row, sessionsIncluded: Number(e.target.value) || 1 } : row))}
                          placeholder="Sessions"
                          className="rounded-md px-2 py-1 text-[11.5px] text-center"
                          style={{
                            background: 'white',
                            border: '1px solid var(--linen-300)',
                            color: 'var(--ink-700)',
                            fontFamily: 'var(--font-mono)',
                            letterSpacing: '0.02em',
                          }}
                          onFocus={focusRing}
                          onBlur={blurRing}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <button
                onClick={submitPackage}
                disabled={createPackage.isPending}
                className="w-full inline-flex items-center justify-center gap-2 rounded-full px-4 py-2.5 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50"
                style={{
                  background: 'var(--mon-800)',
                  color: 'var(--linen-50)',
                  boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
                  letterSpacing: '-0.005em',
                }}
              >
                {createPackage.isPending ? (
                  <><Loader2 size={13} className="animate-spin" /> Saving…</>
                ) : (
                  <><Package2 size={13} /> Save package master</>
                )}
              </button>
            </div>
          </section>

          {/* ── Right column ──────────────────────────────────────────────── */}
          <div className="space-y-5 min-w-0">
            {/* Catalogue */}
            <section
              className="rounded-2xl overflow-hidden"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
                boxShadow: 'var(--shadow-sm)',
              }}
            >
              <div
                className="px-5 py-3.5 flex items-center justify-between gap-3 flex-wrap"
                style={{ borderBottom: '1px solid var(--linen-200)' }}
              >
                <h2
                  style={{
                    fontFamily: 'var(--font-display)',
                    fontSize: '17px',
                    fontWeight: 400,
                    color: 'var(--ink-900)',
                    letterSpacing: '-0.015em',
                  }}
                >
                  Package catalogue
                </h2>
                <div className="min-w-[180px]">
                  <SelectInput
                    value={categoryFilter}
                    onChange={(v) => setCategoryFilter(v as PackageCategory | '')}
                    options={[
                      { value: '', label: 'All categories' },
                      ...CATEGORIES.map(c => ({ value: c, label: c })),
                    ]}
                  />
                </div>
              </div>

              <div className="p-5">
                {packages.length === 0 ? (
                  <p
                    className="text-center py-10"
                    style={{ fontSize: '12.5px', color: 'var(--ink-400)', fontStyle: 'italic' }}
                  >
                    No packages created yet. Build one on the left.
                  </p>
                ) : (
                  <div className="grid gap-3 md:grid-cols-2">
                    {packages.map(pkg => {
                      const selected = selectedPackage?.packageId === pkg.packageId
                      const ct = categoryTint(pkg.category)
                      return (
                        <button
                          key={pkg.packageId}
                          onClick={() => setSelectedPackageId(pkg.packageId)}
                          className="rounded-xl p-4 text-left transition-all duration-considered ease-considered"
                          style={{
                            background: selected ? 'var(--mon-50)' : 'white',
                            border: `1px solid ${selected ? 'var(--mon-400)' : 'var(--linen-300)'}`,
                            boxShadow: selected
                              ? '0 0 0 3px rgba(46,79,61,0.12), var(--shadow-sm)'
                              : 'var(--shadow-xs)',
                          }}
                        >
                          <div className="flex items-start justify-between gap-3 mb-3">
                            <div className="min-w-0">
                              <p
                                className="truncate"
                                style={{
                                  fontFamily: 'var(--font-display)',
                                  fontSize: '15px',
                                  fontWeight: 400,
                                  color: 'var(--ink-900)',
                                  letterSpacing: '-0.01em',
                                }}
                              >
                                {pkg.name}
                              </p>
                              <div className="mt-1 flex items-center gap-2 flex-wrap">
                                <span
                                  className="inline-flex items-center px-1.5 py-0.5 rounded-full"
                                  style={{
                                    background: ct.bg,
                                    color: ct.text,
                                    fontSize: '9.5px',
                                    fontWeight: 600,
                                    letterSpacing: '0.1em',
                                    textTransform: 'uppercase',
                                  }}
                                >
                                  {pkg.category}
                                </span>
                                <span
                                  className="flex items-center gap-0.5"
                                  style={{
                                    fontSize: '10.5px',
                                    color: 'var(--ink-500)',
                                  }}
                                >
                                  <Calendar size={10} />
                                  {pkg.validityDays}d
                                </span>
                              </div>
                            </div>
                            <span
                              className="inline-flex items-center justify-center rounded-full shrink-0 px-2 py-0.5"
                              style={{
                                background: 'var(--linen-100)',
                                color: 'var(--ink-700)',
                                fontSize: '10.5px',
                                fontWeight: 500,
                                letterSpacing: '-0.005em',
                              }}
                            >
                              {pkg.totalSessions} sessions
                            </span>
                          </div>
                          <div className="flex items-end justify-between">
                            <div
                              className="flex items-baseline gap-1"
                              style={{
                                fontFamily: 'var(--font-display)',
                                fontSize: '20px',
                                fontWeight: 400,
                                color: 'var(--ink-900)',
                                letterSpacing: '-0.02em',
                              }}
                            >
                              <IndianRupee size={14} style={{ color: 'var(--mon-700)' }} />
                              {pkg.price.toLocaleString('en-IN')}
                            </div>
                            <span
                              className="flex items-center gap-0.5"
                              style={{
                                fontSize: '10.5px',
                                color: 'var(--ink-400)',
                              }}
                            >
                              <Layers3 size={10} />
                              {pkg.items.length} items
                            </span>
                          </div>
                        </button>
                      )
                    })}
                  </div>
                )}
              </div>
            </section>

            {/* Selected package preview */}
            {selectedPackage && (
              <section
                className="rounded-2xl overflow-hidden"
                style={{
                  background: 'white',
                  border: '1px solid var(--linen-300)',
                  boxShadow: 'var(--shadow-sm)',
                }}
              >
                <div
                  className="px-5 py-4 flex items-start justify-between gap-4 flex-wrap"
                  style={{ borderBottom: '1px solid var(--linen-200)' }}
                >
                  <div className="min-w-0">
                    <h2
                      style={{
                        fontFamily: 'var(--font-display)',
                        fontSize: '20px',
                        fontWeight: 400,
                        color: 'var(--ink-900)',
                        letterSpacing: '-0.015em',
                      }}
                    >
                      {selectedPackage.name}
                    </h2>
                    <p className="mt-0.5" style={{ fontSize: '12px', color: 'var(--ink-500)' }}>
                      Preview · assign to a patient to create an entitlement.
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <div className="relative">
                      <UserIcon
                        size={12}
                        className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                        style={{ color: 'var(--ink-400)' }}
                      />
                      <input
                        value={patientId}
                        onChange={(e) => setPatientId(e.target.value)}
                        placeholder="Patient UUID"
                        className="w-[220px] rounded-full pl-8 pr-3 py-2 text-[11.5px] transition-shadow duration-considered"
                        style={{
                          background: 'white',
                          border: '1px solid var(--linen-300)',
                          color: 'var(--ink-900)',
                          fontFamily: 'var(--font-mono)',
                          letterSpacing: '0.02em',
                        }}
                        onFocus={focusRing}
                        onBlur={blurRing}
                      />
                    </div>
                    <button
                      onClick={purchaseSelectedPackage}
                      disabled={purchasePackage.isPending || !patientId.trim()}
                      className="inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50"
                      style={{
                        background: 'var(--mon-800)',
                        color: 'var(--linen-50)',
                        boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
                        letterSpacing: '-0.005em',
                      }}
                    >
                      {purchasePackage.isPending ? (
                        <Loader2 size={12} className="animate-spin" />
                      ) : (
                        <TicketCheck size={12} />
                      )}
                      Purchase
                    </button>
                  </div>
                </div>

                <div className="p-5 space-y-5">
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                    <Stat label="Category" value={selectedPackage.category} />
                    <Stat label="Sessions" value={String(selectedPackage.totalSessions)} mono />
                    <Stat label="Validity" value={`${selectedPackage.validityDays} days`} mono />
                    <Stat label="Price" value={fmtRupees(selectedPackage.price)} mono accent />
                  </div>

                  <div>
                    <SectionLabel>Included services</SectionLabel>
                    <div className="mt-3 space-y-1.5">
                      {selectedPackage.items.map(item => (
                        <div
                          key={item.itemId}
                          className="rounded-lg p-3 flex items-center gap-3"
                          style={{
                            background: 'var(--linen-50)',
                            border: '1px solid var(--linen-300)',
                          }}
                        >
                          <span
                            className="shrink-0 w-7 h-7 rounded-full flex items-center justify-center"
                            style={{
                              background: 'var(--mon-100)',
                              color: 'var(--mon-800)',
                              fontFamily: 'var(--font-mono)',
                              fontSize: '11px',
                              fontWeight: 600,
                            }}
                          >
                            {item.sortOrder}
                          </span>
                          <div className="flex-1 min-w-0">
                            <p
                              className="truncate"
                              style={{
                                fontSize: '13px',
                                fontWeight: 500,
                                color: 'var(--ink-900)',
                                letterSpacing: '-0.005em',
                              }}
                            >
                              {item.serviceName}
                            </p>
                            {item.serviceCode && (
                              <p
                                style={{
                                  fontSize: '10.5px',
                                  color: 'var(--ink-500)',
                                  fontFamily: 'var(--font-mono)',
                                  letterSpacing: '0.02em',
                                }}
                              >
                                {item.serviceCode}
                              </p>
                            )}
                          </div>
                          <span
                            className="shrink-0"
                            style={{
                              fontFamily: 'var(--font-mono)',
                              fontSize: '11.5px',
                              color: 'var(--ink-600)',
                              letterSpacing: '0.02em',
                            }}
                          >
                            × {item.sessionsIncluded}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </section>
            )}

            {/* Patient utilisation */}
            <section
              className="rounded-2xl overflow-hidden"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
                boxShadow: 'var(--shadow-sm)',
              }}
            >
              <div
                className="px-5 py-3.5 flex items-center justify-between gap-3 flex-wrap"
                style={{ borderBottom: '1px solid var(--linen-200)' }}
              >
                <h2
                  style={{
                    fontFamily: 'var(--font-display)',
                    fontSize: '17px',
                    fontWeight: 400,
                    color: 'var(--ink-900)',
                    letterSpacing: '-0.015em',
                  }}
                >
                  Patient utilisation
                </h2>
                <div className="min-w-[180px]">
                  <SelectInput
                    value={statusFilter}
                    onChange={setStatusFilter}
                    options={[
                      { value: '', label: 'All statuses' },
                      { value: 'ACTIVE', label: 'Active' },
                      { value: 'EXPIRED', label: 'Expired' },
                      { value: 'EXHAUSTED', label: 'Exhausted' },
                      { value: 'CANCELLED', label: 'Cancelled' },
                    ]}
                  />
                </div>
              </div>

              <div className="p-5 space-y-3">
                {patientPackages.length === 0 ? (
                  <p
                    className="text-center py-8"
                    style={{ fontSize: '12.5px', color: 'var(--ink-400)', fontStyle: 'italic' }}
                  >
                    No patient package entitlements for the current filters.
                  </p>
                ) : (
                  patientPackages.map((ent: PatientPackage) => (
                    <EntitlementCard
                      key={ent.patientPackageId}
                      ent={ent}
                      onConsume={() =>
                        consumeSession.mutate({
                          patientPackageId: ent.patientPackageId,
                          payload: { serviceName: ent.packageName },
                        })
                      }
                      consuming={consumeSession.isPending}
                    />
                  ))
                )}
              </div>
            </section>
          </div>
        </div>
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Entitlement card
// ═══════════════════════════════════════════════════════════════════════════

function EntitlementCard({
  ent, onConsume, consuming,
}: {
  ent: PatientPackage
  onConsume: () => void
  consuming: boolean
}) {
  const pct = ent.sessionsTotal > 0 ? Math.round((ent.sessionsUsed / ent.sessionsTotal) * 100) : 0
  const clamped = Math.max(0, Math.min(100, pct))
  const tint = statusTint(ent.status)
  const nearDepletion = pct >= 80

  return (
    <div
      className="rounded-xl p-4"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-xs)',
      }}
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-3 mb-3 flex-wrap">
        <div className="min-w-0">
          <p
            className="truncate"
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '15px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.01em',
            }}
          >
            {ent.packageName}
          </p>
          <div
            className="mt-0.5 flex items-center gap-2 flex-wrap"
            style={{ fontSize: '11.5px', color: 'var(--ink-500)' }}
          >
            <span>{ent.patientName}</span>
            <span style={{ color: 'var(--ink-300)' }}>·</span>
            <span className="flex items-center gap-1">
              <Calendar size={10} style={{ color: 'var(--ink-400)' }} />
              <span style={{ fontFamily: 'var(--font-mono)' }}>Expires {ent.expiryDate}</span>
            </span>
          </div>
        </div>
        <span
          className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full shrink-0"
          style={{
            background: tint.bg,
            color: tint.text,
            border: `1px solid ${tint.border}`,
            fontSize: '10px',
            fontWeight: 500,
            letterSpacing: '0.06em',
            textTransform: 'uppercase',
          }}
        >
          <span className="w-1 h-1 rounded-full" style={{ background: tint.dot }} />
          {ent.status.toLowerCase()}
        </span>
      </div>

      {/* Progress bar */}
      <div className="mb-3">
        <div
          className="relative rounded-full overflow-hidden"
          style={{
            height: 8,
            background: 'var(--linen-200)',
          }}
        >
          <div
            className="h-full transition-all duration-considered ease-considered"
            style={{
              width: `${clamped}%`,
              background: nearDepletion
                ? 'linear-gradient(90deg, var(--gold-400), var(--gold-600))'
                : 'linear-gradient(90deg, var(--mon-500), var(--mon-700))',
            }}
          />
        </div>
        <div
          className="mt-1 flex justify-between"
          style={{
            fontSize: '10.5px',
            color: nearDepletion ? 'var(--gold-700)' : 'var(--ink-500)',
            fontFamily: 'var(--font-mono)',
            letterSpacing: '0.02em',
          }}
        >
          <span>{clamped}% consumed</span>
          {nearDepletion && (
            <span style={{ color: 'var(--gold-700)', fontWeight: 600 }}>
              near depletion
            </span>
          )}
        </div>
      </div>

      {/* Session stats */}
      <div className="grid grid-cols-3 gap-2 mb-3">
        <SessionStat label="Used" value={ent.sessionsUsed} />
        <SessionStat label="Remaining" value={ent.sessionsRemaining} tone="mon" />
        <SessionStat label="Total" value={ent.sessionsTotal} />
      </div>

      {/* Action */}
      <div className="flex gap-2 flex-wrap">
        <button
          onClick={onConsume}
          disabled={consuming || ent.status !== 'ACTIVE'}
          className="inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[11.5px] transition-colors duration-considered disabled:opacity-40 disabled:cursor-not-allowed"
          style={{
            background: ent.status === 'ACTIVE' ? 'var(--mon-100)' : 'var(--linen-100)',
            border: `1px solid ${ent.status === 'ACTIVE' ? 'var(--mon-200)' : 'var(--linen-300)'}`,
            color: ent.status === 'ACTIVE' ? 'var(--mon-800)' : 'var(--ink-500)',
            fontWeight: 500,
            letterSpacing: '-0.005em',
          }}
          onMouseEnter={(e) => {
            if (ent.status === 'ACTIVE' && !consuming) {
              e.currentTarget.style.background = 'var(--mon-200)'
            }
          }}
          onMouseLeave={(e) => {
            if (ent.status === 'ACTIVE' && !consuming) {
              e.currentTarget.style.background = 'var(--mon-100)'
            }
          }}
        >
          {consuming ? <Loader2 size={11} className="animate-spin" /> : <CheckCircle2 size={11} />}
          Consume one session
        </button>
      </div>

      {/* Session history */}
      {ent.sessions.length > 0 && (
        <div
          className="mt-3 pt-3 space-y-1"
          style={{ borderTop: '1px solid var(--linen-200)' }}
        >
          <p
            className="mb-1.5"
            style={{
              fontSize: '10px',
              fontWeight: 600,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              color: 'var(--ink-400)',
            }}
          >
            Session history
          </p>
          {ent.sessions.map(session => (
            <div
              key={session.sessionId}
              className="rounded-md px-2.5 py-1.5 flex items-center gap-2"
              style={{
                background: 'var(--linen-50)',
                fontSize: '11.5px',
                color: 'var(--ink-600)',
                letterSpacing: '-0.005em',
              }}
            >
              <span
                className="shrink-0 w-5 h-5 rounded-full flex items-center justify-center"
                style={{
                  background: 'var(--mon-100)',
                  color: 'var(--mon-800)',
                  fontFamily: 'var(--font-mono)',
                  fontSize: '10px',
                  fontWeight: 600,
                }}
              >
                {session.sessionNumber}
              </span>
              <span
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: '10.5px',
                  color: 'var(--ink-500)',
                  letterSpacing: '0.02em',
                }}
              >
                {session.consumedAt}
              </span>
              <span style={{ color: 'var(--ink-300)' }}>·</span>
              <span className="truncate flex-1">
                {session.serviceName || 'Service session'}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function SessionStat({
  label, value, tone,
}: {
  label: string
  value: number
  tone?: 'mon'
}) {
  return (
    <div
      className="rounded-lg px-3 py-2"
      style={{
        background: tone === 'mon' ? 'var(--mon-50)' : 'var(--linen-50)',
        border: `1px solid ${tone === 'mon' ? 'var(--mon-200)' : 'var(--linen-300)'}`,
      }}
    >
      <p
        style={{
          fontSize: '9.5px',
          fontWeight: 600,
          letterSpacing: '0.12em',
          textTransform: 'uppercase',
          color: tone === 'mon' ? 'var(--mon-700)' : 'var(--ink-400)',
        }}
      >
        {label}
      </p>
      <p
        className="mt-0.5"
        style={{
          fontFamily: 'var(--font-mono)',
          fontSize: '14px',
          fontWeight: 600,
          color: tone === 'mon' ? 'var(--mon-800)' : 'var(--ink-900)',
          letterSpacing: '0.02em',
        }}
      >
        {value}
      </p>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Stat (for selected package)
// ═══════════════════════════════════════════════════════════════════════════

function Stat({
  label, value, mono, accent,
}: {
  label: string
  value: string
  mono?: boolean
  accent?: boolean
}) {
  return (
    <div
      className="rounded-lg px-3 py-2.5"
      style={{
        background: 'var(--linen-50)',
        border: '1px solid var(--linen-300)',
      }}
    >
      <p
        style={{
          fontSize: '9.5px',
          fontWeight: 600,
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
          color: 'var(--ink-400)',
        }}
      >
        {label}
      </p>
      <p
        className="mt-1"
        style={{
          fontFamily: mono ? 'var(--font-mono)' : 'var(--font-sans)',
          fontSize: '14px',
          fontWeight: 500,
          color: accent ? 'var(--mon-800)' : 'var(--ink-900)',
          letterSpacing: mono ? '0.02em' : '-0.005em',
        }}
      >
        {value}
      </p>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Primitives
// ═══════════════════════════════════════════════════════════════════════════

function FieldLabel({
  children, required,
}: {
  children: React.ReactNode
  required?: boolean
}) {
  return (
    <label
      className="block mb-1.5"
      style={{
        fontSize: '10.5px',
        fontWeight: 600,
        letterSpacing: '0.12em',
        color: 'var(--ink-500)',
        textTransform: 'uppercase',
      }}
    >
      {children}
      {required && <span className="ml-1" style={{ color: 'var(--kumkum-600)' }}>*</span>}
    </label>
  )
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <p
      style={{
        fontSize: '10.5px',
        fontWeight: 600,
        letterSpacing: '0.14em',
        color: 'var(--ink-500)',
        textTransform: 'uppercase',
      }}
    >
      {children}
    </p>
  )
}

function TextInput({
  value, onChange, placeholder, type = 'text', mono, prefix,
}: {
  value: string
  onChange: (v: string) => void
  placeholder?: string
  type?: string
  mono?: boolean
  prefix?: string
}) {
  return (
    <div className="relative">
      {prefix && (
        <span
          className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
          style={{ fontSize: '12px', color: 'var(--ink-400)' }}
        >
          {prefix}
        </span>
      )}
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        type={type}
        className="w-full rounded-lg px-3 py-2 text-[13px] transition-shadow duration-considered"
        style={{
          background: 'white',
          border: '1px solid var(--linen-300)',
          color: 'var(--ink-900)',
          letterSpacing: mono ? '0.02em' : '-0.005em',
          fontFamily: mono ? 'var(--font-mono)' : 'var(--font-sans)',
          paddingLeft: prefix ? 24 : undefined,
        }}
        onFocus={focusRing}
        onBlur={blurRing}
      />
    </div>
  )
}

function SelectInput({
  value, onChange, options,
}: {
  value: string
  onChange: (v: string) => void
  options: { value: string; label: string }[]
}) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="w-full rounded-lg px-3 py-2 text-[13px] cursor-pointer transition-shadow duration-considered"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        color: 'var(--ink-900)',
        letterSpacing: '-0.005em',
      }}
      onFocus={focusRing}
      onBlur={blurRing}
    >
      {options.map(o => (
        <option key={o.value} value={o.value}>{o.label}</option>
      ))}
    </select>
  )
}

function focusRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--mon-500)'
  e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
}

function blurRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--linen-300)'
  e.currentTarget.style.boxShadow = 'none'
}
