"""Unit tests for comms/templates.py — P2-15.

All template functions are pure (no I/O, no DB, no Redis).  One call per
test keeps failures surgical and output readable.
"""
from __future__ import annotations

import pytest

from app.comms.templates import (
    appointment_cancelled,
    appointment_confirmed,
    appointment_reminder,
    follow_up_reminder,
    low_stock_alert,
    package_80pct_used,
    package_expiry_warning,
    payment_receipt,
)


# ── appointment_reminder ──────────────────────────────────────────────────────

class TestAppointmentReminder:
    def test_24h_reminder_says_tomorrow(self):
        msg = appointment_reminder(
            patient_name="Priya",
            clinic_name="HASTA Clinic",
            date_str="Monday, 20 May 2026",
            time_str="10:00 AM",
            doctor_name=None,
            hours_ahead=24,
        )
        assert "tomorrow" in msg.whatsapp_text
        assert "tomorrow" in msg.sms_text
        assert msg.waba_template_name == "appointment_reminder"

    def test_2h_reminder_says_in_2_hours(self):
        msg = appointment_reminder(
            patient_name="Priya",
            clinic_name="HASTA Clinic",
            date_str="Monday, 20 May 2026",
            time_str="10:00 AM",
            doctor_name=None,
            hours_ahead=2,
        )
        assert "in 2 hours" in msg.whatsapp_text
        assert msg.waba_template_name == "appointment_reminder_2h"

    def test_boundary_hours_ahead_20_is_tomorrow(self):
        msg = appointment_reminder(
            "Arun", "Clinic", "date", "time",
            doctor_name=None, hours_ahead=20,
        )
        assert "tomorrow" in msg.whatsapp_text
        assert msg.waba_template_name == "appointment_reminder"

    def test_doctor_name_included_in_whatsapp(self):
        msg = appointment_reminder(
            "Priya", "HASTA", "date", "time",
            doctor_name="Aisha Sharma", hours_ahead=24,
        )
        assert "Dr. Aisha Sharma" in msg.whatsapp_text
        assert "Dr. Aisha Sharma" in msg.sms_text

    def test_no_doctor_omits_doctor_line(self):
        msg = appointment_reminder(
            "Priya", "HASTA", "date", "time",
            doctor_name=None, hours_ahead=24,
        )
        assert "Dr." not in msg.whatsapp_text

    def test_event_name_is_appointment_reminder(self):
        msg = appointment_reminder(
            "X", "Y", "d", "t", doctor_name=None, hours_ahead=24,
        )
        assert msg.event == "appointment_reminder"

    def test_waba_components_contain_patient_name(self):
        msg = appointment_reminder(
            "Priya", "HASTA", "Mon 20 May", "10:00 AM",
            doctor_name=None, hours_ahead=24,
        )
        params = msg.waba_components[0]["parameters"]
        texts  = [p["text"] for p in params]
        assert "Priya" in texts
        assert "Mon 20 May" in texts


# ── appointment_confirmed ─────────────────────────────────────────────────────

class TestAppointmentConfirmed:
    def _basic(self, **kw):
        defaults = dict(
            patient_name="Priya",
            clinic_name="HASTA Clinic",
            date_str="20 May 2026",
            time_str="10:00 AM",
            doctor_name=None,
            queue_token=None,
        )
        defaults.update(kw)
        return appointment_confirmed(**defaults)

    def test_contains_patient_name(self):
        msg = self._basic()
        assert "Priya" in msg.whatsapp_text

    def test_with_doctor_includes_name(self):
        msg = self._basic(doctor_name="Aisha Sharma")
        assert "Dr. Aisha Sharma" in msg.whatsapp_text
        assert "Dr. Aisha Sharma" in msg.email_html

    def test_without_doctor_no_dr_prefix(self):
        msg = self._basic(doctor_name=None)
        assert "Dr." not in msg.whatsapp_text

    def test_queue_token_included_when_present(self):
        msg = self._basic(queue_token=42)
        assert "42" in msg.whatsapp_text

    def test_queue_token_absent_when_none(self):
        msg = self._basic(queue_token=None)
        assert "Queue token" not in msg.whatsapp_text.lower()

    def test_prep_instructions_appended(self):
        msg = self._basic(prep_instructions="Avoid sunscreen.")
        assert "Avoid sunscreen." in msg.whatsapp_text
        assert "Avoid sunscreen." in msg.email_html

    def test_no_prep_omits_block(self):
        msg = self._basic(prep_instructions=None)
        assert "Prep instructions" not in msg.whatsapp_text

    def test_event_name(self):
        assert self._basic().event == "appointment_confirmed"

    def test_email_subject_contains_date(self):
        msg = self._basic()
        assert "20 May 2026" in msg.email_subject


# ── appointment_cancelled ─────────────────────────────────────────────────────

class TestAppointmentCancelled:
    def test_with_reason_included(self):
        msg = appointment_cancelled(
            patient_name="Priya",
            clinic_name="HASTA",
            date_str="20 May 2026",
            time_str="10:00 AM",
            reason="Patient request",
        )
        assert "Patient request" in msg.whatsapp_text
        assert "Patient request" in msg.sms_text

    def test_without_reason_no_artefact(self):
        msg = appointment_cancelled(
            patient_name="Priya", clinic_name="HASTA",
            date_str="d", time_str="t", reason=None,
        )
        assert "Reason:" not in msg.whatsapp_text

    def test_event_name(self):
        msg = appointment_cancelled("P", "C", "d", "t", reason=None)
        assert msg.event == "appointment_cancelled"


