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
