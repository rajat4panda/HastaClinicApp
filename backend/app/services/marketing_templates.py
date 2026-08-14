"""
Marketing template registry (S16-05).

Keyed by ``template_key`` (string). Each template has:

  * supported channels — set of {"whatsapp", "email", "sms"}
  * per-channel body — render(ctx) → str (with subject for email)
  * required context keys — what must exist in ctx for the template to render
  * waba_template_name — the Meta-approved WABA template name (None if
    free-form text only). v1 ships these as draft strings; cutting over
    to a Meta-approved template means populating this field.

Why a pure-Python registry vs a DB table
----------------------------------------
The template *content* could live in a DB row to enable admin editing
without a deploy. The S15.7 templates went the pure-Python route after
considering this — the trade-off is:

  Pure Python: simpler, version-controlled, requires deploy to edit
  DB-backed:   editable live, requires admin UI + preview + approval flow

For v1, pure Python wins. The marketing team writes the copy once,
engineering codes it up, future content tweaks ship via the regular
release process. The DB path is a future S16.x.

WABA approval reminder
----------------------
Real WhatsApp dispatch needs a Meta-approved template name + matching
body. Until that approval comes through, ``waba_template_name`` stays
None and the dispatcher falls back to a regular text send (which only
works inside the 24h reply window). The marketing team must coordinate
template submission with the engineering team before activating any
WhatsApp campaign in production.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional


@dataclass(frozen=True)
class RenderedMessage:
    body:    str
    subject: Optional[str] = None  # email only


@dataclass(frozen=True)
class MarketingTemplate:
    key:                 str
    name:                str         # human-friendly label for the UI
    channels:            frozenset   # {"whatsapp","email","sms"}
    required_ctx:        frozenset
    render:              Callable    # (channel: str, ctx: dict) -> RenderedMessage
    waba_template_name:  Optional[str] = None
    # SMS-specific constraint: keep body under 320 chars (2 SMS segments).
    # The dispatcher checks this; for templates not designed for SMS,
    # exclude 'sms' from channels.
    notes:               str = ""


# ── Renderers ──────────────────────────────────────────────────────────────

# Each renderer is a small closure over a template body. We keep them
# inline rather than loading from files so the test suite can introspect
# them. The templates use {{var}} mustache-style placeholders; the
# render layer does plain str.replace, matching the legacy convention
# from automation/engine.py — Jinja2 is overkill for marketing copy.


def _render_str(template: str, ctx: dict) -> str:
    out = template
    for k, v in ctx.items():
        out = out.replace("{{" + k + "}}", str(v) if v is not None else "")
    return out


def _make_renderer(
    whatsapp_body: Optional[str] = None,
    email_body:    Optional[str] = None,
    email_subject: Optional[str] = None,
    sms_body:      Optional[str] = None,
) -> Callable[[str, dict], RenderedMessage]:
    """Bundle per-channel bodies into one callable.

    The dispatcher passes channel='whatsapp'|'email'|'sms'; the renderer
    returns the matching RenderedMessage or raises if the template
    doesn't support the requested channel (defense — should be caught
    earlier by the channels set on the MarketingTemplate)."""

    def _r(channel: str, ctx: dict) -> RenderedMessage:
        if channel == "whatsapp":
            if whatsapp_body is None:
                raise ValueError("Template has no WhatsApp body")
            return RenderedMessage(body=_render_str(whatsapp_body, ctx))
        if channel == "email":
            if email_body is None or email_subject is None:
                raise ValueError("Template has no email body/subject")
            return RenderedMessage(
                body=_render_str(email_body, ctx),
                subject=_render_str(email_subject, ctx),
            )
        if channel == "sms":
            if sms_body is None:
                raise ValueError("Template has no SMS body")
            body = _render_str(sms_body, ctx)
            if len(body) > 320:
                raise ValueError(f"SMS body exceeds 320 chars: {len(body)}")
            return RenderedMessage(body=body)
        raise ValueError(f"Unknown channel: {channel!r}")

    return _r


# ── Templates ──────────────────────────────────────────────────────────────


_TEMPLATES: dict[str, MarketingTemplate] = {}


def _register(t: MarketingTemplate) -> None:
    _TEMPLATES[t.key] = t


# 1. Birthday greeting with discount
_register(MarketingTemplate(
    key="birthday_greeting",
    name="Birthday greeting + 15% off",
    channels=frozenset({"whatsapp", "email", "sms"}),
    required_ctx=frozenset({"patient_name", "clinic_name", "discount_code"}),
    render=_make_renderer(
        whatsapp_body=(
            "Happy birthday, {{patient_name}}! 🎂\n\n"
            "From everyone at {{clinic_name}}, we wish you a wonderful year ahead. "
            "As a small gift, here's *15% off* your next treatment — "
            "use code *{{discount_code}}* before {{expiry_date}}.\n\n"
            "Reply or call us to book."
        ),
        email_subject="Happy birthday, {{patient_name}} 🎂 — a gift from {{clinic_name}}",
        email_body=(
            "Dear {{patient_name}},\n\n"
            "Happy birthday from all of us at {{clinic_name}}!\n\n"
            "As our gift to you this year, please enjoy 15% off your next "
            "treatment with us. Use code {{discount_code}} when booking, "
            "valid until {{expiry_date}}.\n\n"
            "Warmest wishes,\n"
            "The {{clinic_name}} team"
        ),
        sms_body=(
            "Happy birthday {{patient_name}}! {{clinic_name}} gifts you 15% off "
            "your next treatment - code {{discount_code}}, valid till {{expiry_date}}."
        ),
    ),
))

# 2. Lapsed patient win-back
_register(MarketingTemplate(
    key="lapsed_winback_intro",
    name="Lapsed win-back — step 0 (intro)",
    channels=frozenset({"whatsapp", "email"}),
    required_ctx=frozenset({"patient_name", "clinic_name", "last_visit_months"}),
    render=_make_renderer(
        whatsapp_body=(
            "Hi {{patient_name}}, it's been about {{last_visit_months}} months "
            "since we last saw you at {{clinic_name}}.\n\n"
            "We'd love to have you back. Reply YES and we'll book you a "
            "complimentary review consultation."
        ),
        email_subject="We miss you at {{clinic_name}}",
        email_body=(
            "Dear {{patient_name}},\n\n"
            "It's been about {{last_visit_months}} months since your last "
            "visit. We'd love to welcome you back — please reply to this "
            "email or call us to schedule a free review consultation.\n\n"
            "Warmly,\n"
            "{{clinic_name}}"
        ),
    ),
))

# 3. Lapsed patient win-back — follow-up (step 1)
_register(MarketingTemplate(
    key="lapsed_winback_followup",
    name="Lapsed win-back — step 1 (follow-up with offer)",
    channels=frozenset({"whatsapp", "email"}),
    required_ctx=frozenset({"patient_name", "clinic_name", "discount_pct"}),
    render=_make_renderer(
        whatsapp_body=(
            "Hi {{patient_name}}, one more nudge from {{clinic_name}}.\n\n"
            "If you book in the next 7 days, we'll apply {{discount_pct}}% off "
            "to any treatment. Reply BOOK to claim."
        ),
        email_subject="One-week-only: {{discount_pct}}% off your return to {{clinic_name}}",
        email_body=(
            "Dear {{patient_name}},\n\n"
            "Following up — if you book a treatment in the next 7 days, "
            "we'll apply {{discount_pct}}% off any service. No code needed; "
            "we'll apply it automatically.\n\n"
            "Reply to this email or call us to book.\n\n"
            "{{clinic_name}}"
        ),
    ),
))

# 4. Lead nurture step 1
_register(MarketingTemplate(
    key="lead_nurture_warm_1",
    name="Lead nurture — touch 1 (introduction)",
    channels=frozenset({"whatsapp", "email"}),
    required_ctx=frozenset({"patient_name", "clinic_name", "interested_service"}),
    render=_make_renderer(
        whatsapp_body=(
            "Hi {{patient_name}}, thanks for your interest in {{interested_service}} "
            "at {{clinic_name}}.\n\n"
            "Would you like a free 15-minute video or in-person consultation "
            "to talk through what's right for you? Reply YES for a call back."
        ),
        email_subject="Your enquiry about {{interested_service}}",
        email_body=(
            "Dear {{patient_name}},\n\n"
            "Thanks for getting in touch about {{interested_service}}. "
            "We'd be happy to arrange a free 15-minute consultation — please "
            "reply with a preferred time and we'll confirm.\n\n"
            "{{clinic_name}}"
        ),
    ),
))

# 5. Lead nurture step 2 — case studies
_register(MarketingTemplate(
    key="lead_nurture_warm_2",
    name="Lead nurture — touch 2 (results)",
    channels=frozenset({"whatsapp", "email"}),
    required_ctx=frozenset({"patient_name", "clinic_name", "interested_service"}),
    render=_make_renderer(
        whatsapp_body=(
            "Hi {{patient_name}}, want to see what {{interested_service}} "
            "looks like for our patients? Reply YES and we'll send a short "
            "set of before/after photos (anonymised) and average timelines."
        ),
        email_subject="Real results from {{interested_service}} at {{clinic_name}}",
        email_body=(
            "Dear {{patient_name}},\n\n"
            "Following up on your interest in {{interested_service}}. "
            "We've put together a short summary of typical outcomes and "
            "timelines — reply REQUEST and we'll send it across.\n\n"
            "{{clinic_name}}"
        ),
    ),
))

# 6. Lead nurture step 3 — final offer
_register(MarketingTemplate(
    key="lead_nurture_warm_3",
    name="Lead nurture — touch 3 (final offer)",
    channels=frozenset({"whatsapp", "email"}),
    required_ctx=frozenset({"patient_name", "clinic_name"}),
    render=_make_renderer(
        whatsapp_body=(
            "Hi {{patient_name}}, last note from {{clinic_name}}. "
            "If you'd like to chat, we're holding a 10% off introductory "
            "offer for new patients until end of this week. Reply or call "
            "to use it."
        ),
        email_subject="Last call: 10% off intro from {{clinic_name}}",
        email_body=(
            "Dear {{patient_name}},\n\n"
            "Final note — we're holding a 10% introductory discount for "
            "you until end of this week. We'd love to have you in. Reply "
            "to this email or call to book.\n\n"
            "{{clinic_name}}"
        ),
    ),
))

# 7. Package renewal at 80%
_register(MarketingTemplate(
    key="package_renewal_80pct",
    name="Package renewal — 80% used trigger",
    channels=frozenset({"whatsapp", "email"}),
    required_ctx=frozenset({"patient_name", "package_name", "sessions_remaining"}),
    render=_make_renderer(
        whatsapp_body=(
            "Hi {{patient_name}}, you've used most of your {{package_name}} — "
            "*{{sessions_remaining}} session(s) remaining*.\n\n"
            "Renew now and we'll add 1 bonus session. Reply RENEW to book."
        ),
        email_subject="Renew your {{package_name}} + 1 bonus session",
        email_body=(
            "Dear {{patient_name}},\n\n"
            "You have {{sessions_remaining}} session(s) left in your "
            "{{package_name}}. Renew within the next 14 days and we'll add "
            "one extra session at no charge.\n\n"
            "Reply to confirm or call us to book."
        ),
    ),
))

# 8. Recommendation generated (high-confidence) — generic
_register(MarketingTemplate(
    key="rec_high_confidence",
    name="Recommendation — HIGH confidence nudge",
    channels=frozenset({"whatsapp", "email"}),
    required_ctx=frozenset({"patient_name", "recommended_item_name", "rationale"}),
    render=_make_renderer(
        whatsapp_body=(
            "Hi {{patient_name}}, based on your progress, we think "
            "*{{recommended_item_name}}* could be a strong next step for you.\n\n"
            "{{rationale}}\n\n"
            "Reply YES to schedule a chat about it."
        ),
        email_subject="A next-step suggestion from your team at the clinic",
        email_body=(
            "Dear {{patient_name}},\n\n"
            "Based on your treatment progress, your clinical team suggests "
            "{{recommended_item_name}} as a possible next step.\n\n"
            "{{rationale}}\n\n"
            "Reply to schedule a consultation."
        ),
    ),
))

# 9. Festival promo (one-off broadcast)
_register(MarketingTemplate(
    key="festival_promo",
    name="Festival promo (Diwali / Onam / etc.)",
    channels=frozenset({"whatsapp", "email", "sms"}),
    required_ctx=frozenset({"patient_name", "festival_name", "discount_pct", "expiry_date"}),
    render=_make_renderer(
        whatsapp_body=(
            "Hi {{patient_name}}, wishing you a happy {{festival_name}}! 🪔\n\n"
            "To celebrate, we're offering *{{discount_pct}}% off* on all "
            "treatments until {{expiry_date}}. Reply or call to book."
        ),
        email_subject="Happy {{festival_name}} — {{discount_pct}}% off until {{expiry_date}}",
        email_body=(
            "Dear {{patient_name}},\n\n"
            "Warm wishes for {{festival_name}}! As a thank-you to our "
            "patients, we're offering {{discount_pct}}% off any treatment "
            "until {{expiry_date}}.\n\n"
            "Reply to this email or call to book."
        ),
        sms_body=(
            "Happy {{festival_name}}! {{discount_pct}}% off all treatments "
            "till {{expiry_date}}. Call to book."
        ),
    ),
))

# 10. Generic SMS fallback for WABA failure — minimal info
_register(MarketingTemplate(
    key="sms_fallback_generic",
    name="SMS fallback when WhatsApp send fails",
    channels=frozenset({"sms"}),
    required_ctx=frozenset({"patient_name", "clinic_name"}),
    render=_make_renderer(
        sms_body=(
            "Hi {{patient_name}}, this is {{clinic_name}}. We tried to "
            "WhatsApp you with an update - please call us or reply to confirm."
        ),
    ),
    notes="Used by the dispatcher when sms_fallback=True on a step and "
          "WABA send returns a permanent failure. The body deliberately "
          "doesn't include the original promotional content — SMS is more "
          "expensive per send and many providers throttle promotional SMS.",
))


# ── Public lookup ──────────────────────────────────────────────────────────


def get_template(key: str) -> MarketingTemplate:
    """Resolve a template by key. Raises KeyError if unknown — callers
    should catch and surface as a 4xx, not a 500."""
    try:
        return _TEMPLATES[key]
    except KeyError as e:
        raise KeyError(f"Unknown marketing template: {key!r}") from e


def list_templates() -> list[MarketingTemplate]:
    """Return all registered templates. Used by the admin UI dropdown."""
    return list(_TEMPLATES.values())


def template_keys() -> list[str]:
    return list(_TEMPLATES.keys())
