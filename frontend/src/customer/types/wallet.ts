/**
 * Customer wallet types (P5-07).
 *
 * Mirrors the backend ``CustomerWalletResponse`` shape. The hook in
 * ``useCustomerWallet`` parses the server JSON into these.
 *
 * Decimal handling note
 * ---------------------
 * The backend returns ``total_gift_balance`` and ``gift_card.balance``
 * as JSON strings (Pydantic Decimal serialization). We keep them as
 * strings here and only convert to numbers at the rendering boundary
 * — protects against precision loss when a customer has, say,
 * ₹12,345.67 in store credit. ``parseFloat`` is fine for display,
 * never for arithmetic.
 */

export type WalletPackage = {
  patient_package_id: string
  package_name:       string
  category:           string
  sessions_remaining: number
  sessions_total:     number
  expiry_date:        string         // YYYY-MM-DD
  status:             string
}

export type WalletMembership = {
  patient_membership_id: string
  tier_name:             string
  billing_cycle:         string
  discount_pct:          string      // Decimal string
  free_consultations:    number
  consultations_used:    number
  end_date:              string      // YYYY-MM-DD
  status:                string
}

export type WalletGiftCard = {
  gift_card_id: string
  code:         string
  balance:      string                // Decimal string
  expiry_date:  string | null         // YYYY-MM-DD or null
}

export type CustomerWallet = {
  customer_id:        string
  branches_searched:  number
  packages:           WalletPackage[]
  active_membership:  WalletMembership | null
  gift_cards:         WalletGiftCard[]
  total_gift_balance: string          // Decimal string
}
