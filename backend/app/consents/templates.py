"""
Consent template registry — P3-16.

Each entry is the canonical body of a consent form, keyed by a stable
code (e.g. ``LASER_V1``). When a new version is required — legal
review, treatment change, translation — add a new code and freeze the
old one. We NEVER edit an existing template code's body, because every
consent row records the code that was rendered into its ``body_html``.

Rendering is Jinja2-style ``{{ variable }}`` substitution inside the
body text at signing time; available variables are:

  patient_name        — name as captured on the signature pad
  treatment_label     — free-text label the front desk entered
  clinic_name         — from branch
  today               — current IST date, pre-formatted
"""
from __future__ import annotations

from dataclasses import dataclass

from app.consents.schemas import ConsentKind


@dataclass(frozen=True)
class ConsentTemplate:
    code:    str
    kind:    ConsentKind
    title:   str
    summary: str
    body:    str   # may contain {{ patient_name }} / {{ treatment_label }} etc.


# Keep entries ordered by kind, then by version. Versions only go up.
_TEMPLATES: tuple[ConsentTemplate, ...] = (
    ConsentTemplate(
        code="GENERAL_V1",
        kind=ConsentKind.GENERAL_INTAKE,
        title="General consent to treatment",
        summary="Core consent covering assessment, photography, and record keeping.",
        body=(
            "<h2>General consent to treatment</h2>"
            "<p>I, <strong>{{ patient_name }}</strong>, authorise the clinicians at "
            "{{ clinic_name }} to assess and treat me as clinically indicated. "
            "I confirm that I have disclosed my medical history, current medications, "
            "and known allergies truthfully.</p>"
            "<p>I understand that my records, including photographs taken for clinical "
            "purposes, will be stored securely and used only for treatment planning, "
            "outcomes tracking, and the legal obligations of the clinic.</p>"
            "<p>Signed on {{ today }} for: {{ treatment_label }}.</p>"
        ),
    ),
    ConsentTemplate(
        code="LASER_V1",
        kind=ConsentKind.LASER,
        title="Laser treatment consent",
        summary="Laser hair removal, photo-rejuvenation and related diode / Nd:YAG treatments.",
        body=(
            "<h2>Laser treatment consent</h2>"
            "<p>I, <strong>{{ patient_name }}</strong>, consent to laser treatment "
            "administered at {{ clinic_name }} for: <em>{{ treatment_label }}</em>.</p>"
            "<p>I understand the expected sensations, the recommended after-care "
            "(sun avoidance, gentle cleansing, no retinoids for 48 hours), and the "
            "known risks including temporary erythema, pigmentation changes, and in "
            "rare cases blistering or scarring.</p>"
            "<p>I have had the opportunity to ask questions and am satisfied with "
            "the answers. I accept that outcomes vary between individuals.</p>"
            "<p>Signed on {{ today }}.</p>"
        ),
    ),
    ConsentTemplate(
        code="INJECTABLES_V1",
        kind=ConsentKind.INJECTABLES,
        title="Injectables consent",
        summary="Botulinum toxin, dermal fillers and biostimulators.",
        body=(
            "<h2>Injectables consent</h2>"
            "<p>I, <strong>{{ patient_name }}</strong>, consent to the injectable "
            "treatment <em>{{ treatment_label }}</em> administered at {{ clinic_name }}.</p>"
            "<p>I acknowledge the commonly reported effects — bruising, swelling, "
            "temporary tenderness — and the less common risks including asymmetry, "
            "nodule formation, vascular occlusion, and allergic reaction. I confirm "
            "I am not pregnant or breastfeeding and have no active infection at the "
            "treatment site.</p>"
            "<p>I consent to the batch and product being recorded in my medical "
            "record for traceability. Signed on {{ today }}.</p>"
        ),
    ),
    ConsentTemplate(
        code="PHOTOGRAPHY_V1",
        kind=ConsentKind.PHOTOGRAPHY,
        title="Clinical photography consent",
        summary="Before/after clinical photography, storage and limited clinical sharing.",
        body=(
            "<h2>Clinical photography consent</h2>"
            "<p>I, <strong>{{ patient_name }}</strong>, consent to clinical "
            "photographs being taken at {{ clinic_name }} as part of "
            "<em>{{ treatment_label }}</em>.</p>"
            "<p>Photographs will be stored securely, will not be shared externally "
            "without a separate written consent, and will be retained for the period "
            "required by clinical record-keeping rules. I may request deletion at "
            "any time, subject to legal retention obligations.</p>"
            "<p>Signed on {{ today }}.</p>"
        ),
    ),
    ConsentTemplate(
        code="DENTAL_V1",
        kind=ConsentKind.DENTAL,
        title="Dental procedure consent",
        summary="Restorative, endodontic and prosthodontic procedures.",
        body=(
            "<h2>Dental procedure consent</h2>"
            "<p>I, <strong>{{ patient_name }}</strong>, consent to "
            "<em>{{ treatment_label }}</em> at {{ clinic_name }}. "
            "I have been informed of the recommended procedure, alternatives, "
            "expected outcome, and recognised risks including post-operative "
            "sensitivity, the small chance that endodontic treatment may not "
            "succeed, and the need for follow-up visits for multi-sitting courses.</p>"
            "<p>Signed on {{ today }}.</p>"
        ),
    ),
    ConsentTemplate(
        code="DATA_V1",
        kind=ConsentKind.DATA_PROCESSING,
        title="Data processing consent",
        summary="Lawful basis for processing personal and special-category health data.",
        body=(
            "<h2>Data processing consent</h2>"
            "<p>I, <strong>{{ patient_name }}</strong>, consent to "
            "{{ clinic_name }} processing my personal data — including health "
            "records, medical history, and treatment notes — for the purpose of "
            "delivering care, maintaining clinical records, and meeting legal "
            "obligations under applicable health-records regulations.</p>"
            "<p>I understand I may exercise my rights to access, correct, and "
            "request erasure of my data, subject to mandatory retention periods.</p>"
            "<p>Signed on {{ today }}.</p>"
        ),
    ),
)


TEMPLATES: dict[str, ConsentTemplate] = {t.code: t for t in _TEMPLATES}


def render_body(template_code: str, **vars: str) -> str:
    """Replace ``{{ key }}`` placeholders in the template body.

    Keeps logic outside Jinja because the template body is stored verbatim
    in the DB as legal evidence — we want a tiny, self-contained
    substitution that is easy to audit, not a full Jinja environment.
    """
    template = TEMPLATES.get(template_code)
    if template is None:
        raise KeyError(f"Unknown consent template: {template_code}")

    out = template.body
    for key, value in vars.items():
        out = out.replace("{{ " + key + " }}", value)
    return out


def list_templates() -> list[ConsentTemplate]:
    return list(_TEMPLATES)
