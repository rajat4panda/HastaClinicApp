"""
app/comms/templates.py — Step 12

All message templates in one place.  Each function returns a
MessagePayload with separate WhatsApp text, SMS text, email subject,
and email HTML body.  Caller picks the right field based on channel.

Supported events:
  appointment_reminder    — T-24h and T-2h
  appointment_confirmed   — after booking
  appointment_cancelled   — after cancellation
  follow_up_reminder      — clinical follow-up due today
  package_expiry_warning  — package expires in N days
  package_80pct_used      — upsell nudge when 80% sessions used
  payment_receipt         — after invoice is paid
  low_stock_alert         — internal alert to branch manager
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class MessagePayload:
    event:         str
    whatsapp_text: str
    sms_text:      str
    email_subject: str
    email_html:    str
    # WABA approved template name (if clinic has one approved)
    waba_template_name: Optional[str]  = None
    waba_components:    Optional[list] = None


# ── Helper ────────────────────────────────────────────────────────────────────

def _html(title: str, body: str, footer: str = "") -> str:
    return f"""
<!DOCTYPE html><html><body style="font-family:sans-serif;max-width:600px;margin:0 auto;color:#333">
  <div style="background:#2E4057;padding:20px 24px">
    <span style="color:white;font-size:22px;font-weight:700">HASTA</span>
    <span style="color:#9ab8d4;font-size:14px;margin-left:8px">Aesthetic Clinic</span>
  </div>
  <div style="padding:24px">
    <h2 style="margin-top:0;color:#2E4057">{title}</h2>
    {body}
  </div>
  {f'<div style="padding:16px 24px;background:#f5f5f5;font-size:12px;color:#888">{footer}</div>' if footer else ''}
