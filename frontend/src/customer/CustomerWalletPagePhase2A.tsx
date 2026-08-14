/**
 * CustomerWalletPagePhase2A — P5-07.
 *
 * Customer-facing wallet screen. Three sections:
 *   1. Active membership   (zero or one)
 *   2. Active packages     (cards, sorted by expiry asc)
 *   3. Gift card balances  (compact rows with summed total)
 *
 * Empty states are designed in (Phase 2A discipline) — no blank screens.
 * Loading state is a skeleton, not a centred spinner; loading skeletons
 * give the page its real shape so the eye doesn't reflow on data arrival.
 *
 * Lives at /customer/wallet (registered via ROUTES_PATCH.md). Reachable
 * from:
 *   - The P5-06 upsell email's renew URL (the wallet renders, then
 *     the customer taps a package to start renewal).
 *   - A future Home-screen summary tile (small follow-up patch — not
 *     part of this PR).
 *   - Direct navigation.
 *
 * Route parameter handling
 * ------------------------
 * If the URL includes ``?patient_package_id=...&offer=...`` (the
 * P5-06 deep link), we scroll-into-view that package's card and
 * apply a subtle highlight so the customer's eye lands on it
 * immediately. The offer code is preserved in the URL for the
 * eventual renewal action — pricing-engine integration is a
 * separate ticket (see PR_P5_06.md "Known follow-ups").
 */
import * as React from 'react'
import { useSearchParams } from 'react-router-dom'
import { CreditCard, Gift, Package as PackageIcon, AlertCircle, Wallet } from 'lucide-react'

import { useCustomerWallet } from '@/customer/hooks/useCustomerWallet'
import { Card, EmptyState } from '@/customer/components/ui'
import { PackageCard } from '@/customer/components/wallet/PackageCard'
import { MembershipCard } from '@/customer/components/wallet/MembershipCard'
import { GiftCardItem, formatRupees } from '@/customer/components/wallet/GiftCardItem'
import { S9WalletCard } from '@/customer/components/wallet/S9WalletCard'


export default function CustomerWalletPagePhase2A() {
  const { data, isLoading, isError, refetch } = useCustomerWallet()
  const [searchParams] = useSearchParams()
  const highlightPkgId = searchParams.get('patient_package_id')

  return (
    <div
      style={{
        padding: '24px 16px 32px',
        maxWidth: 720,
        margin:   '0 auto',
      }}
    >
      {/* Hero — Fraunces italic per Phase 2A */}
      <header style={{ marginBottom: 24 }}>
        <h1
          style={{
            fontFamily: 'var(--font-sans)',
                        fontSize:   '32px',
            lineHeight: 1.1,
            margin:     0,
            color:      'var(--ink-900)',
          }}
        >
          Your wallet
        </h1>
        <p
          style={{
            fontSize:  '15px',
            color:     'var(--ink-500)',
            marginTop: '8px',
            marginBottom: 0,
            lineHeight: 1.45,
          }}
        >
          Packages, memberships, and gift cards — all in one place.
        </p>
      </header>

      {isLoading && <WalletSkeleton />}

      {isError && (
        <Card padding="lg" variant="subtle-caution">
          <div style={{ display: 'flex', gap: 12, alignItems: 'flex-start' }}>
            <AlertCircle size={20} aria-hidden="true" />
            <div>
              <div style={{ fontWeight: 600, marginBottom: 4 }}>
                We couldn't load your wallet
              </div>
              <div style={{ fontSize: 14, color: 'var(--ink-700)', marginBottom: 12 }}>
                Please try again. If this keeps happening, contact the clinic.
              </div>
              <button
                onClick={() => refetch()}
                style={{
                  padding: '6px 14px',
                  fontSize: 13,
                  border: '0.5px solid var(--ink-300)',
                  borderRadius: 8,
                  background: '#fff',
                  cursor: 'pointer',
                }}
              >
                Try again
              </button>
            </div>
          </div>
        </Card>
      )}

      {/* S10-07 — S9 wallet (cash credit + referral code) renders independently
          of the legacy wallet fetch. The S9WalletCard self-hides when empty
          and uses its own query, so it's resilient to legacy wallet failures. */}
      {!isLoading && (
        <div style={{ marginBottom: 24 }}>
          <SectionHeader
            icon={<Wallet size={16} />}
            title="Your credit"
          />
          <S9WalletCard />
        </div>
      )}

      {data && (
        <WalletContent data={data} highlightPkgId={highlightPkgId} />
      )}
    </div>
  )
}


/**
 * Lightweight section header for the new S9 section. Matches the
 * visual rhythm of the legacy Section() further down without
 * recapitulating its full structure.
 */
function SectionHeader({
  icon, title,
}: {
  icon: React.ReactNode
  title: string
}) {
  return (
    <div
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 8,
        marginBottom: 12,
        color: 'var(--ink-700)',
      }}
    >
      {icon}
      <h2
        style={{
          margin: 0,
          fontFamily: 'var(--font-display)',
          fontSize: 20,
          fontWeight: 400,
          color: 'var(--ink-900)',
          letterSpacing: '-0.01em',
        }}
      >
        {title}
      </h2>
    </div>
  )
}


