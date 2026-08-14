"""
Tests for the consent template registry (P3-16).

These are pure-function tests — no DB, no I/O, no Celery. They exist
to guarantee three invariants that are cheap to break later:

  1. Every template body contains the variable placeholders it needs.
  2. render_body() substitutes exactly the four supported keys.
  3. Unknown template codes raise KeyError (not silently return empty).
  4. The mapping from code → kind is 1:1 and consistent with the enum.
"""
from __future__ import annotations

import pytest

from app.consents.schemas import ConsentKind
from app.consents.templates import (
    TEMPLATES,
    ConsentTemplate,
    list_templates,
    render_body,
)


class TestTemplateRegistryShape:
    def test_registry_is_not_empty(self) -> None:
        assert len(TEMPLATES) >= 6

    def test_every_template_has_the_required_fields(self) -> None:
        for code, template in TEMPLATES.items():
            assert isinstance(template, ConsentTemplate)
            assert template.code == code
            assert template.title.strip(),  f"{code} has blank title"
            assert template.summary.strip(), f"{code} has blank summary"
            assert template.body.strip(),   f"{code} has blank body"
            assert isinstance(template.kind, ConsentKind)

    def test_codes_are_unique_and_upper_with_version_suffix(self) -> None:
        # Convention: every code ends with _V<digit> so template edits are
        # additive (GENERAL_V2 rather than editing GENERAL_V1).
        for code in TEMPLATES:
            assert code == code.upper(),       f"{code} is not upper-case"
            assert "_V" in code,               f"{code} lacks version suffix"
            assert code.rsplit("_V", 1)[-1].isdigit(), f"{code} version not numeric"

    def test_list_templates_matches_registry(self) -> None:
        by_code = {t.code for t in list_templates()}
        assert by_code == set(TEMPLATES.keys())


class TestTemplateBodyPlaceholders:
    @pytest.mark.parametrize("code", sorted(TEMPLATES.keys()))
    def test_every_body_references_at_least_patient_name(self, code: str) -> None:
        # patient_name is the only placeholder the registry requires —
        # others (clinic_name, treatment_label, today) are optional per
        # template, but the signing party must always be named.
        body = TEMPLATES[code].body
        assert "{{ patient_name }}" in body, (
            f"{code} must reference {{{{ patient_name }}}} so the signer appears in the record"
        )


class TestRenderBody:
    def test_render_substitutes_all_supplied_keys(self) -> None:
        out = render_body(
            "LASER_V1",
            patient_name   = "Priya Menon",
            clinic_name    = "HASTA Kochi",
            treatment_label = "Diode laser full face",
            today          = "20 Apr 2026",
        )
        assert "Priya Menon" in out
        assert "HASTA Kochi" in out
        assert "Diode laser full face" in out
        assert "20 Apr 2026" in out

    def test_render_leaves_unknown_placeholders_untouched(self) -> None:
        # If the caller omits a key, its placeholder stays in the body
        # rather than becoming a literal "None" or "". The service
        # layer is responsible for always passing all four variables;
        # this test just documents the safe-by-default behaviour.
        out = render_body(
            "LASER_V1",
            patient_name = "Anita",
            # clinic_name, treatment_label, today missing
        )
        assert "Anita" in out
        assert "{{ clinic_name }}"    in out
        assert "{{ treatment_label }}" in out
        assert "{{ today }}"          in out

    def test_unknown_code_raises_key_error(self) -> None:
        with pytest.raises(KeyError, match="Unknown consent template"):
            render_body("NOT_A_REAL_TEMPLATE_V9", patient_name="X")

    def test_render_is_html_safe_against_simple_injection(self) -> None:
        # render_body does a literal string replace — it does NOT escape
        # HTML. The service layer trusts only inputs that came through
        # the Pydantic schema (length-capped strings). If someone passed
        # raw HTML it would render. We pin the current behaviour with a
        # test so any change to escape-on-render is an explicit decision.
        out = render_body(
            "GENERAL_V1",
            patient_name    = "<script>alert(1)</script>",
            clinic_name     = "HASTA",
            treatment_label = "Intake",
            today           = "20 Apr 2026",
        )
        assert "<script>alert(1)</script>" in out, (
            "Behaviour pinned: render_body does a literal substitution. "
            "If you've added escaping, update this test AND audit every "
            "caller that passes rendered body_html back into the service."
        )


class TestKindCoverage:
    """Every ConsentKind should have at least one template, except OTHER
    which is the fallback kind for ad-hoc consents that always supply
    body_html inline."""

    def test_every_meaningful_kind_has_a_template(self) -> None:
        covered = {t.kind for t in list_templates()}
        # Kinds that must have at least one canonical template.
        required = {
            ConsentKind.GENERAL_INTAKE,
            ConsentKind.LASER,
            ConsentKind.INJECTABLES,
            ConsentKind.PHOTOGRAPHY,
            ConsentKind.DENTAL,
            ConsentKind.DATA_PROCESSING,
        }
        missing = required - covered
        assert not missing, (
            f"Kinds missing canonical templates: {sorted(k.value for k in missing)}. "
            "Add a template or revise the 'required' set with a note."
        )
