"""
Service category matcher — pure functions (S15.8).

Given a service's name and code, return a best-guess category name from
a small set of well-known buckets. Used by:

  1. The migration 069 auto-match step (assigns category_id to existing
     services with NULL category_id).
  2. The legacy commission rule shim, when no service_id is present
     on an invoice_item (e.g. ad-hoc POS lines).

Why pure / why heuristics
-------------------------
A clinic catalogue is messy. Even within one clinic, the same treatment
might be coded as "lhr_underarm", "laser-uar", or just "Underarm Laser".
A heuristic matcher with a strong, well-tested keyword set catches
~70-80% of the obvious cases. The remaining 20-30% show up in the
"uncategorized" filter on the Services page and a human assigns them
in 30 seconds each.

The match function is pure: no DB, no imports from app.services.* — so
the migration can call it safely without bootstrapping the app, and
unit tests run in milliseconds.

Default category names
----------------------
The seed list shipped with the migration:

    Laser, Facial, Consultation, Injectable, Hair, Retail, Other

Auto-match rules go in priority order — first match wins. "Other" is
NEVER auto-matched; it's a deliberate human choice (or, in practice,
a leave-alone fallback when nothing else fits).
"""
from __future__ import annotations

from dataclasses import dataclass


DEFAULT_CATEGORIES: list[tuple[str, str]] = [
    # (name, description)
    ("Laser",        "Laser treatments — hair removal, skin resurfacing, etc."),
    ("Facial",       "Facials, skin treatments, glow / brightening services"),
    ("Consultation", "New patient consults, follow-ups, doctor reviews"),
    ("Injectable",   "Botox, fillers, mesotherapy, PRP-by-injection"),
    ("Hair",         "Hair transplants, scalp PRP, hair restoration"),
    ("Retail",       "Take-home products, serums, sunscreens"),
    ("Other",        "Anything not covered by the categories above"),
]


@dataclass(frozen=True)
class MatchResult:
    """Result of a single match attempt."""
    category_name: str | None
    """The matched category name, or None if no match."""
    matched_on:    str | None
    """The token that triggered the match, useful for debugging."""


# Priority-ordered keyword → category map.
# More specific (longer or rarer) tokens first to avoid false positives:
# e.g. "consultation" comes before "consult" because "consult" inside
# "non-consultation" would otherwise mis-match.
_KEYWORDS: list[tuple[str, str]] = [
    # Laser
    ("laser hair",        "Laser"),
    ("hair removal",      "Laser"),
    ("lhr",               "Laser"),
    ("diode",             "Laser"),
    ("nd:yag",            "Laser"),
    ("nd-yag",            "Laser"),
    ("yag",               "Laser"),
    ("co2 laser",         "Laser"),
    ("ipl",               "Laser"),
    ("laser",             "Laser"),

    # Facial
    ("hydrafacial",       "Facial"),
    ("microdermabrasion", "Facial"),
    ("dermabrasion",      "Facial"),
    ("chemical peel",     "Facial"),
    ("glow facial",       "Facial"),
    ("oxygeneo",          "Facial"),
    ("medi facial",       "Facial"),
    ("medi-facial",       "Facial"),
    ("facial",            "Facial"),
    ("skin polish",       "Facial"),
    ("skin glow",         "Facial"),
    ("brightening",       "Facial"),

    # Consultation (must precede generic skin-care terms)
    ("consultation",      "Consultation"),
    ("consult",           "Consultation"),
    ("follow-up",         "Consultation"),
    ("follow up",         "Consultation"),
    ("review",            "Consultation"),

    # Injectable
    ("botox",             "Injectable"),
    ("dermal filler",     "Injectable"),
    ("filler",            "Injectable"),
    ("mesotherapy",       "Injectable"),
    ("meso ",             "Injectable"),    # trailing space avoids "mesothelioma" etc.
    ("hyaluronic",        "Injectable"),
    ("ha injection",      "Injectable"),
    ("injectable",        "Injectable"),
    ("injection",         "Injectable"),

    # Hair (covers hair restoration, NOT hair removal — that's Laser)
    ("hair transplant",   "Hair"),
    ("fue hair",          "Hair"),
    ("scalp prp",         "Hair"),
    ("scalp treatment",   "Hair"),
    ("hair restoration",  "Hair"),
    ("hair pack",         "Hair"),
    ("prp hair",          "Hair"),

    # Retail
    ("retail",            "Retail"),
    ("product",           "Retail"),
    ("serum",             "Retail"),
    ("sunscreen",         "Retail"),
    ("moisturiser",       "Retail"),
    ("moisturizer",       "Retail"),
    ("cream",             "Retail"),
    ("lotion",            "Retail"),
    ("shampoo",           "Retail"),
    ("conditioner",       "Retail"),
]


def match_category(
    name: str | None,
    code: str | None = None,
) -> MatchResult:
    """Best-effort category match for one service.

    Returns ``MatchResult(None, None)`` when no keyword matches. The
    caller (migration or shim) decides whether to assign "Other" or
    leave NULL.

    Matching is case-insensitive. The ``name`` field carries more
    signal than ``code`` for most clinics, so it's checked first. If
    name yields nothing, code is checked as a fallback.

    Order matters in the keyword list — first match wins, so more
    specific tokens are listed first. See module docstring.
    """
    n = (name or "").lower().strip()
    c = (code or "").lower().strip()

    # Prefer name-driven matches; they're more reliable across clinics.
    for token, cat in _KEYWORDS:
        if token in n:
            return MatchResult(category_name=cat, matched_on=token)

    for token, cat in _KEYWORDS:
        if token in c:
            return MatchResult(category_name=cat, matched_on=token)

    return MatchResult(category_name=None, matched_on=None)


def match_categories_bulk(
    services: list[tuple[str | None, str | None]],
) -> list[MatchResult]:
    """Batch interface — used by the migration to score every service
    in one pass. Pure; identical behaviour to calling match_category
    in a loop, just nicer to test as a unit."""
    return [match_category(name, code) for (name, code) in services]


def is_default_category_name(name: str) -> bool:
    """True if the given name matches one of the seed categories.

    Used by the migration to decide whether to seed missing defaults
    without trampling clinic-customised names. Case-insensitive."""
    target = name.strip().lower()
    return any(target == n.lower() for (n, _) in DEFAULT_CATEGORIES)
