"""Patch instructions: ``package_upsell_offer`` template (P5-06).

Append the function below to ``backend/app/comms/templates.py``.
Same shape as ``review_prompt`` from P5-04 — short message, single
CTA, optional offer terms inline.

Tone notes
----------
The patient is in mid-package (~80% used). The message should not
read as marketing spam. It should:
  - Acknowledge they're approaching the end of their package
    ("You've used X of Y sessions").
  - Surface one simple offer (10% off renewal).
  - One tap to renew.

Avoid:
  - "Don't lose your sessions!" (alarmist; the unused 20% are still
    theirs).
  - Multiple offers / cross-sells (clutter, easier to ignore).
  - Long copy. WhatsApp threads with paragraphs lose attention.
"""

# Append to backend/app/comms/templates.py:
"""
# ── Package upsell offer (P5-06, PACKAGE_80_USED kind) ─────────────────────────

def package_upsell_offer(
    patient_name:       str,
    package_name:       str,
    sessions_used:      int,
    sessions_total:     int,
    offer_discount_pct: Optional[float],   # e.g. 10.0 → '10% off'
    offer_expires_at:   Optional[datetime],
    renew_url:          str,
) -> MessagePayload:
    '''
    Sent when a patient_package crosses 80% used. One short message,
    one CTA (renew with discount). Designed not to read as spam.
    '''
    sessions_left = max(0, int(sessions_total) - int(sessions_used))

    # Offer terms — render inline only when provided. A campaign with no
    # discount (manager opted out at the per-branch level — future story)
    # gets a softer "consider renewing" message.
    if offer_discount_pct is not None and offer_discount_pct > 0:
        discount_int = int(offer_discount_pct) if offer_discount_pct == int(offer_discount_pct) else offer_discount_pct
        offer_block_wa = (
            f\"\\n\\nAs a thank-you, your renewal includes \"
            f\"*{discount_int}% off* if you book within \"
        )
        offer_block_html = (
            f\"<p style='background:#f8f5ee;border-left:3px solid #B89A5A;\"
            f\"padding:12px 16px;margin:12px 0'>\"
            f\"As a thank-you, your renewal includes \"
            f\"<strong>{discount_int}% off</strong> if you book within \"
        )
        if offer_expires_at:
            expires_str = offer_expires_at.strftime('%-d %B %Y')
            offer_block_wa   += f\"the next 30 days (offer ends {expires_str}).\"
            offer_block_html += f\"the next 30 days (offer ends <strong>{expires_str}</strong>).</p>\"
        else:
            offer_block_wa   += \"the next 30 days.\"
            offer_block_html += \"the next 30 days.</p>\"
    else:
        offer_block_wa   = \"\"
        offer_block_html = \"\"

    wa = (
        f\"Hi {patient_name},\\n\\n\"
        f\"You've used {sessions_used} of {sessions_total} sessions in your \"
        f\"*{package_name}* package — {sessions_left} session(s) left.\"
        f\"{offer_block_wa}\\n\\n\"
        f\"When you're ready to continue, you can renew here:\\n{renew_url}\"
    )
    sms = (
        f\"HASTA: {sessions_left}/{sessions_total} sessions left in your \"
        f\"{package_name}. Renew: {renew_url}\"
    )
    subject = f\"You're nearly through your {package_name}\"
    body_html = (
        f\"<p>Hi {patient_name},</p>\"
        f\"<p>You've used <strong>{sessions_used} of {sessions_total}</strong> \"
        f\"sessions in your <strong>{package_name}</strong> package — \"
        f\"{sessions_left} session(s) left.</p>\"
        f\"{offer_block_html}\"
        f\"<p>When you're ready to continue, your renewal is one tap away:</p>\"
        f\"<p><a href='{renew_url}' \"
        f\"style='background:#2E4057;color:white;padding:10px 18px;\"
        f\"text-decoration:none;border-radius:4px'>\"
        f\"Renew package</a></p>\"
    )
    return MessagePayload(
        event=\"package_upsell_offer\",
        whatsapp_text=wa,
        sms_text=sms,
        email_subject=subject,
        email_html=_html(\"Time to renew?\", body_html),
        waba_template_name=\"hasta_package_upsell_offer\",
    )
"""

# Required imports at the top of templates.py (most likely already present):
"""
from datetime import datetime
from typing import Optional
"""
