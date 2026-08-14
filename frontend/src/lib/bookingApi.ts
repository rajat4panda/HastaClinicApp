/**
 * HASTA Customer Booking API — Step C4 + P2-05 + P2-06.
 * Uses the same customerApi axios instance (auto-attaches customer JWT).
 * Base: /api/v1/customer/booking/
 *
 * P2-06 additions:
 *   - BookingDoctor: bio, years_experience, photo_url, languages fields
 *     (all optional — backend returns them when set, omits them when null)
 */
import customerApi from '@/customer/lib/customerApi'

export interface BookingDoctor {
  id:               string
  full_name:        string
  specialization?:  string
  // P2-06 — therapist profile fields (optional, only set when configured)
  bio?:             string
  years_experience?: number
  photo_url?:       string
  languages?:       string  // comma-separated, e.g. "en,ml,hi"
}

export interface SlotOut {
  slot_time:        string
  slot_datetime:    string
  available:        boolean
  deposit_required: boolean
  deposit_amount:   number | null
}

export interface SlotLockOut {
  lock_token:         string
  expires_in_seconds: number
  deposit_required:   boolean
  deposit_amount:     number | null
}

export interface BookingIn {
  service_id:       string
  branch_id:        string
  doctor_id:        string
  slot_datetime:    string
  patient_name:     string
  patient_phone:    string
  patient_email?:   string
  notes?:           string
  idempotency_key?: string
}

export interface BookingOut {
  booking_id:           string
  reference:            string
  service_name:         string
  branch_name:          string
  doctor_name:          string
  appointment_datetime: string
  patient_name:         string
  status:               string
  deposit_required:     false
}

export interface BookingDepositOut {
  booking_id:           string
  reference:            string
  service_name:         string
  branch_name:          string
  doctor_name:          string
  appointment_datetime: string
  patient_name:         string
  status:               string
  deposit_required:     true
  deposit_amount:       number
  razorpay_key_id:      string
  razorpay_order_id:    string
  payment_intent_id:    string
  slot_expires_in:      number
}

export interface DepositStatusOut {
  appointment_id: string
  status:         'BOOKED' | 'CONFIRMED' | 'CANCELLED' | string
  deposit_paid:   boolean
  message:        string
}

export const bookingApi = {
  getDoctors: (branchId: string, serviceId: string) =>
    customerApi
      .get<BookingDoctor[]>('/booking/doctors', { params: { branch_id: branchId, service_id: serviceId } })
      .then(r => r.data),

  getSlots: (doctorId: string, serviceId: string, date: string) =>
    customerApi
      .get<SlotOut[]>('/booking/slots', { params: { doctor_id: doctorId, service_id: serviceId, date } })
      .then(r => r.data),

  lockSlot: (doctorId: string, slotDatetime: string, serviceId?: string) =>
    customerApi
      .post<SlotLockOut>('/booking/slots/lock', {
        doctor_id:     doctorId,
        slot_datetime: slotDatetime,
        ...(serviceId ? { service_id: serviceId } : {}),
      })
      .then(r => r.data),

  createBooking: (payload: BookingIn) =>
    customerApi
      .post<BookingOut | BookingDepositOut>('/booking/', payload)
      .then(r => r.data),

  getDepositStatus: (appointmentId: string) =>
    customerApi
      .get<DepositStatusOut>(`/booking/${appointmentId}/deposit-status`)
      .then(r => r.data),
}
