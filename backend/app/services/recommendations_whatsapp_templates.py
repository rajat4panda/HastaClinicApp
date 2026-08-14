"""
WhatsApp templates for HIGH-confidence recommendation dispatch (S15.7-02).

Pure module — no DB, no comms client, no event bus. Given a
``Recommendation`` (or its relevant fields) plus a patient-name, emit
a ready-to-send WhatsApp body string.

Why one template per rec type
-----------------------------
The seven recommendation types cover meaningfully different
conversations:

  NEXT_PACKAGE              "your package is almost done, renew"
  COMPLEMENTARY_SERVICE     "you've done X, consider also Y"
  REENGAGEMENT              "been a while, come back"
  POST_TREATMENT_FOLLOWUP   "schedule the follow-up"
  PLATEAU_RESPONSE          "let's adjust the plan"
  GOAL_REACHED_UPSELL       "you hit the goal, maintain it"
  BIRTHDAY_OFFER            "birthday treat"

A single generic template would either be so bland it reads like spam
("We have a recommendation for you...") or would have to interpolate
the engine's internal ``reason`` field — which is written for staff,
not patients ("Patients on this curve typically renew").

Interpolation
-------------
Each template declares the variables it uses. ``render`` collects
those variables from a flat dict and substitutes them. Missing
variables fall through to safe defaults — we never want to send
"Hi {patient_name}" because of a code bug. The fallback dict is
the source of truth for safe defaults.

Compliance touches
------------------
Every template ends with the same opt-out line. The handler injects
the clinic phone number / opt-out instruction; the template itself
just carries the placeholder. Removing the opt-out line in the
template breaks the message contract — don't.
"""
from __future__ import annotations

from dataclasses import dataclass


# ── Safe defaults for every variable any template uses ─────────────────────


SAFE_DEFAULTS: dict[str, str] = {
    "patient_name":         "there",
    "clinic_name":          "the clinic",
    "branch_name":          "the clinic",
    "package_name":         "your package",
    "service_name":         "this service",
    "days_since":           "a few",
    "sessions_used":        "several",
    "sessions_total":       "several",
    "days_until_birthday":  "a few",
    "discount_pct":         "10",
    "opt_out_phrase":       "Reply STOP to unsubscribe.",
}


# ── Per-type templates ─────────────────────────────────────────────────────


# Each template is a list of paragraphs that get joined with a blank
# line at render time. Splitting into paragraphs reads better in
# WhatsApp and survives any future tightening on per-message length.
TEMPLATES: dict[str, list[str]] = {

    "NEXT_PACKAGE": [
        "Hi {patient_name}!",
        "You're {sessions_used} of {sessions_total} sessions into {package_name}.",
        "Most patients renew here to lock in their results. Want me to put together your renewal options?",
        "{opt_out_phrase}",
    ],

    "COMPLEMENTARY_SERVICE": [
        "Hi {patient_name}!",
        "Based on what we've been working on together, {service_name} is often a great next step. It pairs well with the treatments you're already booked for.",
        "Reply to this message if you'd like to know more.",
        "{opt_out_phrase}",
    ],

    "REENGAGEMENT": [
        "Hi {patient_name}, we miss you at {clinic_name}!",
        "It's been about {days_since} days since your last visit. We'd love to have you back — reply here and we'll set up a convenient slot.",
        "{opt_out_phrase}",
    ],

    "POST_TREATMENT_FOLLOWUP": [
        "Hi {patient_name}!",
        "It's been about {days_since} days since your consult. The window for the follow-up is usually 2-3 weeks — happy to book you in.",
        "Reply to this message with a day that works.",
        "{opt_out_phrase}",
    ],

    "PLATEAU_RESPONSE": [
        "Hi {patient_name}!",
        "Looking at your recent measurements, you've been holding steady. That's normal — and it usually means it's time to adjust the plan.",
        "Reply here and we'll set up a quick review with your doctor.",
        "{opt_out_phrase}",
    ],

    "GOAL_REACHED_UPSELL": [
        "Hi {patient_name} — congratulations on hitting your goal!",
        "The patients who keep their results longest move into a maintenance plan after this point. Want to chat about what that looks like for you?",
        "{opt_out_phrase}",
    ],

    "BIRTHDAY_OFFER": [
        "Hi {patient_name} — happy early birthday from all of us at {clinic_name}!",
        "Your birthday treat: {discount_pct}% off any service this month. Reply here to book.",
        "{opt_out_phrase}",
    ],
}


