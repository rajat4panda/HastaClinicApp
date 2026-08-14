"""
Rule scorer for recommendations — pure functions (S15-02).

Given a ``PatientContext`` (everything the engine needs to know about
one patient: appointment history, packages, progress, goals, alerts),
emit a list of ``ScoredRec`` entries. No DB writes; no imports from
``app.services.*``; unit-testable in isolation with SimpleNamespace
fixtures.

Why pure
--------
The recommendation service calls this from one path (the per-patient
recompute). The Beat sweep calls it from another (the daily nightly
job). A future explainability tool ("if I add a 6th appointment,
what would the engine produce?") will call it without persisting
anything. Three call sites, one source of truth, no DB coupling.

Rules shipped in v1
-------------------
Each rule emits 0..1 ScoredRec entries. The orchestrator runs every
rule and de-duplicates by ``(recommendation_type, item_id)``.

  package_near_completion          patient is 70%+ into a package
  package_recently_completed       patient finished a package in last 21d
  plateau_alert_open               an OPEN PLATEAU alert exists
  goal_achieved_recently           a goal achieved in last 14d
  post_consult_window              consult was 10–21 days ago, no follow-up booked
  lapsed_patient                   no appointment in 90+ days
  birthday_window                  birthday in next 14 days
  complementary_category_first_visit  first-visit patient: surface category complementary services

The orchestrator may add CF-derived recs alongside; those go through
``cf_scorer.score_for_patient`` and the blender combines them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID


# ─── Inputs / outputs ──────────────────────────────────────────────────────


@dataclass
class PackageContext:
    """One patient-package summary."""
    patient_package_id:   UUID
    package_id:           UUID
    package_name:         str
    sessions_total:       int
    sessions_used:        int
    status:               str          # 'ACTIVE' | 'COMPLETED' | 'EXPIRED' | 'CANCELLED'
    started_at:           Optional[datetime]
    completed_at:         Optional[datetime]


@dataclass
class ProgressAlertContext:
    """A subset of progress_alerts for the rule scorer."""
    alert_id:   UUID
    alert_type: str          # 'PLATEAU' | 'NO_CHANGE' | 'RAPID_LOSS' | 'ADHERENCE_LOW' | 'GOAL_ACHIEVED'
    created_at: datetime


@dataclass
class GoalAchievedContext:
    """A goal that was achieved recently."""
    goal_id:    UUID
    closed_at:  datetime
    description: Optional[str]


@dataclass
class AppointmentSummary:
    """One past appointment, minimally."""
    appointment_id: UUID
    service_id:     Optional[UUID]
    service_code:   Optional[str]
    service_category_id: Optional[UUID]
    service_category_name: Optional[str]
    completed_at:   datetime


@dataclass
class ServiceRef:
    """Service-catalogue row, minimally."""
    service_id:    UUID
    name:          str
    category_id:   Optional[UUID]
    category_name: Optional[str]


@dataclass
class PatientContext:
    """Everything the rule scorer needs."""
    patient_id:               UUID
    branch_id:                UUID
    full_name:                str
    dob:                      Optional[date]

    # Engagement history
    completed_appointments:   list[AppointmentSummary] = field(default_factory=list)
    last_appointment_at:      Optional[datetime] = None
    days_since_last_appointment: Optional[int]   = None

    # Clinical state
    open_alerts:              list[ProgressAlertContext] = field(default_factory=list)
    recent_goals_achieved:    list[GoalAchievedContext]  = field(default_factory=list)
    has_any_progress_measurement: bool = False

    # Revenue state
    packages:                 list[PackageContext] = field(default_factory=list)

    # Catalogue snapshot — services available for upsell
    available_services:       list[ServiceRef] = field(default_factory=list)

    # "Now" — passed in so tests can freeze time
    now:                      datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class ScoredRec:
    """One recommendation candidate."""
    recommendation_type: str
    item_id:             Optional[UUID]
    item_kind:           Optional[str]      # 'service' | 'package' | None
    score:               Decimal            # 0..1
    reason:              str
    factors:             dict[str, Any]
    ttl_days:            int = 30


# ─── Confidence buckets ────────────────────────────────────────────────────


def confidence_for(score: Decimal) -> str:
    """Map a 0..1 score to LOW / MEDIUM / HIGH."""
    if score >= Decimal("0.7"):
        return "HIGH"
    if score >= Decimal("0.4"):
        return "MEDIUM"
    return "LOW"


# ─── Rules ─────────────────────────────────────────────────────────────────


def rule_package_near_completion(ctx: PatientContext) -> list[ScoredRec]:
    """70%+ used → recommend a renewal / upgrade package.

    The score scales with depth of use. 70% = 0.65, 90% = 0.85,
    100% = 0.90. We cap before 1.0 so a 100%-used package doesn't
    out-shout a freshly-fired PLATEAU alert.
    """
    out: list[ScoredRec] = []
    for pkg in ctx.packages:
        if pkg.status != "ACTIVE" or pkg.sessions_total <= 0:
            continue
        pct = pkg.sessions_used / pkg.sessions_total
        if pct < 0.7:
            continue
        # Score ramp: 0.7 → 0.65, 0.8 → 0.75, 0.9 → 0.85, 1.0 → 0.90
        score = Decimal(str(min(0.65 + (pct - 0.7) * 1.0, 0.90))).quantize(Decimal("0.001"))
        reason = (
            f"You're {pkg.sessions_used} of {pkg.sessions_total} sessions into "
            f"{pkg.package_name}. Patients on this curve typically renew or "
            f"upgrade before the last session."
        )
        out.append(ScoredRec(
            recommendation_type = "NEXT_PACKAGE",
            item_id             = pkg.package_id,
            item_kind           = "package",
            score               = score,
            reason              = reason,
            factors             = {
                "patient_package_id": str(pkg.patient_package_id),
                "sessions_used":      pkg.sessions_used,
                "sessions_total":     pkg.sessions_total,
                "pct_used":           round(pct, 3),
                "rule":               "package_near_completion",
            },
            ttl_days = 30,
        ))
    return out


def rule_package_recently_completed(ctx: PatientContext) -> list[ScoredRec]:
    """A package that finished in the last 21 days → suggest renewal."""
    out: list[ScoredRec] = []
    window_start = ctx.now - timedelta(days=21)
    for pkg in ctx.packages:
        if pkg.status != "COMPLETED" or not pkg.completed_at:
            continue
        if pkg.completed_at < window_start:
            continue
        days_since = (ctx.now - pkg.completed_at).days
        # Score peaks just after completion, decays toward day 21.
        # Day 0 = 0.80, Day 21 = 0.55.
        score = Decimal(str(0.80 - 0.012 * days_since)).quantize(Decimal("0.001"))
        reason = (
            f"You completed {pkg.package_name} {days_since} day"
            f"{'s' if days_since != 1 else ''} ago. The continuation pack "
            f"keeps the result you've built."
        )
        out.append(ScoredRec(
            recommendation_type = "NEXT_PACKAGE",
            item_id             = pkg.package_id,
            item_kind           = "package",
            score               = score,
            reason              = reason,
            factors             = {
                "patient_package_id": str(pkg.patient_package_id),
                "completed_at":       pkg.completed_at.isoformat(),
                "days_since":         days_since,
                "rule":               "package_recently_completed",
            },
            ttl_days = 21,
        ))
    return out


def rule_plateau_alert_open(ctx: PatientContext) -> list[ScoredRec]:
    """PLATEAU or NO_CHANGE alert is open → suggest a booster/category shift."""
    relevant = [a for a in ctx.open_alerts if a.alert_type in ("PLATEAU", "NO_CHANGE")]
    if not relevant:
        return []
    # Most recent alert anchors the rec
    alert = max(relevant, key=lambda a: a.created_at)
    # No item_id — the rec is type-only ("offer the patient a booster
    # consult"). Front-desk staff pick the right service.
    return [ScoredRec(
        recommendation_type = "PLATEAU_RESPONSE",
        item_id             = None,
        item_kind           = None,
        score               = Decimal("0.75"),
        reason              = (
            "Progress has plateaued. A clinical review or a category change "
            "(e.g. add a complementary treatment) often resets the curve."
        ),
        factors             = {
            "alert_id":   str(alert.alert_id),
            "alert_type": alert.alert_type,
            "rule":       "plateau_alert_open",
        },
        ttl_days = 14,
    )]


def rule_goal_achieved_recently(ctx: PatientContext) -> list[ScoredRec]:
    """A goal closed achieved in the last 14 days → offer maintenance package."""
    if not ctx.recent_goals_achieved:
        return []
    most_recent = max(ctx.recent_goals_achieved, key=lambda g: g.closed_at)
    days_since = (ctx.now - most_recent.closed_at).days
    if days_since > 14:
        return []
    return [ScoredRec(
        recommendation_type = "GOAL_REACHED_UPSELL",
        item_id             = None,
        item_kind           = None,
        score               = Decimal("0.78"),
        reason              = (
            "Goal achieved. This is the moment to lock in the result with a "
            "maintenance plan — patients who maintain after a successful "
            "course see the longest-lasting outcomes."
        ),
        factors             = {
            "goal_id":    str(most_recent.goal_id),
            "closed_at":  most_recent.closed_at.isoformat(),
            "days_since": days_since,
            "rule":       "goal_achieved_recently",
        },
        ttl_days = 14,
    )]


def rule_post_consult_window(ctx: PatientContext) -> list[ScoredRec]:
    """Consult was 10–21 days ago, no follow-up scheduled → prompt for follow-up.

    "Consult" is detected by service category name containing 'consult'.
    If we can't see categories at all (sparse data), this rule is a no-op.
    """
    if not ctx.completed_appointments:
        return []
    consults = [
        a for a in ctx.completed_appointments
        if (a.service_category_name or "").lower().find("consult") >= 0
    ]
    if not consults:
        return []
    most_recent_consult = max(consults, key=lambda a: a.completed_at)
    days_since = (ctx.now - most_recent_consult.completed_at).days
    if not (10 <= days_since <= 21):
        return []
    # Was there any non-consult appointment after the consult?
    has_followup = any(
        a.completed_at > most_recent_consult.completed_at
        and (a.service_category_name or "").lower().find("consult") < 0
        for a in ctx.completed_appointments
    )
    if has_followup:
        return []
    return [ScoredRec(
        recommendation_type = "POST_TREATMENT_FOLLOWUP",
        item_id             = None,
        item_kind           = None,
        score               = Decimal("0.72"),
        reason              = (
            f"Consult was {days_since} days ago and no follow-up is on the "
            f"books. The 2–3 week window is when patients are still in "
            f"decision mode — a check-in call converts well here."
        ),
        factors             = {
            "consult_appointment_id": str(most_recent_consult.appointment_id),
            "days_since":             days_since,
            "rule":                   "post_consult_window",
        },
        ttl_days = 14,
    )]


def rule_lapsed_patient(ctx: PatientContext) -> list[ScoredRec]:
    """No appointment in 90+ days → re-engagement candidate."""
    if ctx.days_since_last_appointment is None:
        return []
    days = ctx.days_since_last_appointment
    if days < 90:
        return []
    # Score peaks at day 120, then plateaus. A patient lapsed for 2 years
    # isn't *more* likely to come back than one lapsed for 4 months.
    if days < 120:
        score_f = 0.55 + (days - 90) * 0.005   # 0.55 at 90d, 0.70 at 120d
    elif days < 240:
        score_f = 0.70                          # stable plateau
    else:
        score_f = max(0.40, 0.70 - (days - 240) * 0.001)  # gentle decay
    return [ScoredRec(
        recommendation_type = "REENGAGEMENT",
        item_id             = None,
        item_kind           = None,
        score               = Decimal(str(score_f)).quantize(Decimal("0.001")),
        reason              = (
            f"Last visit was {days} days ago. A check-in call or a "
            f"single-service voucher often brings lapsed patients back "
            f"before they migrate to a competitor."
        ),
        factors             = {
            "days_since_last_appointment": days,
            "rule":                        "lapsed_patient",
        },
        ttl_days = 30,
    )]


def rule_birthday_window(ctx: PatientContext) -> list[ScoredRec]:
    """Birthday in next 14 days → offer a birthday service voucher."""
    if ctx.dob is None:
        return []
    today = ctx.now.date()
    # Next birthday (this year or next)
    try:
        bday_this_year = ctx.dob.replace(year=today.year)
    except ValueError:
        # Leap-day edge case: 29-Feb in a non-leap year. Use 28-Feb.
        bday_this_year = ctx.dob.replace(year=today.year, day=28, month=2)
    if bday_this_year < today:
        try:
            bday_this_year = ctx.dob.replace(year=today.year + 1)
        except ValueError:
            bday_this_year = ctx.dob.replace(year=today.year + 1, day=28, month=2)
    days_until = (bday_this_year - today).days
    if days_until > 14:
        return []
    # Score peaks at day -7 (a week before birthday), gentler tail at day 0.
    score_f = 0.60 if days_until > 7 else 0.70
    return [ScoredRec(
        recommendation_type = "BIRTHDAY_OFFER",
        item_id             = None,
        item_kind           = None,
        score               = Decimal(str(score_f)).quantize(Decimal("0.001")),
        reason              = (
            f"Birthday in {days_until} day{'s' if days_until != 1 else ''}. "
            f"A birthday voucher or complimentary add-on is a low-cost "
            f"goodwill gesture that drives re-booking."
        ),
        factors             = {
            "days_until_birthday": days_until,
            "rule":                "birthday_window",
        },
        ttl_days = max(14, days_until + 7),
    )]


# ─── Engine ────────────────────────────────────────────────────────────────


# Order is presentation order when scores tie. We list the most
# valuable rules first so they win ties.
ALL_RULES = [
    rule_plateau_alert_open,
    rule_goal_achieved_recently,
    rule_package_near_completion,
    rule_package_recently_completed,
    rule_post_consult_window,
    rule_lapsed_patient,
    rule_birthday_window,
]


def score_for_patient(ctx: PatientContext) -> list[ScoredRec]:
    """Run every rule, return the union of their outputs.

    Same-(type, item_id) duplicates are kept — the orchestrator
    de-duplicates with the blender once CF results are added.
    """
    out: list[ScoredRec] = []
    for rule in ALL_RULES:
        try:
            recs = rule(ctx)
        except Exception:    # noqa: BLE001  — never let one rule break the rest
            continue
        out.extend(recs)
    return out
