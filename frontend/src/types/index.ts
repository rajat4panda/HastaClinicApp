// ─────────────────────────────────────────────────────────────────────────────
//  HASTA — Shared TypeScript interfaces
//  Mirrors Pydantic schema shapes from the FastAPI backend.
// ─────────────────────────────────────────────────────────────────────────────

// ── Auth ─────────────────────────────────────────────────────────────────────
// IMPORTANT: Must match backend UserRole enum values exactly (UPPERCASE)
export type UserRole =
  | 'FRONT_DESK'
  | 'DOCTOR'
  | 'CASHIER'
  | 'INVENTORY_MGR'
  | 'BRANCH_MGR'
  | 'SUPER_ADMIN'

export interface UserProfile {
  id:        string
  email:     string
  full_name: string
  role:      UserRole
  branch_id: string | null
  is_active: boolean
  must_change_password?: boolean   // S23
}

export interface TokenResponse {
  access_token:  string
  refresh_token: string
  token_type:    string
  expires_in:    number
}

export interface LoginRequest {
  email:    string
  password: string
}

// ── Pagination ────────────────────────────────────────────────────────────────
export interface PagedResponse<T> {
  items: T[]
  total: number
  page:  number
  size:  number
  pages: number
}

// ── Common ────────────────────────────────────────────────────────────────────
export interface MessageResponse { message: string }
export interface ApiError { detail: string; code?: string }

// ── Branch ────────────────────────────────────────────────────────────────────
export interface Branch {
  id:        string
  name:      string
  code:      string
  address?:  string
  phone?:    string
  is_active: boolean
  created_at: string
}

// ── Patient ───────────────────────────────────────────────────────────────────
export interface Patient {
  id:                    string
  branch_id:             string
  hac_code:              string
  first_name:            string
  last_name:             string
  full_name:             string
  phone:                 string
  alt_phone:             string | null
  email:                 string | null
  date_of_birth:         string | null
  gender:                string | null
  address:               string | null
  city:                  string | null
  pincode:               string | null
  blood_group:           string | null
  allergies:             string[]
  medical_history:       Record<string, unknown>
  known_conditions:      string | null
  referral_source:       string | null
  consent_signed:        boolean
  consent_signed_at:     string | null
  consent_signature_url: string | null
  created_at:            string
  updated_at:            string
}

export interface PatientListResponse {
  items: Patient[]
  total: number
  page:  number
  size:  number
  pages: number
}

export interface PatientCreate {
  first_name:        string
  last_name:         string
  phone:             string
  alt_phone?:        string
  email?:            string
  date_of_birth?:    string
  gender?:           string
  address?:          string
  city?:             string
  pincode?:          string
  blood_group?:      string
  allergies?:        string[]
  known_conditions?: string
  referral_source?:  string
}

export interface PatientUpdate extends Partial<PatientCreate> {}

// ── Appointment placeholder (Step 5) ──────────────────────────────────────────
export type AppointmentStatus =
  | 'BOOKED' | 'CONFIRMED' | 'CHECKED_IN'
  | 'IN_PROGRESS' | 'COMPLETED' | 'CANCELLED' | 'NO_SHOW'

export type BookingChannel = 'WALK_IN' | 'WHATSAPP' | 'WEB' | 'PHONE'