# Type-only generic fallback. Used when a rec type is published that
# this module doesn't have a specific template for. Stays deliberately
# bland so it can't be the "best" choice for any specific case — only
# the safe catch-all.
FALLBACK_TEMPLATE: list[str] = [
    "Hi {patient_name}!",
    "We have an update for you from {clinic_name}. Reply to this message and we'll share the details.",
    "{opt_out_phrase}",
]


# ── Rendered payload ───────────────────────────────────────────────────────


@dataclass(frozen=True)
class RenderedMessage:
    """A ready-to-send WhatsApp payload."""
    body:           str
    """The text that goes on the wire."""
    template_used:  str
    """Either the rec type, or 'fallback'. Used for the audit log."""
    variables_used: dict[str, str]
    """The resolved variables, useful when an audit log wants to record
    exactly what got interpolated."""


# ── Renderer ───────────────────────────────────────────────────────────────


def render(
    rec_type:  str,
    variables: dict[str, object | None],
) -> RenderedMessage:
    """Render a WhatsApp body for one HIGH-confidence rec.

    Pure function. ``variables`` is the caller's flat dict of values
    available for interpolation; missing keys fall through to
    SAFE_DEFAULTS. The caller is responsible for filling in patient_name,
    clinic_name, opt_out_phrase, plus any rec-type-specific fields like
    package_name and sessions_total.

    Returns a RenderedMessage with the body + template_used label for
    audit purposes.
    """
    template = TEMPLATES.get(rec_type)
    template_used = rec_type
    if template is None:
        template = FALLBACK_TEMPLATE
        template_used = "fallback"

    # Build the resolved variable set: caller-provided overrides
    # SAFE_DEFAULTS. Coerce everything to str so format() can't crash
    # on a None or a number we forgot to stringify.
    resolved: dict[str, str] = dict(SAFE_DEFAULTS)
    for k, v in variables.items():
        if v is None:
            continue
        resolved[k] = str(v)

    # Interpolate one paragraph at a time. If a paragraph references a
    # variable that isn't in resolved (despite SAFE_DEFAULTS), we fall
    # back to a placeholder so the message ships rather than crashes.
    # (Should never happen if templates and SAFE_DEFAULTS stay in sync,
    # but cheap safety net.)
    paragraphs: list[str] = []
    for para in template:
        try:
            paragraphs.append(para.format(**resolved))
        except KeyError as missing:
            paragraphs.append(
                para.replace("{" + missing.args[0] + "}", "—")
            )

    body = "\n\n".join(paragraphs).strip()
    return RenderedMessage(
        body=body,
        template_used=template_used,
        variables_used=resolved,
    )


# ── Variable extraction from a Recommendation ──────────────────────────────


def variables_from_factors(
    rec_type:     str,
    factors:      dict[str, object],
) -> dict[str, object | None]:
    """Pull template-relevant variables out of a Recommendation.factors_jsonb.

    The engine writes structured `factors` per rule (see
    ``recommendation_rules.py``). This function does the type-aware
    extraction so the handler doesn't have to know per-rule shapes.

    Always returns a dict (possibly empty). Caller layers patient_name,
    clinic_name, and opt_out_phrase on top.
    """
    out: dict[str, object | None] = {}

    if rec_type == "NEXT_PACKAGE":
        out["sessions_used"]  = factors.get("sessions_used")
        out["sessions_total"] = factors.get("sessions_total")
        # package_name is supplied by the orchestrating service since the
        # factors dict only carries IDs.
        out["package_name"]   = factors.get("package_name")

    elif rec_type == "COMPLEMENTARY_SERVICE":
        out["service_name"]   = factors.get("service_name")

    elif rec_type == "REENGAGEMENT":
        out["days_since"]     = factors.get("days_since_last_appointment")

    elif rec_type == "POST_TREATMENT_FOLLOWUP":
        out["days_since"]     = factors.get("days_since")

    elif rec_type == "BIRTHDAY_OFFER":
        out["days_until_birthday"] = factors.get("days_until_birthday")
        # Discount pct is a clinic-policy decision; the engine's rule
        # itself doesn't choose one. The handler may set this from
        # branch settings or fall through to the safe default of "10".

    # PLATEAU_RESPONSE and GOAL_REACHED_UPSELL have no rec-specific
    # interpolation variables; they use SAFE_DEFAULTS only.

    return out