# ── follow_up_reminder ────────────────────────────────────────────────────────

class TestFollowUpReminder:
    def test_days_since_in_message(self):
        msg = follow_up_reminder(
            patient_name="Priya", clinic_name="HASTA",
            doctor_name="Aisha Sharma", days_since=30,
        )
        assert "30 days" in msg.whatsapp_text

    def test_with_doctor_name(self):
        msg = follow_up_reminder(
            patient_name="Priya", clinic_name="HASTA",
            doctor_name="Aisha Sharma", days_since=7,
        )
        assert "Dr. Aisha Sharma" in msg.whatsapp_text

    def test_without_doctor_falls_back_to_our_team(self):
        msg = follow_up_reminder(
            patient_name="Priya", clinic_name="HASTA",
            doctor_name=None, days_since=7,
        )
        assert "our team" in msg.whatsapp_text


# ── package_expiry_warning ────────────────────────────────────────────────────

class TestPackageExpiryWarning:
    def test_singular_session(self):
        msg = package_expiry_warning(
            patient_name="Priya", clinic_name="HASTA",
            package_name="Laser 6 Pack", sessions_left=1,
            days_to_expiry=14,
        )
        # singular: no trailing 's'
        assert "1 session" in msg.whatsapp_text
        assert "sessions" not in msg.whatsapp_text

    def test_plural_sessions(self):
        msg = package_expiry_warning(
            patient_name="Priya", clinic_name="HASTA",
            package_name="Laser 6 Pack", sessions_left=3,
            days_to_expiry=14,
        )
        assert "3 sessions" in msg.whatsapp_text

    def test_days_to_expiry_in_message(self):
        msg = package_expiry_warning(
            patient_name="Priya", clinic_name="HASTA",
            package_name="Laser Pack", sessions_left=2,
            days_to_expiry=7,
        )
        assert "7 days" in msg.whatsapp_text


# ── package_80pct_used ────────────────────────────────────────────────────────

class TestPackage80PctUsed:
    def test_plural_sessions(self):
        msg = package_80pct_used(
            patient_name="Priya", clinic_name="HASTA",
            package_name="Laser Pack", sessions_left=2,
        )
        assert "2 sessions" in msg.whatsapp_text

    def test_singular_session(self):
        msg = package_80pct_used(
            patient_name="Priya", clinic_name="HASTA",
            package_name="Laser Pack", sessions_left=1,
        )
        assert "1 session" in msg.whatsapp_text
        assert "sessions" not in msg.whatsapp_text

    def test_event_name(self):
        msg = package_80pct_used("P", "C", "Pack", sessions_left=1)
        assert msg.event == "package_80pct_used"


# ── payment_receipt ───────────────────────────────────────────────────────────

class TestPaymentReceipt:
    def test_with_receipt_number(self):
        msg = payment_receipt(
            patient_name="Priya", clinic_name="HASTA",
            invoice_number="INV-001", amount="₹2,500.00",
            receipt_number="RCP-001", date_str="20 May 2026",
        )
        assert "RCP-001" in msg.whatsapp_text
        assert "RCP-001" in msg.email_html

    def test_without_receipt_number(self):
        msg = payment_receipt(
            patient_name="Priya", clinic_name="HASTA",
            invoice_number="INV-001", amount="₹2,500.00",
            receipt_number=None, date_str="20 May 2026",
        )
        assert "Receipt" not in msg.whatsapp_text

    def test_amount_in_message(self):
        msg = payment_receipt(
            patient_name="Priya", clinic_name="HASTA",
            invoice_number="INV-001", amount="₹4,500.00",
            receipt_number=None, date_str="20 May 2026",
        )
        assert "₹4,500.00" in msg.whatsapp_text
        assert "₹4,500.00" in msg.sms_text

    def test_event_name(self):
        msg = payment_receipt("P", "C", "INV", "₹100", None, "d")
        assert msg.event == "payment_receipt"


# ── low_stock_alert ───────────────────────────────────────────────────────────

class TestLowStockAlert:
    def _items(self, n=2):
        return [{"name": f"Item {i}", "current": 3, "reorder": 10} for i in range(n)]

    def test_item_names_in_whatsapp(self):
        items = [{"name": "Botox 50U", "current": 2, "reorder": 10}]
        msg = low_stock_alert("Manager", "HASTA Main", items)
        assert "Botox 50U" in msg.whatsapp_text

    def test_item_count_in_sms(self):
        msg = low_stock_alert("Manager", "HASTA Main", self._items(3))
        assert "3" in msg.sms_text

    def test_truncates_at_10_items_in_whatsapp(self):
        """Only first 10 items should appear in the WhatsApp message body."""
        items = [{"name": f"Item {i}", "current": 1, "reorder": 5} for i in range(15)]
        msg = low_stock_alert("Manager", "HASTA", items)
        # Item 10 through 14 should not appear (zero-indexed: item 10 is "Item 10")
        assert "Item 14" not in msg.whatsapp_text

    def test_event_name(self):
        msg = low_stock_alert("M", "B", self._items())
        assert msg.event == "low_stock_alert"
