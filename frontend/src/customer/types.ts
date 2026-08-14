// ─────────────────────────────────────────────────────────────────────────────
//  HASTA — Customer TypeScript interfaces (Step C1)
//  Mirrors customer_auth.py Pydantic schemas exactly.
// ─────────────────────────────────────────────────────────────────────────────

export interface CustomerProfile {
  id:                  string
  phone:               string
  country_code:        string
  full_name:           string | null
  email:               string | null
  dob:                 string | null
  gender:              string | null
  profile_picture_url: string | null
  is_active:           boolean
  is_verified:         boolean
}

export interface CustomerTokenResponse {
  access_token:  string
  refresh_token: string
  token_type:    string
  expires_in:    number
}

export interface CustomerAuthResponse {
  tokens:   CustomerTokenResponse
  customer: CustomerProfile
  is_new:   boolean
}

export interface SendOTPRequest {
  phone:        string
  country_code?: string
}

export interface VerifyOTPRequest {
  phone:       string
  otp:         string
  device_info?: string
}

// ── Services catalog (Step C2) ────────────────────────────────────────────────

export interface ServiceCategory {
  id:          string
  name:        string
  description: string | null
  icon_url:    string | null
  sort_order:  number
  is_active:   boolean
}

export interface Service {
  id:                 string
  branch_id:          string
  category_id:        string | null
  category_name:      string | null
  name:               string
  description:        string | null
  short_description:  string | null
  price:              string        // Decimal comes as string from FastAPI
  duration_minutes:   number
  gst_rate:           string
  eligibility_notes:  string | null
  contraindications:  string | null
  preparation_notes:  string | null
  aftercare_notes:    string | null
  image_url:          string | null
  sort_order:         number
  is_active:          boolean
  is_bookable_online: boolean
}

export interface ServiceListResponse {
  items: Service[]
  total: number
  page:  number
  size:  number
  pages: number
}

// ── Customer profile (Step C3) ────────────────────────────────────────────────

export interface MedicalHistory {
  conditions:       string[]
  medications:      string[]
  surgical_history: string[]
  notes:            string
}

export interface NotificationPreferences {
  sms:      boolean
  email:    boolean
  whatsapp: boolean
  push:     boolean
  language: string
}

export interface CustomerProfileFull {
  id:                      string
  phone:                   string
  country_code:            string
  full_name:               string | null
  email:                   string | null
  dob:                     string | null
  gender:                  string | null
  profile_picture_url:     string | null
  address:                 string | null
  emergency_contact_name:  string | null
  emergency_contact_phone: string | null
  medical_history:         MedicalHistory
  allergies:               string[]
  preferences:             NotificationPreferences
  is_active:               boolean
  is_verified:             boolean
}

export interface CustomerProfileUpdate {
  full_name?:               string
  email?:                   string
  dob?:                     string
  gender?:                  string
  address?:                 string
  emergency_contact_name?:  string
  emergency_contact_phone?: string
}

export interface MedicalHistoryUpdate {
  conditions?:       string[]
  medications?:      string[]
  surgical_history?: string[]
  notes?:            string
}

export interface AllergiesUpdate {
  allergies: string[]
}

export interface PreferencesUpdate {
  sms?:      boolean
  email?:    boolean
  whatsapp?: boolean
  push?:     boolean
  language?: string
}


// ─────────────────────────────────────────────────────────────────────────────
//  S16.5-lite — Marketing preferences (separate from transactional prefs above)
//  Backend: /api/v1/customer/profile/marketing-preferences
// ─────────────────────────────────────────────────────────────────────────────

export interface MarketingChannelSummary {
  channel:            'whatsapp' | 'email' | 'sms'
  opted_out:          boolean
  sends_last_30_days: number
  last_message_at:    string | null
}

export interface MarketingPreferencesResponse {
  customer_id:          string
  linked_patient_count: number
  channels:             MarketingChannelSummary[]
  last_changed_at:      string | null
}

export interface MarketingPreferencesUpdate {
  /** True = opt OUT of marketing WhatsApp messages */
  whatsapp_opted_out?: boolean
  /** True = opt OUT of marketing emails */
  email_opted_out?:    boolean
  /** True = opt OUT of marketing SMS (also gates WABA→SMS fallback) */
  sms_opted_out?:      boolean
}
