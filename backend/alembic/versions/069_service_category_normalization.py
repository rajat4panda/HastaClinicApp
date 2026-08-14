"""069 — Service category normalization (S15.8-01)

Revision ID: 069_service_category_normalization
Revises:     068_recommendation_engine

What this migration ships
-------------------------
A unique constraint on ``service_categories(branch_id, name)``,
a default-category seed for branches without any categories, and an
auto-match pass that assigns ``services.category_id`` for services
that don't already have one.

Operational behaviour
---------------------
For every active branch:
  1. If the branch has ZERO ``service_categories`` rows, seed seven
     defaults: Laser, Facial, Consultation, Injectable, Hair, Retail,
     Other.
  2. For every service in the branch with NULL ``category_id``:
       - Run the pure ``category_matcher.match_category(name, code)``.
       - If it returns a category name, look up the row by name within
         the branch and set ``services.category_id``.
       - If no match (or branch lacks the matched seed category),
         leave NULL — these surface in the "Uncategorized" filter on
         the admin page.

Idempotency
-----------
  • Seed insertion checks per-branch count first. If a branch already
    has categories (clinic added their own via the existing admin
    page), nothing is seeded.
  • Auto-match only touches NULL category_id rows. If a service is
    already categorized (manually or by a prior run), it's left alone.
  • Unique constraint is created with IF NOT EXISTS for re-runs.

Why a unique constraint
-----------------------
Without ``UNIQUE(branch_id, name)``, the seed step would happily insert
"Laser" twice if a previous half-run left an inconsistent state. The
constraint makes the seed safe to re-run and prevents the admin UI
from creating duplicate category names by accident.

What this migration deliberately does NOT do
--------------------------------------------
  • No backfill of the category-name string into legacy CommissionEvent
    rows. ``commission_events.service_category`` was set at accrual
    time using the old prefix sniffer; rewriting historical data would
    change accounting. New events use the new path.
  • No hierarchical categories. Single category per service, flat.
  • No tag-style many-to-many. ``services.category_id`` is a single FK.
  • No automatic re-categorization when a service name changes. If the
    clinic edits a service name post-migration, the existing
    ``category_id`` sticks; they can update manually if needed.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision      = "069_service_category_normalization"
down_revision = "068_recommendation_engine"
branch_labels = None
depends_on    = None


# ─── Default category seed ────────────────────────────────────────────────

# Mirrors app/services/category_matcher.py DEFAULT_CATEGORIES.
# Duplicated here so the migration is self-contained and doesn't depend
# on import paths of the running app.
_DEFAULT_CATEGORIES: list[tuple[str, str]] = [
    ("Laser",        "Laser treatments — hair removal, skin resurfacing, etc."),
    ("Facial",       "Facials, skin treatments, glow / brightening services"),
    ("Consultation", "New patient consults, follow-ups, doctor reviews"),
    ("Injectable",   "Botox, fillers, mesotherapy, PRP-by-injection"),
    ("Hair",         "Hair transplants, scalp PRP, hair restoration"),
    ("Retail",       "Take-home products, serums, sunscreens"),
    ("Other",        "Anything not covered by the categories above"),
]


# ─── Auto-match keyword table ─────────────────────────────────────────────

# Same list as app/services/category_matcher.py _KEYWORDS. Duplicated
# for migration self-containment. If you edit one, edit the other.
_KEYWORDS: list[tuple[str, str]] = [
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
    ("consultation",      "Consultation"),
    ("consult",           "Consultation"),
    ("follow-up",         "Consultation"),
    ("follow up",         "Consultation"),
    ("review",            "Consultation"),
    ("botox",             "Injectable"),
    ("dermal filler",     "Injectable"),
    ("filler",            "Injectable"),
    ("mesotherapy",       "Injectable"),
    ("meso ",             "Injectable"),
    ("hyaluronic",        "Injectable"),
    ("ha injection",      "Injectable"),
    ("injectable",        "Injectable"),
    ("injection",         "Injectable"),
    ("hair transplant",   "Hair"),
    ("fue hair",          "Hair"),
    ("scalp prp",         "Hair"),
    ("scalp treatment",   "Hair"),
    ("hair restoration",  "Hair"),
    ("hair pack",         "Hair"),
    ("prp hair",          "Hair"),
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


def _match(name: str | None, code: str | None) -> str | None:
    n = (name or "").lower().strip()
    c = (code or "").lower().strip()
    for token, cat in _KEYWORDS:
        if token in n:
            return cat
    for token, cat in _KEYWORDS:
        if token in c:
            return cat
    return None


# ─── Migration steps ──────────────────────────────────────────────────────


def upgrade() -> None:
    # 1. Unique constraint on (branch_id, name) — case-sensitive but the
    #    admin UI normalises before insert, so duplicates from typo are
    #    avoided. We allow per-branch identical names across different
    #    branches (clinics have their own taxonomies).
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_service_category_per_branch_name
        ON service_categories (branch_id, name)
        """
    )

    conn = op.get_bind()

    # 2. Find every active branch
    branches = conn.execute(sa.text(
        "SELECT id FROM branches WHERE is_active = true"
    )).fetchall()

    for (branch_id,) in branches:
        # 2a. Seed defaults only if the branch has zero categories
        n_cats = conn.execute(sa.text(
            "SELECT COUNT(*) FROM service_categories WHERE branch_id = :bid"
        ), {"bid": branch_id}).scalar()

        if n_cats == 0:
            for idx, (cat_name, cat_desc) in enumerate(_DEFAULT_CATEGORIES):
                conn.execute(sa.text(
                    """
                    INSERT INTO service_categories
                        (id, branch_id, name, description, sort_order,
                         is_active, created_at, updated_at)
                    VALUES
                        (gen_random_uuid(), :bid, :name, :desc, :sort,
                         true, now(), now())
                    """
                ), {
                    "bid":  branch_id,
                    "name": cat_name,
                    "desc": cat_desc,
                    "sort": idx,
                })

        # 2b. Build a name → id map for the branch (whatever categories
        # exist now — could be clinic-customised, could be the seed)
        cat_rows = conn.execute(sa.text(
            "SELECT id, name FROM service_categories WHERE branch_id = :bid"
        ), {"bid": branch_id}).fetchall()
        name_to_id: dict[str, str] = {row[1]: row[0] for row in cat_rows}
        lname_to_id: dict[str, str] = {row[1].lower(): row[0] for row in cat_rows}

        # 2c. Auto-match every NULL-category service in this branch
        svc_rows = conn.execute(sa.text(
            """
            SELECT s.id, s.name
            FROM services s
            WHERE s.branch_id = :bid AND s.category_id IS NULL
            """
        ), {"bid": branch_id}).fetchall()

        # Services don't have a `code` column directly in the current
        # schema (the catalogue uses `name` and a free-form description).
        # If a future migration adds `code`, just include it in the SELECT
        # above and pass to _match here.
        for svc_id, svc_name in svc_rows:
            matched_name = _match(svc_name, None)
            if matched_name is None:
                continue
            # Look up the category id. Try exact case-sensitive first;
            # fall back to case-insensitive in case the clinic renamed
            # "Laser" → "laser" or similar.
            cat_id = name_to_id.get(matched_name) \
                  or lname_to_id.get(matched_name.lower())
            if cat_id is None:
                # Match resolved to a name that doesn't exist in this
                # branch's catalogue (clinic uses different names).
                # Leave service uncategorised.
                continue
            conn.execute(sa.text(
                "UPDATE services SET category_id = :cid WHERE id = :sid"
            ), {"cid": cat_id, "sid": svc_id})


def downgrade() -> None:
    # The unique constraint is the only structural change. We don't
    # un-seed the categories or un-assign category_id values — those
    # are data that the clinic now relies on. Removing them on
    # downgrade would lose information.
    op.execute("DROP INDEX IF EXISTS uq_service_category_per_branch_name")