</body></html>"""


# ── Appointment reminder ───────────────────────────────────────────────────────

def appointment_reminder(
    patient_name: str,
    clinic_name:  str,
    date_str:     str,    # e.g. "Monday, 7 April 2026"
    time_str:     str,    # e.g. "10:30 AM"
    doctor_name:  Optional[str],
    hours_ahead:  int,
) -> MessagePayload:
    window = "tomorrow" if hours_ahead >= 20 else "in 2 hours"
    doc    = f" with Dr. {doctor_name}" if doctor_name else ""

    wa = (
        f"Hi {patient_name} 👋\n\n"
        f"Reminder: your appointment{doc} at *{clinic_name}* is {window}.\n\n"
        f"📅 {date_str}\n⏰ {time_str}\n\n"
        f"Please arrive 10 minutes early. Reply CONFIRM to confirm or CANCEL to cancel."
    )
    sms = (
        f"HASTA Reminder: Hi {patient_name}, your appt{doc} is {window} on "
        f"{date_str} at {time_str}. Reply STOP to unsubscribe."
    )
    subject = f"Appointment reminder — {date_str} at {time_str}"
    body_html = (
        f"<p>Hi {patient_name},</p>"
        f"<p>This is a reminder that your appointment{doc} at <strong>{clinic_name}</strong>"
        f" is <strong>{window}</strong>.</p>"
        f"<table style='background:#f9f9f9;padding:16px;border-radius:8px;width:100%'>"
        f"<tr><td style='color:#666'>Date</td><td><strong>{date_str}</strong></td></tr>"
        f"<tr><td style='color:#666'>Time</td><td><strong>{time_str}</strong></td></tr>"
        f"{'<tr><td style=\"color:#666\">Doctor</td><td><strong>Dr. '+doctor_name+'</strong></td></tr>' if doctor_name else ''}"
        f"</table>"
        f"<p>Please arrive 10 minutes early and carry a valid ID.</p>"
    )
    return MessagePayload(
        event="appointment_reminder",
        whatsapp_text=wa,
        sms_text=sms,
        email_subject=subject,
        email_html=_html(f"Appointment {window.title()}", body_html),
        waba_template_name="appointment_reminder" if hours_ahead >= 20 else "appointment_reminder_2h",
        waba_components=[{"type": "body", "parameters": [
            {"type": "text", "text": patient_name},
            {"type": "text", "text": window},
            {"type": "text", "text": date_str},
            {"type": "text", "text": time_str},
        ]}],
    )


# ── Booking confirmed ──────────────────────────────────────────────────────────

def appointment_confirmed(
    patient_name: str,
    clinic_name:  str,
    date_str:     str,
    time_str:     str,
    doctor_name:  Optional[str],
    queue_token:  Optional[int],
    prep_instructions: Optional[str] = None,
) -> MessagePayload:
    doc    = f" with Dr. {doctor_name}" if doctor_name else ""
    token  = f"\n🎫 Queue token: *{queue_token}*" if queue_token else ""
    prep   = (
        f"\n\n📋 *Prep instructions:*\n{prep_instructions}"
        if prep_instructions else ""
    )

    wa = (
        f"Hi {patient_name} ✅\n\n"
        f"Your appointment at *{clinic_name}* is confirmed.\n\n"
        f"📅 {date_str}\n⏰ {time_str}{doc}{token}{prep}\n\n"
        f"See you soon!"
    )
    sms = f"HASTA: Appointment confirmed at {clinic_name} on {date_str} at {time_str}{doc}."
    subject = f"Appointment confirmed — {date_str}"
    prep_html = (
        f"<p><strong>Prep instructions:</strong> {prep_instructions}</p>"
        if prep_instructions else ""
    )
    body_html = (
        f"<p>Hi {patient_name},</p>"
        f"<p>Your appointment at <strong>{clinic_name}</strong> is <span style='color:#0f6e56'>confirmed</span>.</p>"
        f"<table style='background:#f9f9f9;padding:16px;border-radius:8px;width:100%'>"
        f"<tr><td style='color:#666'>Date</td><td><strong>{date_str}</strong></td></tr>"
        f"<tr><td style='color:#666'>Time</td><td><strong>{time_str}</strong></td></tr>"
        f"{'<tr><td style=\"color:#666\">Doctor</td><td><strong>Dr. '+doctor_name+'</strong></td></tr>' if doctor_name else ''}"
        f"{'<tr><td style=\"color:#666\">Queue Token</td><td><strong>#'+str(queue_token)+'</strong></td></tr>' if queue_token else ''}"
        f"</table>"
        f"{prep_html}"
    )
    return MessagePayload(
        event="appointment_confirmed",
        whatsapp_text=wa,
        sms_text=sms,
        email_subject=subject,
        email_html=_html("Appointment Confirmed ✓", body_html),
        waba_template_name="appointment_confirmation",
    )


# ── Appointment cancelled ──────────────────────────────────────────────────────

def appointment_cancelled(
    patient_name: str,
    clinic_name:  str,
    date_str:     str,
    time_str:     str,
    reason:       Optional[str],
) -> MessagePayload:
    note = f"\nReason: {reason}" if reason else ""
    wa = (
        f"Hi {patient_name},\n\n"
        f"Your appointment at *{clinic_name}* on {date_str} at {time_str} "
        f"has been *cancelled*.{note}\n\n"
        f"To rebook, please call us or use our booking link."
    )
    sms = f"HASTA: Your appointment on {date_str} at {time_str} has been cancelled.{note}"
    subject = f"Appointment cancelled — {date_str}"
    body_html = (
        f"<p>Hi {patient_name},</p>"
        f"<p>Your appointment at <strong>{clinic_name}</strong> on <strong>{date_str}</strong> "
        f"at <strong>{time_str}</strong> has been <span style='color:#d00'>cancelled</span>.</p>"
        f"{f'<p style=\"color:#666\">Reason: {reason}</p>' if reason else ''}"
        f"<p>Please contact us to rebook at a convenient time.</p>"
    )
    return MessagePayload(
        event="appointment_cancelled",
        whatsapp_text=wa,
        sms_text=sms,
        email_subject=subject,
        email_html=_html("Appointment Cancelled", body_html),
    )


# ── Clinical follow-up ────────────────────────────────────────────────────────

def follow_up_reminder(
    patient_name: str,
    clinic_name:  str,
    doctor_name:  Optional[str],
    days_since:   int,
) -> MessagePayload:
    doc = f"Dr. {doctor_name}" if doctor_name else "our team"
    wa = (
        f"Hi {patient_name} 👋\n\n"
        f"It's been {days_since} days since your last visit at *{clinic_name}*. "
        f"{doc} recommends a follow-up consultation.\n\n"
        f"Book your appointment today to continue your treatment plan."
    )
    sms = (
        f"HASTA: Hi {patient_name}, {doc} recommends a follow-up visit "
        f"({days_since} days since your last appointment). Please call to book."
    )
    subject = f"Time for your follow-up at {clinic_name}"
    body_html = (
        f"<p>Hi {patient_name},</p>"
        f"<p>It has been <strong>{days_since} days</strong> since your last visit at "
        f"<strong>{clinic_name}</strong>.</p>"
        f"<p>{doc} recommends scheduling a follow-up to monitor your progress "
        f"and continue your treatment plan.</p>"
        f"<p><a href='#' style='background:#0f6e56;color:white;padding:10px 20px;"
        f"border-radius:6px;text-decoration:none'>Book Follow-Up</a></p>"
    )
    return MessagePayload(
        event="follow_up_reminder",
        whatsapp_text=wa,
        sms_text=sms,
        email_subject=subject,
        email_html=_html("Time for Your Follow-Up", body_html),
    )


# ── Package expiry warning ────────────────────────────────────────────────────

def package_expiry_warning(
    patient_name:  str,
    clinic_name:   str,
    package_name:  str,
    sessions_left: int,
    days_to_expiry: int,
) -> MessagePayload:
    wa = (
        f"Hi {patient_name} ⚠️\n\n"
        f"Your *{package_name}* package at *{clinic_name}* expires in "
        f"*{days_to_expiry} days*.\n\n"
        f"You have *{sessions_left} session{'s' if sessions_left != 1 else ''}* remaining. "
        f"Book now to use them before they expire!"
    )
    sms = (
        f"HASTA: Your {package_name} package expires in {days_to_expiry} days "
        f"({sessions_left} sessions left). Book now!"
    )
    subject = f"Package expiring soon — {package_name}"
    body_html = (
        f"<p>Hi {patient_name},</p>"
        f"<p>Your <strong>{package_name}</strong> package at <strong>{clinic_name}</strong> "
        f"is expiring in <strong style='color:#d97706'>{days_to_expiry} days</strong>.</p>"
        f"<p>You still have <strong>{sessions_left} session{'s' if sessions_left != 1 else ''}</strong> remaining. "
        f"Book your appointments now to make full use of your package.</p>"
    )
    return MessagePayload(
        event="package_expiry_warning",
        whatsapp_text=wa,
        sms_text=sms,
        email_subject=subject,
        email_html=_html("Package Expiring Soon ⚠️", body_html),
    )


# ── Package 80% used — upsell ──────────────────────────────────────────────────

def package_80pct_used(
    patient_name: str,
    clinic_name:  str,
    package_name: str,
    sessions_left: int,
) -> MessagePayload:
    wa = (
        f"Hi {patient_name} 🌟\n\n"
        f"You've almost completed your *{package_name}* package at *{clinic_name}* — "
        f"only *{sessions_left} session{'s' if sessions_left != 1 else ''}* remaining!\n\n"
        f"We'd love to help you continue your journey. Ask us about renewing "
        f"your package or upgrading to a membership for ongoing benefits."
    )
    sms = (
        f"HASTA: You have {sessions_left} sessions left in your {package_name} package. "
        f"Ask us about renewal or membership upgrades!"
    )
    subject = f"Almost done — renew your {package_name} package"
    body_html = (
        f"<p>Hi {patient_name},</p>"
        f"<p>Great news — you've made excellent progress with your "
        f"<strong>{package_name}</strong> package at <strong>{clinic_name}</strong>!</p>"
        f"<p>You have <strong>{sessions_left} session{'s' if sessions_left != 1 else ''}</strong> remaining. "
        f"Consider renewing your package or asking about our membership plans "
        f"for ongoing discounts and benefits.</p>"
    )
    return MessagePayload(
        event="package_80pct_used",
        whatsapp_text=wa,
        sms_text=sms,
        email_subject=subject,
        email_html=_html("Keep Going — Renew Your Package", body_html),
    )


# ── Payment receipt ───────────────────────────────────────────────────────────

def payment_receipt(
    patient_name:   str,
    clinic_name:    str,
    invoice_number: str,
    amount:         str,    # formatted, e.g. "₹2,500.00"
    receipt_number: Optional[str],
    date_str:       str,
) -> MessagePayload:
    receipt = f"\n🧾 Receipt: {receipt_number}" if receipt_number else ""
    wa = (
        f"Hi {patient_name} ✅\n\n"
        f"Payment received at *{clinic_name}*.\n\n"
        f"💰 Amount: *{amount}*\n"
        f"📄 Invoice: {invoice_number}{receipt}\n"
        f"📅 Date: {date_str}\n\n"
        f"Thank you for visiting us!"
    )
    sms = f"HASTA: Payment of {amount} received. Invoice {invoice_number}. Thank you!"
    subject = f"Payment receipt — {invoice_number}"
    body_html = (
        f"<p>Hi {patient_name},</p>"
        f"<p>Thank you! Your payment at <strong>{clinic_name}</strong> has been received.</p>"
        f"<table style='background:#f9f9f9;padding:16px;border-radius:8px;width:100%'>"
        f"<tr><td style='color:#666'>Amount</td><td><strong>{amount}</strong></td></tr>"
        f"<tr><td style='color:#666'>Invoice</td><td>{invoice_number}</td></tr>"
        f"{'<tr><td style=\"color:#666\">Receipt</td><td>'+receipt_number+'</td></tr>' if receipt_number else ''}"
        f"<tr><td style='color:#666'>Date</td><td>{date_str}</td></tr>"
        f"</table>"
        f"<p>We look forward to seeing you again!</p>"
    )
    return MessagePayload(
        event="payment_receipt",
        whatsapp_text=wa,
        sms_text=sms,
        email_subject=subject,
        email_html=_html("Payment Received ✓", body_html),
    )


# ── Low stock — internal alert ────────────────────────────────────────────────

def low_stock_alert(
    manager_name: str,
    branch_name:  str,
    items:        list[dict],  # [{"name": ..., "current": ..., "reorder": ...}]
) -> MessagePayload:
    item_lines = "\n".join(
        f"• {i['name']}: {i['current']} left (reorder at {i['reorder']})"
        for i in items[:10]
    )
    wa = (
        f"⚠️ *Low Stock Alert — {branch_name}*\n\n"
        f"Hi {manager_name}, the following items are below reorder level:\n\n"
        f"{item_lines}\n\n"
        f"Please raise a purchase order promptly."
    )
    sms = f"HASTA Alert: {len(items)} item(s) at {branch_name} are below reorder level. Check inventory."
    subject = f"Low Stock Alert — {branch_name} ({len(items)} items)"
    rows = "".join(
        f"<tr><td>{i['name']}</td><td style='color:#d97706'>{i['current']}</td>"
        f"<td>{i['reorder']}</td></tr>"
        for i in items
    )
    body_html = (
        f"<p>Hi {manager_name},</p>"
        f"<p>The following items at <strong>{branch_name}</strong> are at or below reorder level:</p>"
        f"<table style='width:100%;border-collapse:collapse'>"
        f"<thead><tr style='background:#f0f0f0'><th style='text-align:left;padding:8px'>Item</th>"
        f"<th style='padding:8px'>Current Stock</th><th style='padding:8px'>Reorder Level</th></tr></thead>"
        f"<tbody>{rows}</tbody></table>"
        f"<p>Please raise a purchase order as soon as possible.</p>"
    )
    return MessagePayload(
        event="low_stock_alert",
        whatsapp_text=wa,
        sms_text=sms,
        email_subject=subject,
        email_html=_html("Low Stock Alert ⚠️", body_html),
    )


# ── S7: Quote share ─────────────────────────────────────────────────────────


def quote_share(
    customer_name:  str,
    clinic_name:    str,
    quote_number:   str,
    title:          str,
    total_amount:   str,    # formatted, e.g. "₹54,000.00"
    valid_until:    str,    # display string, e.g. "31 May 2026"
    accept_url:     str,
    staff_message:  Optional[str] = None,
) -> MessagePayload:
    """
    Customer-facing quote share. WhatsApp text leads with the personal
    note from staff (if provided), then the quote details, then a clear
    CTA with the accept URL.

    SMS is the same content trimmed — no markdown, no emoji that
    carriers might mangle.
    """
    preamble = f"{staff_message.strip()}\n\n" if staff_message else ""
    wa = (
        f"Hi {customer_name} ✨\n\n"
        f"{preamble}"
        f"Here is your quote from *{clinic_name}*:\n\n"
        f"📋 {title}\n"
        f"💰 Total: *{total_amount}*\n"
        f"⏳ Valid until: {valid_until}\n"
        f"🔖 Quote #: {quote_number}\n\n"
        f"👉 View & accept: {accept_url}\n\n"
        f"Questions? Reply to this message."
    )
    sms = (
        f"HASTA: Your quote {quote_number} for {total_amount} is ready. "
        f"View: {accept_url}  Valid until {valid_until}."
    )
    subject = f"Your quote from {clinic_name} — {quote_number}"
    body_html = (
        f"<p>Hi {customer_name},</p>"
        + (f"<p>{staff_message}</p>" if staff_message else "")
        + f"<p>Thank you for visiting <strong>{clinic_name}</strong>. "
          f"Your personalised quote is ready.</p>"
          f"<table style='background:#f9f9f9;padding:16px;border-radius:8px;width:100%'>"
          f"<tr><td style='color:#666'>Quote #</td><td><strong>{quote_number}</strong></td></tr>"
          f"<tr><td style='color:#666'>Title</td><td>{title}</td></tr>"
          f"<tr><td style='color:#666'>Total</td><td><strong>{total_amount}</strong></td></tr>"
          f"<tr><td style='color:#666'>Valid until</td><td>{valid_until}</td></tr>"
          f"</table>"
          f"<p style='margin-top:20px'>"
          f"<a href='{accept_url}' "
          f"style='background:#048A81;color:white;padding:12px 20px;"
          f"text-decoration:none;border-radius:6px;font-weight:600;display:inline-block'>"
          f"View &amp; Accept Quote</a></p>"
          f"<p style='font-size:12px;color:#666;margin-top:24px'>"
          f"If the button above doesn&rsquo;t work, copy this link:<br>"
          f"<span style='font-family:monospace'>{accept_url}</span></p>"
    )
    return MessagePayload(
        event="quote_share",
        whatsapp_text=wa,
        sms_text=sms,
        email_subject=subject,
        email_html=_html("Your Quote is Ready 📋", body_html),
    )


# ── Aftercare templates (P5-04 — placeholders) ────────────────────────────────
# These three templates are referenced by app.tasks.aftercare_tasks but were
# never fully written out. Aftercare task scheduling is currently dormant (no
# Celery beat entry, no API hook). The stubs exist so the import paths
# resolve and the unit tests can patch them; calling them at runtime would
# produce a minimal but functional message that ops can still route via
# the comms gateway.
#
# When the aftercare flow is actually shipped, replace these with proper
# rendering identical in spirit to appointment_reminder etc.

def aftercare_now(
    *,
    patient_name: str,
    clinic_name:  str,
    treatment_type: str,
    aftercare_notes: str,
) -> MessagePayload:
    """Same-day aftercare message — sent immediately after a treatment."""
    body = (f"Hi {patient_name}, your {treatment_type or 'treatment'} at "
            f"{clinic_name} is complete. {aftercare_notes or 'Please follow the aftercare instructions given.'}".strip())
    return MessagePayload(
        event="aftercare_now",
        whatsapp_text=body,
        sms_text=body,
        email_subject="Your aftercare instructions",
        email_html=_html("Aftercare", body),
    )


def review_prompt(
    *,
    patient_name: str,
    clinic_name:  str,
    review_url:   str,
) -> MessagePayload:
    """Day-3 review-request message."""
    body = (f"Hi {patient_name}, hope your visit to {clinic_name} went well. "
            f"Could you share a short review? {review_url}")
    return MessagePayload(
        event="review_prompt",
        whatsapp_text=body,
        sms_text=body,
        email_subject="A quick favour 🙏",
        email_html=_html("How was your visit?", body),
    )


def treatment_followup(
    *,
    patient_name: str,
    clinic_name:  str,
    treatment_type: str,
    day_n:        int,
    aftercare_notes: str = "",
) -> MessagePayload:
    """Day-7 / Day-30 follow-up message."""
    body = (f"Hi {patient_name}, it's been {day_n} days since your "
            f"{treatment_type or 'treatment'} at {clinic_name}. "
            f"{aftercare_notes or 'How are you feeling? Reply to this message if you have any questions.'}".strip())
    return MessagePayload(
        event=f"treatment_followup_d{day_n}",
        whatsapp_text=body,
        sms_text=body,
        email_subject=f"{day_n}-day check-in",
        email_html=_html(f"How are things {day_n} days in?", body),
    )


# ── Memberships — S9-09 renewal reminders ──────────────────────────────────


def membership_renewal_t7(
    *,
    patient_name: str,
    clinic_name:  str,
    plan_name:    str,
    end_date_str: str,
) -> MessagePayload:
    """1-week-ahead membership renewal nudge."""
    body = (
        f"Hi {patient_name}, your {plan_name} membership at "
        f"{clinic_name} expires on {end_date_str}. "
        f"Renew now to keep your benefits without interruption."
    )
    return MessagePayload(
        event="membership_renewal_t7",
        whatsapp_text=body,
        sms_text=body,
        email_subject=f"Your {plan_name} membership renews in 7 days",
        email_html=_html("Membership renewal — 1 week to go", body),
    )


def membership_renewal_t1(
    *,
    patient_name: str,
    clinic_name:  str,
    plan_name:    str,
    end_date_str: str,
) -> MessagePayload:
    """Final renewal reminder — day before expiry."""
    body = (
        f"Hi {patient_name}, your {plan_name} membership at "
        f"{clinic_name} expires tomorrow ({end_date_str}). "
        f"Tap to renew and keep your benefits active."
    )
    return MessagePayload(
        event="membership_renewal_t1",
        whatsapp_text=body,
        sms_text=body,
        email_subject=f"Your {plan_name} membership expires tomorrow",
        email_html=_html("Last chance to renew", body),
    )
