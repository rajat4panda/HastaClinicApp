"""Unit tests for app.automation.recommendations_whatsapp_templates (S15.7-04)."""
from __future__ import annotations

import pytest

from app.services.recommendations_whatsapp_templates import (
    FALLBACK_TEMPLATE,
    SAFE_DEFAULTS,
    TEMPLATES,
    render,
    variables_from_factors,
)


# ─── Template coverage ────────────────────────────────────────────────────


REC_TYPES = [
    "NEXT_PACKAGE", "COMPLEMENTARY_SERVICE", "REENGAGEMENT",
    "POST_TREATMENT_FOLLOWUP", "PLATEAU_RESPONSE",
    "GOAL_REACHED_UPSELL", "BIRTHDAY_OFFER",
]


def test_seven_templates_exist():
    assert set(TEMPLATES.keys()) == set(REC_TYPES)


def test_every_template_has_opt_out_phrase():
    """Compliance contract: every template must reference {opt_out_phrase}."""
    for rec_type, paragraphs in TEMPLATES.items():
        joined = "\n".join(paragraphs)
        assert "{opt_out_phrase}" in joined, f"{rec_type} missing opt_out_phrase"


def test_fallback_has_opt_out_phrase():
    joined = "\n".join(FALLBACK_TEMPLATE)
    assert "{opt_out_phrase}" in joined


def test_every_template_starts_with_a_greeting():
    """All templates open with 'Hi' or 'Hello' — sets the tone."""
    for rec_type, paragraphs in TEMPLATES.items():
        first = paragraphs[0]
        assert first.startswith(("Hi ", "Hello ")), (
            f"{rec_type} doesn't start with a greeting: {first!r}"
        )


# ─── Safe defaults ────────────────────────────────────────────────────────


def test_safe_defaults_present_for_every_template_variable():
    """If a template references {foo}, SAFE_DEFAULTS must include foo."""
    import re
    pattern = re.compile(r"\{([a-zA-Z_]+)\}")
    used: set[str] = set()
    for paragraphs in TEMPLATES.values():
        for p in paragraphs:
            used.update(pattern.findall(p))
    for p in FALLBACK_TEMPLATE:
        used.update(pattern.findall(p))
    missing = used - set(SAFE_DEFAULTS.keys())
    assert not missing, (
        f"Templates use variables without a safe default: {missing}"
    )


def test_safe_default_for_patient_name_is_friendly():
    """If we ever crash to defaults, the patient should not see '{patient_name}'."""
    assert SAFE_DEFAULTS["patient_name"] in ("there", "friend")


# ─── render() — basic ─────────────────────────────────────────────────────


def test_render_interpolates_provided_variables():
    msg = render("NEXT_PACKAGE", {
        "patient_name":     "Priya",
        "package_name":     "Glow Pack",
        "sessions_used":    5,
        "sessions_total":   6,
        "opt_out_phrase":   "Reply STOP.",
    })
    assert "Priya" in msg.body
    assert "Glow Pack" in msg.body
    assert "5 of 6" in msg.body
    assert "Reply STOP." in msg.body
    assert msg.template_used == "NEXT_PACKAGE"


def test_render_falls_back_to_safe_defaults_for_missing_vars():
    """Caller forgets to pass patient_name — message still ships."""
    msg = render("NEXT_PACKAGE", {})
    assert "{patient_name}" not in msg.body
    assert SAFE_DEFAULTS["patient_name"] in msg.body
    # The package_name default is "your package"
    assert "your package" in msg.body


def test_render_uses_fallback_for_unknown_rec_type():
    msg = render("NONSENSE_TYPE", {"patient_name": "Anita"})
    assert msg.template_used == "fallback"
    assert "Anita" in msg.body


def test_render_coerces_numeric_variables_to_str():
    """Don't crash when sessions_used arrives as int."""
    msg = render("NEXT_PACKAGE", {
        "sessions_used":  3,
        "sessions_total": 6,
    })
    assert "3 of 6" in msg.body


def test_render_treats_none_values_as_missing():
    """If a caller passes None, fall through to SAFE_DEFAULTS."""
    msg = render("NEXT_PACKAGE", {"patient_name": None})
    assert SAFE_DEFAULTS["patient_name"] in msg.body


def test_render_records_resolved_variables():
    msg = render("NEXT_PACKAGE", {"patient_name": "Priya"})
    assert msg.variables_used["patient_name"] == "Priya"
    # Untouched defaults still present
    assert msg.variables_used["clinic_name"] == SAFE_DEFAULTS["clinic_name"]


# ─── render() — paragraph joining ─────────────────────────────────────────


def test_paragraphs_joined_with_blank_lines():
    msg = render("NEXT_PACKAGE", {"patient_name": "Priya"})
    # The template has 4 paragraphs joined by \n\n.
    parts = msg.body.split("\n\n")
    assert len(parts) == 4


