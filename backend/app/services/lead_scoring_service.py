"""
Lead scoring v1 — S12-01.

Rule-based, explainable scoring across four categories. Each category
contributes 0–25 points; the total is clamped to [0, 100] after
penalties. The result is a denormalised integer column + a JSONB list
of factor explanations the UI shows alongside the number.

Why rule-based and not a model
------------------------------
1. **Explainability is the feature.** A clinic that sees "lead Priya:
   score 87 — referral +25, booked consult within 24h +18, premium
   service interest +20, contacted within 1h +10" trusts the number
   and acts on it. A black-box ML score that says "0.83" gets ignored.
2. **Zero infrastructure.** No training, no feature store, no model
   registry. Ships today.
3. **The same API surface works for a model later.** When 12+ months
   of WON/LOST data exists, we can swap the engine for a gradient-boost
   classifier and keep the (score, score_factors) contract identical —
   factors become SHAP values, the UI doesn't change.

Why scoring is pure
-------------------
``compute_score`` takes a Lead and its activities (already loaded) and
returns a ``ScoreResult`` struct. No DB writes, no event publishes.
The caller decides what to persist. Two payoff:

- Unit tests run in microseconds with ``SimpleNamespace`` fixtures.
- The nightly recency-decay sweep can dry-run on a batch without
  touching the database, useful for "what would the score be if we
  changed the recency weight?" experiments.

Bucket transitions publish events; mutations of the score column alone
do not. We only care about the moment a lead *heats up* — going from
WARM to HOT triggers an SDR alert via the rule engine, the same way
PACKAGE_80_USED triggers an upsell.

Why upward-only bucket events
-----------------------------
Going COLD → WARM → HOT → VERY_HOT is news. Going HOT → WARM is also
news (lead is going stale), but we don't want a noisy "your lead got
colder" message stream. Bucket-down transitions are visible in the UI
through the score itself; only upward transitions publish events.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.lead import Lead, LeadActivity, LeadActivityType, LeadStage
from app.events import EventName, publish_event

logger = logging.getLogger(__name__)


# ─── Bucket thresholds ─────────────────────────────────────────────────────
# Constants rather than DB rows for the same reason as S11's clinical
# thresholds: changing them is a code review, not a setting screen.

HOT_THRESHOLD      = 61   # score >= 61 → HOT
VERY_HOT_THRESHOLD = 81   # score >= 81 → VERY_HOT
WARM_THRESHOLD     = 31   # score >= 31 → WARM
# Below 31: COLD


# ─── Default weights ───────────────────────────────────────────────────────
# Each category caps at 25, total max 100 before penalties.

# Per-category caps
CAT_RECENCY_MAX    = 25
CAT_SOURCE_MAX     = 25
CAT_ENGAGEMENT_MAX = 25
CAT_INTEREST_MAX   = 25
SCORE_MAX          = 100
SCORE_MIN          = 0

# Source-quality weights. The weight is the points earned for that source.
# Anything not in this dict scores SOURCE_DEFAULT.
SOURCE_WEIGHTS: dict[str, int] = {
    "referral":      25,   # word-of-mouth converts best by a wide margin
    "customer_app":  22,   # existing customer signal
    "whatsapp_dm":   20,
    "instagram_dm":  20,
    "meta_ad":       18,
    "google_ad":     18,
    "walk_in":       15,
    "phone_call":    15,
    "event":         12,
    "unknown":        5,
}
SOURCE_DEFAULT = 10   # for sources we haven't categorised

# Hints that a campaign / UTM signals premium intent (case-insensitive
# substring match against utm_campaign and utm_content). 0 or 5 points.
PREMIUM_UTM_KEYWORDS = (
    "premium", "luxury", "bridal", "wedding", "consultation",
    "elite", "vip",
)

# Engagement
ENG_FAST_RESPONSE_MIN     = 10    # first contact within 1h
ENG_QUALIFIED_BONUS       = 5     # has stage progressed past CONTACTED?
ENG_CONTACT_PER_TOUCH     = 5
ENG_CONTACT_TOUCH_CAP     = 15    # diminishing returns past 3 touches
ENG_HAS_NOTE              = 5     # qualitative interaction logged

# Interest
INT_HAS_SERVICES          = 10
INT_NOTES_NONEMPTY        = 5
INT_PREMIUM_UTM           = 5
INT_INTERESTED_COUNT_3P   = 5     # 3+ interested services = serious

# Penalties (subtracted from total post-clamp; floor remains 0)
PEN_NO_ACTIVITY_30D       = 15
PEN_STUCK_NEW_7D          = 10
PEN_CLOSED_ZERO           = True  # WON / LOST → score 0 (clear from list)


# ─── Result struct ─────────────────────────────────────────────────────────


class ScoreFactor:
    """One line of explanation in the score breakdown."""
    __slots__ = ("category", "factor", "points")

    def __init__(self, category: str, factor: str, points: int) -> None:
        self.category = category
        self.factor   = factor
        self.points   = points

    def as_dict(self) -> dict[str, Any]:
        return {"category": self.category, "factor": self.factor, "points": self.points}


class ScoreResult:
    """Outcome of a scoring pass."""
    __slots__ = ("score", "bucket", "factors")

    def __init__(self, score: int, bucket: str, factors: list[ScoreFactor]) -> None:
        self.score   = score
        self.bucket  = bucket
        self.factors = factors

    @property
    def factors_jsonb(self) -> list[dict[str, Any]]:
        return [f.as_dict() for f in self.factors]


# ─── Pure scoring ──────────────────────────────────────────────────────────


def _bucket_for(score: int) -> str:
    if score >= VERY_HOT_THRESHOLD: return "VERY_HOT"
    if score >= HOT_THRESHOLD:      return "HOT"
    if score >= WARM_THRESHOLD:     return "WARM"
    return "COLD"


def _capped(value: int, cap: int) -> int:
    return max(0, min(value, cap))


def _add_capped_factor(
    factors: list,
    *,
    category: str,
    factor:   str,
    points:   int,
    running:  int,
    cap:      int,
) -> int:
    """Append a factor only up to whatever room is left in ``cap``.

    Returns the new running total. If the category is already capped,
    no factor is appended (we don't show factors that didn't actually
    contribute — the explainability has to match the math).
    """
    if running >= cap or points <= 0:
        return running
    room   = cap - running
    actual = min(points, room)
    factors.append(ScoreFactor(category, factor, actual))
    return running + actual


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hours_since(ts: Optional[datetime], now: datetime) -> Optional[float]:
    if ts is None:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return (now - ts).total_seconds() / 3600.0


def compute_score(
    lead,                                  # Lead-shaped: stage, source, created_at, ...
    activities: list,                      # LeadActivity-shaped, newest first or any
    *,
    now: Optional[datetime] = None,
) -> ScoreResult:
    """Pure scoring entrypoint.

    ``lead`` and ``activities`` need only have the attributes referenced
    below — no SQLAlchemy session required. ``activities`` may be empty.
    """
    now = now or _now()
    factors: list[ScoreFactor] = []

    # ── Closed stages override everything ────────────────────────────────
    # WON / LOST leads should not appear in "hot lead" lists. Score them
    # to 0 with a single explanatory factor.
    stage = lead.stage.value if hasattr(lead.stage, "value") else lead.stage
    if PEN_CLOSED_ZERO and stage in ("WON", "LOST"):
        factors.append(ScoreFactor("override", f"stage_{stage.lower()}", 0))
        return ScoreResult(0, "COLD", factors)

    # ── 1. RECENCY (max 25) ──────────────────────────────────────────────
    recency_points = 0
    created = lead.created_at
    age_hours = _hours_since(created, now)

    if age_hours is not None:
        if age_hours <= 1:
            recency_points = 25
            factors.append(ScoreFactor("recency", "created_within_1h", 25))
        elif age_hours <= 24:
            recency_points = 18
            factors.append(ScoreFactor("recency", "created_within_24h", 18))
        elif age_hours <= 24 * 7:
            recency_points = 10
            factors.append(ScoreFactor("recency", "created_within_7d", 10))
        elif age_hours <= 24 * 30:
            recency_points = 5
            factors.append(ScoreFactor("recency", "created_within_30d", 5))

    # Override: any activity in the last 7 days bumps recency to at
    # least 15 — "this lead is being worked".
    if activities:
        latest_activity = max(activities, key=lambda a: a.occurred_at)
        act_age = _hours_since(latest_activity.occurred_at, now)
        if act_age is not None and act_age <= 24 * 7 and recency_points < 15:
            delta = 15 - recency_points
            recency_points = 15
            factors.append(ScoreFactor("recency", "active_within_7d", delta))

    recency_points = _capped(recency_points, CAT_RECENCY_MAX)

    # ── 2. SOURCE (max 25) ───────────────────────────────────────────────
    source_key = (lead.source or "unknown").strip().lower()
    source_points = SOURCE_WEIGHTS.get(source_key, SOURCE_DEFAULT)
    source_points = _capped(source_points, CAT_SOURCE_MAX)
    if source_points > 0:
        factors.append(
            ScoreFactor("source", f"source_{source_key}", source_points)
        )

    # ── 3. ENGAGEMENT (max 25) ───────────────────────────────────────────
    engagement_points = 0

    # First contact response time
    first_contact = getattr(lead, "first_contacted_at", None)
    if first_contact and created:
        if created.tzinfo is None:
            created_aw = created.replace(tzinfo=timezone.utc)
        else:
            created_aw = created
        if first_contact.tzinfo is None:
            fc_aw = first_contact.replace(tzinfo=timezone.utc)
        else:
            fc_aw = first_contact
        lag_h = (fc_aw - created_aw).total_seconds() / 3600.0
        if 0 <= lag_h <= 1:
            engagement_points = _add_capped_factor(
                factors,
                category="engagement", factor="first_contact_within_1h",
                points=ENG_FAST_RESPONSE_MIN,
                running=engagement_points, cap=CAT_ENGAGEMENT_MAX,
            )

    # Stage progression — beyond NEW means staff has done something.
    if stage in ("QUALIFIED", "CONSULTED"):
        engagement_points = _add_capped_factor(
            factors,
            category="engagement", factor=f"reached_{stage.lower()}",
            points=ENG_QUALIFIED_BONUS,
            running=engagement_points, cap=CAT_ENGAGEMENT_MAX,
        )

    # Recent contact touches (last 14 days, CONTACTED type)
    cutoff = now - timedelta(days=14)
    touches = [
        a for a in activities
        if (a.activity_type.value if hasattr(a.activity_type, "value") else a.activity_type) == "CONTACTED"
           and a.occurred_at >= (cutoff if a.occurred_at.tzinfo else cutoff.replace(tzinfo=None))
    ]
    if touches:
        # Diminishing returns: 5 / 10 / 15 caps out at category-internal max.
        touch_pts = _capped(len(touches) * ENG_CONTACT_PER_TOUCH, ENG_CONTACT_TOUCH_CAP)
        engagement_points = _add_capped_factor(
            factors,
            category="engagement",
            factor=f"contacted_{min(len(touches), 3)}x_in_14d",
            points=touch_pts,
            running=engagement_points, cap=CAT_ENGAGEMENT_MAX,
        )

    # Has substantive note?
    has_note = any(
        ((a.activity_type.value if hasattr(a.activity_type, "value") else a.activity_type) == "NOTE"
         and (a.summary or "").strip())
        for a in activities
    )
    if has_note:
        engagement_points = _add_capped_factor(
            factors,
            category="engagement", factor="note_logged",
            points=ENG_HAS_NOTE,
            running=engagement_points, cap=CAT_ENGAGEMENT_MAX,
        )

    # Already capped through the helper; the assignment is just for the
    # subtotal below.
    engagement_points = _capped(engagement_points, CAT_ENGAGEMENT_MAX)

    # ── 4. INTEREST (max 25) ─────────────────────────────────────────────
    interest_points = 0

    interested_services = (lead.interested_service_ids or "").strip()
    if interested_services:
        # interested_service_ids is comma-separated UUID string (per S4 model)
        n_services = sum(1 for s in interested_services.split(",") if s.strip())
        if n_services >= 1:
            interest_points = _add_capped_factor(
                factors,
                category="interest", factor="has_service_interest",
                points=INT_HAS_SERVICES,
                running=interest_points, cap=CAT_INTEREST_MAX,
            )
        if n_services >= 3:
            interest_points = _add_capped_factor(
                factors,
                category="interest", factor="3plus_services_interested",
                points=INT_INTERESTED_COUNT_3P,
                running=interest_points, cap=CAT_INTEREST_MAX,
            )

    # Free-text notes are a qualitative signal of seriousness
    if (lead.notes or "").strip():
        interest_points = _add_capped_factor(
            factors,
            category="interest", factor="notes_provided",
            points=INT_NOTES_NONEMPTY,
            running=interest_points, cap=CAT_INTEREST_MAX,
        )

    # Premium-intent UTM hint
    utm_blob = " ".join(filter(None, [
        (lead.utm_campaign or "").lower(),
        (lead.utm_content or "").lower(),
    ]))
    if any(kw in utm_blob for kw in PREMIUM_UTM_KEYWORDS):
        interest_points = _add_capped_factor(
            factors,
            category="interest", factor="premium_utm_signal",
            points=INT_PREMIUM_UTM,
            running=interest_points, cap=CAT_INTEREST_MAX,
        )

    interest_points = _capped(interest_points, CAT_INTEREST_MAX)

    # ── Subtotal ─────────────────────────────────────────────────────────
    raw = recency_points + source_points + engagement_points + interest_points
    raw = _capped(raw, SCORE_MAX)

    # ── Penalties (post-clamp) ───────────────────────────────────────────
    # No activity for 30+ days on a non-NEW lead → going stale.
    if activities:
        latest = max(activities, key=lambda a: a.occurred_at)
        lat_age_d = ((now - (latest.occurred_at if latest.occurred_at.tzinfo
                              else latest.occurred_at.replace(tzinfo=timezone.utc)))
                     .total_seconds() / 86400.0)
        if lat_age_d > 30 and stage != "NEW":
            raw -= PEN_NO_ACTIVITY_30D
            factors.append(ScoreFactor("penalty", "no_activity_30d",
                                       -PEN_NO_ACTIVITY_30D))

    # Stuck-in-NEW penalty
    if stage == "NEW" and age_hours is not None and age_hours > 24 * 7:
        raw -= PEN_STUCK_NEW_7D
        factors.append(ScoreFactor("penalty", "stuck_in_new_7d",
                                   -PEN_STUCK_NEW_7D))

    # Final floor at 0
    final = max(SCORE_MIN, raw)

    return ScoreResult(final, _bucket_for(final), factors)


# ─── Service (DB-aware wrapper) ────────────────────────────────────────────


class LeadScoringService:
    """Persistence-aware orchestration around ``compute_score``.

    The pure function above is the brain; this class is the plumbing.
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def recompute(
        self,
        lead: Lead,
        *,
        publish_bucket_event: bool = True,
    ) -> ScoreResult:
        """Recompute and persist. Returns the new ScoreResult.

        If the bucket increased (e.g. WARM → HOT), publishes
        ``LEAD_SCORE_BUCKET_CROSSED`` so the automation engine can
        alert the SDR. Downward transitions are silent by design.

        The caller is responsible for committing the session.
        """
        # Load activities for this lead. Eager-loaded if already
        # present (relationship "activities" is configured on Lead).
        activities = lead.activities if "activities" in lead.__dict__ else None
        if activities is None:
            stmt = select(LeadActivity).where(LeadActivity.lead_id == lead.id)
            activities = list((await self.db.execute(stmt)).scalars().all())

        prev_bucket = (
            lead.score_bucket.value
            if hasattr(lead.score_bucket, "value")
            else (lead.score_bucket or "COLD")
        )

        result = compute_score(lead, activities)

        # Persist
        lead.score            = result.score
        lead.score_bucket     = result.bucket
        lead.score_factors    = result.factors_jsonb
        lead.score_updated_at = _now()

        # Upward bucket crossing → publish event for the automation engine.
        if (publish_bucket_event
                and _bucket_rank(result.bucket) > _bucket_rank(prev_bucket)):
            await publish_event(
                self.db,
                EventName.LEAD_SCORE_BUCKET_CROSSED,
                branch_id   = lead.branch_id,
                entity_id   = lead.id,
                entity_type = "Lead",
                payload = {
                    "lead_id":     str(lead.id),
                    "branch_id":   str(lead.branch_id) if lead.branch_id else None,
                    "previous_bucket": prev_bucket,
                    "new_bucket":      result.bucket,
                    "score":           result.score,
                    "factors":         result.factors_jsonb,
                },
            )
        return result

    async def recompute_batch(
        self,
        *,
        branch_id: Optional[UUID] = None,
        limit:     int = 500,
    ) -> dict:
        """Sweep recompute. Returns counters for observability."""
        stmt = select(Lead).where(Lead.stage.not_in([LeadStage.WON, LeadStage.LOST]))
        if branch_id is not None:
            stmt = stmt.where(Lead.branch_id == branch_id)
        stmt = stmt.limit(limit)

        leads = list((await self.db.execute(stmt)).scalars().all())
        counters = {"scanned": 0, "changed": 0, "promoted": 0}
        for lead in leads:
            prev_score  = lead.score or 0
            prev_bucket = (lead.score_bucket.value
                           if hasattr(lead.score_bucket, "value")
                           else (lead.score_bucket or "COLD"))
            result = await self.recompute(lead)
            counters["scanned"] += 1
            if result.score != prev_score:
                counters["changed"] += 1
            if _bucket_rank(result.bucket) > _bucket_rank(prev_bucket):
                counters["promoted"] += 1
        return counters


_BUCKET_ORDER = ("COLD", "WARM", "HOT", "VERY_HOT")


def _bucket_rank(bucket: str | None) -> int:
    if bucket is None:
        return 0
    try:
        return _BUCKET_ORDER.index(bucket)
    except ValueError:
        return 0
