"""
app/clinical/templates.py — Procedure template library (Step 8).

Templates auto-fill SOAP fields when a doctor selects a common procedure.
Each template provides default subjective, objective, assessment, plan text
that the doctor edits before saving.

Adding a new template: append to TEMPLATES list below — no migration needed.
"""
from __future__ import annotations

from typing import TypedDict


class ProcedureTemplate(TypedDict):
    code:        str
    name:        str
    department:  str           # SKIN | HAIR | DENTAL | AESTHETIC | WELLNESS
    subjective:  str
    objective:   str
    assessment:  str
    plan:        str
    follow_up_days: int


TEMPLATES: list[ProcedureTemplate] = [
    # ── AESTHETIC ─────────────────────────────────────────────────────────────
    {
        "code":        "BOTOX-FOREHEAD",
        "name":        "Botox — Forehead & Glabellar Lines",
        "department":  "AESTHETIC",
        "subjective":  "Patient presents with concern about forehead lines and frown lines (glabellar complex). No previous botulinum toxin treatment in this area in the past 3 months. No known allergy to botulinum toxin or human albumin.",
        "objective":   "Moderate forehead rhytids at rest. Glabellar complex with dynamic lines. Frontalis and corrugator muscles assessed. Brow position symmetric. No ptosis noted.",
        "assessment":  "Forehead rhytids and glabellar complex lines amenable to botulinum toxin type A injection.",
        "plan":        "Botulinum toxin type A (Botox/Dysport) injected into forehead (frontalis) and glabellar complex (corrugator, procerus) muscles. Total units to be documented in vitals. Ice applied post-procedure. Patient advised to avoid lying down for 4 hours, avoid strenuous exercise for 24 hours. Review at 2 weeks.",
        "follow_up_days": 14,
    },
    {
        "code":        "BOTOX-CROW",
        "name":        "Botox — Crow's Feet",
        "department":  "AESTHETIC",
        "subjective":  "Patient concerns about lateral canthal lines (crow's feet) at rest and on animation. No prior treatment in this zone in past 3 months.",
        "objective":   "Lateral canthal rhytids present bilaterally, grade 2-3 on animation. Orbicularis oculi assessed. No lagophthalmos or dry eye symptoms.",
        "assessment":  "Lateral canthal rhytids (crow's feet) suitable for botulinum toxin A treatment.",
        "plan":        "Botulinum toxin type A injected bilaterally into lateral orbicularis oculi. Units per side documented. Ice post-procedure. Standard post-care advice given. Review 2 weeks.",
        "follow_up_days": 14,
    },
    {
        "code":        "FILLER-LIPS",
        "name":        "Dermal Filler — Lip Augmentation",
        "department":  "AESTHETIC",
        "subjective":  "Patient requests lip volume enhancement and/or border definition. No prior filler in lip area in past 6 months. No known allergy to hyaluronic acid. No active herpes labialis.",
        "objective":   "Upper and lower lip assessed. Vermilion border, cupid's bow, and philtrum columns noted. Pre-treatment photos taken.",
        "assessment":  "Lip hypoplasia / asymmetry amenable to hyaluronic acid filler augmentation.",
        "plan":        "Topical anaesthetic applied. Hyaluronic acid filler (product/volume documented) injected into lip body and/or vermilion border using cannula/needle technique. Massage performed. Ice applied. Patient advised: avoid pressure on lips for 24h, avoid alcohol, NSAIDs for 24h. Emergency hyaluronidase available on site. Review 2-4 weeks.",
        "follow_up_days": 21,
    },
    {
        "code":        "FILLER-NASOLABIAL",
        "name":        "Dermal Filler — Nasolabial Folds",
        "department":  "AESTHETIC",
        "subjective":  "Patient presents with nasolabial fold deepening. No prior filler in this zone past 9-12 months. No allergy to HA. No blood thinners.",
        "objective":   "Nasolabial folds graded bilaterally (Glogau/Wrinkle Severity Rating Scale). Midface volume assessed. Pre-treatment photos obtained.",
        "assessment":  "Nasolabial fold deepening secondary to midface volume loss. Suitable for HA filler.",
        "plan":        "Topical anaesthetic applied. Hyaluronic acid filler (product/volume documented) injected into nasolabial fold region via cannula/needle. Aspiration performed before injection. Post-procedure massage. Ice applied. Hyaluronidase on standby. Review 3-4 weeks.",
        "follow_up_days": 28,
    },

    # ── SKIN ──────────────────────────────────────────────────────────────────
    {
        "code":        "LASER-CO2",
        "name":        "CO2 Fractional Laser Resurfacing",
        "department":  "SKIN",
        "subjective":  "Patient presents for skin resurfacing for acne scars / photo ageing / texture improvement. Fitzpatrick skin type documented. No isotretinoin in past 6 months. No active skin infection or open wounds in treatment area.",
        "objective":   "Skin type, texture, and scarring assessed. Treatment area marked. No active rosacea flare or herpes outbreak.",
        "assessment":  "Acne scarring / photo-ageing / dyspigmentation amenable to fractional CO2 laser resurfacing.",
        "plan":        "Topical anaesthetic applied for 45-60 min under occlusion. CO2 fractional laser (settings documented: density, energy, passes). Cooling applied post-laser. Emollient and SPF applied. Post-care instructions given: gentle cleanser, emollient, strict sun avoidance. Downtime 5-7 days discussed. Review at 4 weeks; full results at 3-6 months.",
        "follow_up_days": 28,
    },
    {
        "code":        "CHEMICAL-PEEL",
        "name":        "Chemical Peel",
        "department":  "SKIN",
        "subjective":  "Patient requests chemical peel for pigmentation / acne / texture improvement. Skin prep confirmed (retinoids stopped 5 days prior). No active skin infection.",
        "objective":   "Fitzpatrick type documented. Skin assessment: comedones, pigmentation, texture. Pre-treatment photos taken.",
        "assessment":  "Suitable for superficial/medium chemical peel.",
        "plan":        "Skin degreased. Chemical peel solution applied (agent, concentration, time documented). Endpoint frosting assessed. Neutralised as indicated. Emollient + SPF applied. Post-care: gentle cleanser, no picking, avoid sun. Review 2 weeks.",
        "follow_up_days": 14,
    },
    {
        "code":        "HYDRAFACIAL",
        "name":        "HydraFacial Treatment",
        "department":  "SKIN",
        "subjective":  "Patient presents for skin hydration and cleansing. No active cystic acne in treatment area.",
        "objective":   "Skin assessed: oiliness, congestion, hydration level. No contraindications noted.",
        "assessment":  "Skin suitable for HydraFacial medical-grade facial.",
        "plan":        "HydraFacial performed: cleanse & peel, extract & hydrate, fuse & protect steps completed. Serums applied (types documented). SPF applied. Home care advice given. Recommend monthly treatment.",
        "follow_up_days": 30,
    },

    # ── HAIR ──────────────────────────────────────────────────────────────────
    {
        "code":        "PRP-HAIR",
        "name":        "PRP — Hair Restoration",
        "department":  "HAIR",
        "subjective":  "Patient presents with hair thinning / androgenetic alopecia. Duration and progression documented. Current medications noted (finasteride, minoxidil). No active scalp infection. CBC and platelet count reviewed.",
        "objective":   "Hair density and distribution assessed. Norwood/Ludwig scale graded. Scalp condition examined — no active seborrheic dermatitis or psoriasis.",
        "assessment":  "Androgenetic alopecia suitable for PRP hair restoration treatment.",
        "plan":        "Blood drawn (volume documented). Centrifuged per protocol. PRP prepared (platelet count documented). Scalp anaesthetic applied. PRP injected into scalp using mesotherapy / microneedling technique. Post-procedure scalp massage. Patient advised: no wash for 24h, avoid harsh chemicals for 48h. Series of 3-4 sessions recommended monthly. Review at 3 months.",
        "follow_up_days": 90,
    },
    {
        "code":        "GFC-HAIR",
        "name":        "GFC — Growth Factor Concentrate",
        "department":  "HAIR",
        "subjective":  "Patient presents for GFC hair treatment. History of hair loss documented. No platelet dysfunction disorders. No NSAIDs for 5 days prior.",
        "objective":   "Scalp and hair density assessed. No active scalp infections.",
        "assessment":  "Hair thinning amenable to GFC (Growth Factor Concentrate) therapy.",
        "plan":        "Blood collected using GFC kit. Processed per protocol. Growth factor concentrate injected into scalp. Post-procedure care as per protocol. Review in 4 weeks.",
        "follow_up_days": 28,
    },

    # ── DENTAL ────────────────────────────────────────────────────────────────
    {
        "code":        "DENTAL-CONSULT",
        "name":        "Dental Consultation",
        "department":  "DENTAL",
        "subjective":  "Patient presents for dental consultation. Chief complaint documented. Pain history (onset, duration, intensity, character, aggravating/relieving factors) noted. Medical history reviewed.",
        "objective":   "Extra-oral examination: no lymphadenopathy, TMJ assessment. Intra-oral: soft tissues, periodontal assessment, dental charting completed. Relevant radiographs reviewed.",
        "assessment":  "Dental findings documented in treatment plan.",
        "plan":        "Treatment plan discussed with patient. Consent obtained. Appointment scheduled for treatment.",
        "follow_up_days": 7,
    },
    {
        "code":        "DENTAL-SCALING",
        "name":        "Scaling & Polishing",
        "department":  "DENTAL",
        "subjective":  "Patient presents for routine scaling and polishing. Last scaling documented. No known bleeding disorders.",
        "objective":   "Plaque and calculus deposits assessed (light/moderate/heavy). Probing depths recorded. Bleeding on probing noted.",
        "assessment":  "Gingivitis / early periodontitis. Suitable for supragingival/subgingival scaling.",
        "plan":        "Ultrasonic and hand scaling performed. Polishing completed. Oral hygiene instructions given. Advised twice-daily brushing, interdental cleaning. Review in 6 months.",
        "follow_up_days": 180,
    },
]

# Quick lookup by code
TEMPLATE_BY_CODE: dict[str, ProcedureTemplate] = {t["code"]: t for t in TEMPLATES}