def test_body_has_no_unresolved_placeholders():
    """No '{name}' or '{foo}' should ever survive into the wire body."""
    import re
    placeholder = re.compile(r"\{[a-zA-Z_]+\}")
    for rec_type in REC_TYPES:
        msg = render(rec_type, {})
        leftover = placeholder.findall(msg.body)
        assert not leftover, (
            f"{rec_type} body has unresolved placeholders: {leftover}"
        )


# ─── render() — per-type spot checks ───────────────────────────────────────


def test_reengagement_uses_days_since():
    msg = render("REENGAGEMENT", {
        "patient_name": "Rita",
        "days_since":   120,
        "clinic_name":  "Hasta",
    })
    assert "120" in msg.body
    assert "Hasta" in msg.body


def test_post_treatment_followup_uses_days_since():
    msg = render("POST_TREATMENT_FOLLOWUP", {
        "patient_name": "Karan",
        "days_since":   12,
    })
    assert "12" in msg.body


def test_birthday_offer_uses_discount_pct():
    msg = render("BIRTHDAY_OFFER", {
        "patient_name":         "Karan",
        "days_until_birthday":  5,
        "discount_pct":         15,
        "clinic_name":          "Hasta",
    })
    assert "15%" in msg.body
    assert "Hasta" in msg.body


def test_plateau_response_renders_without_extra_vars():
    """PLATEAU_RESPONSE has no rec-specific variables; should still render."""
    msg = render("PLATEAU_RESPONSE", {"patient_name": "Asha"})
    assert "Asha" in msg.body
    assert msg.template_used == "PLATEAU_RESPONSE"


def test_goal_reached_renders_without_extra_vars():
    msg = render("GOAL_REACHED_UPSELL", {"patient_name": "Asha"})
    assert "Asha" in msg.body
    assert "congratulations" in msg.body.lower()


# ─── variables_from_factors ───────────────────────────────────────────────


def test_factors_extract_next_package():
    out = variables_from_factors("NEXT_PACKAGE", {
        "sessions_used":  4,
        "sessions_total": 6,
        "pct_used":       0.667,
        "rule":           "package_near_completion",
    })
    assert out == {
        "sessions_used":  4,
        "sessions_total": 6,
        "package_name":   None,
    }


def test_factors_extract_reengagement():
    out = variables_from_factors("REENGAGEMENT", {
        "days_since_last_appointment": 95,
        "rule":                        "lapsed_patient",
    })
    assert out == {"days_since": 95}


def test_factors_extract_birthday():
    out = variables_from_factors("BIRTHDAY_OFFER", {
        "days_until_birthday": 7,
        "rule":                "birthday_window",
    })
    assert out == {"days_until_birthday": 7}


def test_factors_extract_returns_empty_for_no_extra_vars():
    """PLATEAU_RESPONSE pulls nothing from factors — and that's ok."""
    out = variables_from_factors("PLATEAU_RESPONSE", {
        "alert_id":   "abc",
        "alert_type": "PLATEAU",
        "rule":       "plateau_alert_open",
    })
    assert out == {}


def test_factors_extract_unknown_type_returns_empty():
    out = variables_from_factors("NONSENSE_TYPE", {"foo": "bar"})
    assert out == {}


# ─── Integration: factors → render flow ──────────────────────────────────


def test_full_pipeline_for_next_package():
    """End-to-end render using factors_from_engine + caller-supplied
    patient/clinic context. Mirrors what the real handler does."""
    factors = {
        "sessions_used":  4,
        "sessions_total": 6,
        "patient_package_id": "uuid-here",
        "rule":           "package_near_completion",
    }
    template_vars = variables_from_factors("NEXT_PACKAGE", factors)
    template_vars["patient_name"]    = "Priya"
    template_vars["package_name"]    = "Laser Hair Removal 6"
    template_vars["clinic_name"]     = "Hasta Clinic"
    template_vars["opt_out_phrase"]  = "Reply STOP."

    msg = render("NEXT_PACKAGE", template_vars)
    assert "Priya" in msg.body
    assert "Laser Hair Removal 6" in msg.body
    assert "4 of 6" in msg.body
    assert "Reply STOP." in msg.body
    assert msg.template_used == "NEXT_PACKAGE"


# ─── Length / readability checks ──────────────────────────────────────────


def test_rendered_body_under_1600_chars():
    """WhatsApp has a 4096-char limit; we stay well under for readability."""
    for rec_type in REC_TYPES:
        msg = render(rec_type, {})
        assert len(msg.body) < 1600, (
            f"{rec_type} renders to {len(msg.body)} chars (target < 1600)"
        )


def test_rendered_body_at_least_50_chars():
    """A 10-character message would be spam. Sanity floor."""
    for rec_type in REC_TYPES:
        msg = render(rec_type, {"patient_name": "Test"})
        assert len(msg.body) >= 50, (
            f"{rec_type} renders to only {len(msg.body)} chars"
        )