// ── Content — separated for testability ────────────────────────────────────

type ContentProps = {
  data: NonNullable<ReturnType<typeof useCustomerWallet>['data']>
  highlightPkgId: string | null
}

function WalletContent({ data, highlightPkgId }: ContentProps) {
  const hasMembership = data.active_membership !== null
  const hasPackages   = data.packages.length > 0
  const hasGiftCards  = data.gift_cards.length > 0
  const hasAnything   = hasMembership || hasPackages || hasGiftCards

  // Brand-new customer with no transactions yet.
  if (!hasAnything) {
    return (
      <EmptyState
        icon={<CreditCard size={28} aria-hidden="true" />}
        title="Your wallet is empty"
        body="Once you book a package, enroll in a membership, or receive a gift card, you'll find it here."
        cta={{
          label: 'Browse services',
          onClick: () => { window.location.href = '/customer/services' },
        }}
      />
    )
  }

  return (
    <>
      {/* ── Membership ─────────────────────────────────────────────────── */}
      {hasMembership && data.active_membership && (
        <Section icon={<CreditCard size={16} />} title="Membership">
          <MembershipCard membership={data.active_membership} />
        </Section>
      )}

      {/* ── Packages ───────────────────────────────────────────────────── */}
      <Section
        icon={<PackageIcon size={16} />}
        title="Packages"
        subtitle={
          hasPackages
            ? `${data.packages.length} active`
            : undefined
        }
      >
        {hasPackages ? (
          <div style={{ display: 'grid', gap: 12 }}>
            {data.packages.map((pkg) => (
              <div
                key={pkg.patient_package_id}
                id={`package-${pkg.patient_package_id}`}
                style={{
                  scrollMarginTop: 80,
                  outline: pkg.patient_package_id === highlightPkgId
                    ? '2px solid var(--mon-700)'
                    : 'none',
                  outlineOffset: 4,
                  borderRadius: 12,
                  transition: 'outline 200ms ease',
                }}
              >
                <PackageCard pkg={pkg} />
              </div>
            ))}
          </div>
        ) : (
          <EmptyState
            tone="neutral"
            icon={<PackageIcon size={24} />}
            title="No active packages"
            body="Service packages give you the same treatment over multiple visits at a better price."
            cta={{
              label: 'See available packages',
              onClick: () => { window.location.href = '/customer/services' },
            }}
          />
        )}
      </Section>

      {/* ── Gift cards ─────────────────────────────────────────────────── */}
      {hasGiftCards && (
        <Section
          icon={<Gift size={16} />}
          title="Gift cards"
          subtitle={`Total balance: ${formatRupees(data.total_gift_balance)}`}
        >
          <div role="list" style={{ display: 'grid', gap: 10 }}>
            {data.gift_cards.map((gc) => (
              <GiftCardItem key={gc.gift_card_id} giftCard={gc} />
            ))}
          </div>
        </Section>
      )}

      {data.branches_searched > 1 && (
        <p
          style={{
            fontSize:  12,
            color:     'var(--ink-500)',
            textAlign: 'center',
            marginTop: 24,
          }}
        >
          Aggregated across {data.branches_searched} locations.
        </p>
      )}
    </>
  )
}


// ── Section wrapper ────────────────────────────────────────────────────────

type SectionProps = {
  icon:     React.ReactNode
  title:    string
  subtitle?: string
  children: React.ReactNode
}

function Section({ icon, title, subtitle, children }: SectionProps) {
  return (
    <section style={{ marginBottom: 28 }}>
      <header
        style={{
          display: 'flex', justifyContent: 'space-between',
          alignItems: 'baseline', marginBottom: 12,
        }}
      >
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <span style={{ color: 'var(--ink-500)' }}>{icon}</span>
          <h2
            style={{
              fontSize:   '11px',
              textTransform: 'uppercase',
              letterSpacing: '0.08em',
              color:      'var(--ink-500)',
              margin:     0,
              fontWeight: 600,
            }}
          >
            {title}
          </h2>
        </div>
        {subtitle && (
          <span style={{ fontSize: 13, color: 'var(--ink-500)' }}>
            {subtitle}
          </span>
        )}
      </header>
      {children}
    </section>
  )
}


// ── Loading skeleton ────────────────────────────────────────────────────────

function WalletSkeleton() {
  return (
    <div aria-hidden="true">
      {/* Membership-like card */}
      <div
        style={{
          height: 110,
          borderRadius: 12,
          background: 'var(--linen-100)',
          marginBottom: 24,
        }}
      />
      {/* Two package-like cards */}
      <div style={{ display: 'grid', gap: 12, marginBottom: 24 }}>
        <div style={{ height: 96, borderRadius: 12, background: 'var(--linen-100)' }} />
        <div style={{ height: 96, borderRadius: 12, background: 'var(--linen-100)' }} />
      </div>
    </div>
  )
}
