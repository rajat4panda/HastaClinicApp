"""Unit tests for app.services.category_matcher (S15.8-02)."""
from __future__ import annotations

import pytest

from app.services.category_matcher import (
    DEFAULT_CATEGORIES,
    is_default_category_name,
    match_categories_bulk,
    match_category,
)


# ─── DEFAULT_CATEGORIES ────────────────────────────────────────────────────


def test_seven_default_categories():
    """v1 ships exactly 7 default categories."""
    assert len(DEFAULT_CATEGORIES) == 7


def test_default_categories_are_unique():
    names = [n for (n, _) in DEFAULT_CATEGORIES]
    assert len(names) == len(set(names))


def test_default_category_names_match_what_keyword_table_emits():
    """Every category emitted by _KEYWORDS must exist in DEFAULT_CATEGORIES.
    If someone adds a keyword that maps to a category we don't seed,
    the auto-match would assign to nothing — silent loss of data."""
    from app.services.category_matcher import _KEYWORDS
    emitted = {cat for (_, cat) in _KEYWORDS}
    seeded  = {name for (name, _) in DEFAULT_CATEGORIES}
    missing = emitted - seeded
    assert not missing, f"keywords emit categories not in defaults: {missing}"


# ─── is_default_category_name ──────────────────────────────────────────────


def test_default_name_recognised_case_insensitively():
    assert is_default_category_name("Laser") is True
    assert is_default_category_name("laser") is True
    assert is_default_category_name("LASER") is True
    assert is_default_category_name("  laser  ") is True


def test_non_default_name_rejected():
    assert is_default_category_name("Custom Treatment") is False
    assert is_default_category_name("") is False


# ─── match_category — Laser ─────────────────────────────────────────────────


@pytest.mark.parametrize("name", [
    "Laser Hair Removal",
    "LASER hair removal",
    "Diode Laser Treatment",
    "ND:YAG laser",
    "ND-YAG underarm",
    "Full Body LHR",
    "IPL Photofacial",
    "CO2 Laser Resurfacing",
    "underarm laser",
    "Bikini hair removal",
])
def test_match_laser(name):
    res = match_category(name, None)
    assert res.category_name == "Laser", f"{name!r} → {res.category_name}"


# ─── match_category — Facial ────────────────────────────────────────────────


@pytest.mark.parametrize("name", [
    "HydraFacial Signature",
    "Microdermabrasion",
    "Chemical Peel",
    "Glow Facial Premium",
    "Medi-Facial Brightening",
    "Skin Polish Plus",
    "Brightening Treatment",
    "Anti-Aging Facial",
])
def test_match_facial(name):
    res = match_category(name, None)
    assert res.category_name == "Facial", f"{name!r} → {res.category_name}"


# ─── match_category — Consultation ──────────────────────────────────────────


@pytest.mark.parametrize("name", [
    "Doctor Consultation",
    "Initial Consultation",
    "Follow-up Visit",
    "Follow up review",
    "Treatment Review",
])
def test_match_consultation(name):
    res = match_category(name, None)
    assert res.category_name == "Consultation", f"{name!r} → {res.category_name}"


# ─── match_category — Injectable ────────────────────────────────────────────


@pytest.mark.parametrize("name", [
    "Botox 50 units",
    "Dermal Filler — Lips",
    "Lip Filler",
    "Mesotherapy Scalp",
    "Hyaluronic Acid Injection",
    "HA Injection — Cheeks",
])
def test_match_injectable(name):
    res = match_category(name, None)
    assert res.category_name == "Injectable", f"{name!r} → {res.category_name}"


# ─── match_category — Hair (transplant / restoration) ───────────────────────


@pytest.mark.parametrize("name", [
    "FUE Hair Transplant",
    "Scalp PRP Therapy",
    "Hair Restoration Package",
    "PRP Hair Treatment",
    "Scalp Treatment",
])
def test_match_hair_restoration(name):
    res = match_category(name, None)
    assert res.category_name == "Hair", f"{name!r} → {res.category_name}"


def test_laser_hair_removal_is_laser_not_hair():
    """The keyword priority must put 'laser hair' before 'hair transplant' /
    'prp hair' so that 'Laser Hair Removal' lands in Laser."""
    res = match_category("Laser Hair Removal Underarm", None)
    assert res.category_name == "Laser"


# ─── match_category — Retail ────────────────────────────────────────────────


@pytest.mark.parametrize("name", [
    "Vitamin C Serum",
    "SPF 50 Sunscreen",
    "Take-home Moisturiser",
    "Repair Cream",
    "Hydrating Lotion",
    "Anti-Dandruff Shampoo",
])
def test_match_retail(name):
    res = match_category(name, None)
    assert res.category_name == "Retail", f"{name!r} → {res.category_name}"


# ─── No-match path ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", [
    "Custom Treatment",
    "Spa Package XYZ",
    "Special Procedure",
    "",
    None,
])
def test_unknown_returns_no_match(name):
    res = match_category(name, None)
    assert res.category_name is None
    assert res.matched_on is None


# ─── Code-fallback path ─────────────────────────────────────────────────────


def test_code_fallback_when_name_has_no_signal():
    """Name has no keyword, code does. Code is checked after name."""
    res = match_category("Custom Treatment XYZ", "lhr-underarm-001")
    assert res.category_name == "Laser"
    assert res.matched_on == "lhr"


def test_name_match_wins_over_code():
    """If both name and code have keywords, name wins (more reliable)."""
    res = match_category("Botox Treatment", "facial-001")
    assert res.category_name == "Injectable"


# ─── matched_on returned ────────────────────────────────────────────────────


def test_matched_on_returns_token():
    res = match_category("Laser Hair Removal", None)
    assert res.matched_on == "laser hair"


# ─── Bulk interface ─────────────────────────────────────────────────────────


def test_bulk_match_returns_same_order():
    pairs = [
        ("Laser Hair Removal", None),
        ("HydraFacial",        None),
        ("Custom Service",     None),
    ]
    results = match_categories_bulk(pairs)
    assert len(results) == 3
    assert results[0].category_name == "Laser"
    assert results[1].category_name == "Facial"
    assert results[2].category_name is None


# ─── Edge cases ─────────────────────────────────────────────────────────────


def test_whitespace_only_input():
    res = match_category("   ", "")
    assert res.category_name is None


def test_case_normalisation():
    """Token matching is case-insensitive."""
    res = match_category("LASER HAIR REMOVAL", None)
    assert res.category_name == "Laser"
