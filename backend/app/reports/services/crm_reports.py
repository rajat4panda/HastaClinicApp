"""
S17-B — CRM reports (NeoDove "Reports" parity for the lead pipeline).

Six reports under the new `crm` catalogue category. All inherit the P4
report infrastructure — PDF/CSV/XLSX export and scheduled email delivery
come for free via BaseReport + REPORT_REGISTRY.

  lead_funnel           Stage-reach funnel for leads created in range
  lead_source           Source → outcome breakdown
  agent_performance     Per-owner pipeline + activity + conversion KPIs
  lost_reasons          Why leads were lost (lost_at in range)
  followup_activity     Activity log pivot per user (NeoDove "User Call
                        Reports" — ours counts CRM touches, not dials)
  campaign_performance  Per-campaign sends/engagement/conversions/value
                        (NeoDove "Campaign Reports", from the S16 engine)

Privacy: every report is aggregate-only. No lead names, phones, or
emails ever appear in rows — phone/email are EncryptedString and these
exports travel by email; aggregates keep DPDP exposure at zero.

Cohort semantics (deliberate):
  * funnel / source / agent rows are cohorts of leads CREATED in the
    window — "of what came in, what happened" — because that is the
    question a clinic manager asks of a date range. Milestone columns
    count cohort members who EVER reached the milestone, not milestones
    that occurred inside the window.
  * lost_reasons instead keys on lost_at in window (loss is the event
    being studied), and followup_activity keys on occurred_at.
  * Leads with branch_id NULL (national campaigns, pre-routing intake)
    are included for every branch — invisible-lead reports are how
    pipeline rot goes unnoticed.
"""
from __future__ import annotations

from datetime import date, datetime, time, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.lead import Lead, LeadActivity, LeadStage
from app.db.models.marketing import (
    CampaignConversion,
    CampaignEngagement,
    CampaignEnrollment,
    CampaignSend,
    MarketingCampaign,
)
from app.db.models.user import User
from app.reports.base import BaseReport, ReportColumn, ReportResult


# ── shared helpers ───────────────────────────────────────────────────────────


def _window(date_from: date, date_to: date) -> tuple[datetime, datetime]:
    """Inclusive [from 00:00, to 23:59:59.999999] as tz-aware UTC bounds."""
    return (
        datetime.combine(date_from, time.min, tzinfo=timezone.utc),
        datetime.combine(date_to, time.max, tzinfo=timezone.utc),
    )


def _branch_or_unrouted(branch_id: UUID):
    return or_(Lead.branch_id == branch_id, Lead.branch_id.is_(None))


def _pct(part: int | float, whole: int | float) -> float:
    return round((part / whole) * 100, 1) if whole else 0.0


# ─────────────────────────────────────────────────────────────────────────────
# 1. Lead Funnel
# ─────────────────────────────────────────────────────────────────────────────


class LeadFunnelReport(BaseReport):
    name  = "lead_funnel"
    title = "Lead Conversion Funnel"

    COLUMNS = [
        ReportColumn("stage",        "Stage",            "text",    False, 18),
        ReportColumn("reached",      "Leads reached",    "number",  False, 14),
        ReportColumn("pct_of_total", "% of created",     "percent", False, 12),
        ReportColumn("pct_of_prev",  "% of previous",    "percent", False, 12),
    ]

    async def run(self, *, session: AsyncSession, branch_id: UUID,
                  date_from: date, date_to: date, **_) -> ReportResult:
        lo, hi = _window(date_from, date_to)
        row = (await session.execute(
            select(
                func.count().label("created"),
                func.count(Lead.first_contacted_at).label("contacted"),
                func.count(Lead.qualified_at).label("qualified"),
                func.count(Lead.consulted_at).label("consulted"),
                func.count(Lead.won_at).label("won"),
                func.count(Lead.lost_at).label("lost"),
            ).where(
                _branch_or_unrouted(branch_id),
                Lead.created_at >= lo, Lead.created_at <= hi,
            )
        )).one()

        ladder = [
            ("Created",   row.created),
            ("Contacted", row.contacted),
            ("Qualified", row.qualified),
            ("Consulted", row.consulted),
            ("Won",       row.won),
        ]
        rows: list[dict[str, Any]] = []
        prev = row.created
        for label, reached in ladder:
            rows.append({
                "stage":        label,
                "reached":      reached,
                "pct_of_total": _pct(reached, row.created),
                "pct_of_prev":  100.0 if label == "Created" else _pct(reached, prev),
            })
            prev = reached
        rows.append({
            "stage": "Lost", "reached": row.lost,
            "pct_of_total": _pct(row.lost, row.created), "pct_of_prev": 0.0,
        })

        return ReportResult(
            title=self.title, columns=self.COLUMNS, rows=rows,
            filters={"date_from": str(date_from), "date_to": str(date_to)},
            notes="Cohort: leads created in range; milestone columns count "
                  "cohort members who ever reached that stage.",
        )


# ─────────────────────────────────────────────────────────────────────────────
# 2. Lead Source
# ─────────────────────────────────────────────────────────────────────────────


class LeadSourceReport(BaseReport):
    name  = "lead_source"
    title = "Leads by Source"

    COLUMNS = [
        ReportColumn("source",     "Source",        "text",    False, 20),
        ReportColumn("total",      "Leads",         "number",  True,  10),
        ReportColumn("contacted",  "Contacted",     "number",  True,  11),
        ReportColumn("qualified",  "Qualified",     "number",  True,  11),
        ReportColumn("won",        "Won",           "number",  True,  9),
        ReportColumn("lost",       "Lost",          "number",  True,  9),
        ReportColumn("conv_pct",   "Won %",         "percent", False, 9),
    ]

    async def run(self, *, session: AsyncSession, branch_id: UUID,
                  date_from: date, date_to: date, **_) -> ReportResult:
        lo, hi = _window(date_from, date_to)
        rows_db = (await session.execute(
            select(
                Lead.source,
                func.count().label("total"),
                func.count(Lead.first_contacted_at).label("contacted"),
                func.count(Lead.qualified_at).label("qualified"),
                func.count(Lead.won_at).label("won"),
                func.count(Lead.lost_at).label("lost"),
            ).where(
                _branch_or_unrouted(branch_id),
                Lead.created_at >= lo, Lead.created_at <= hi,
            ).group_by(Lead.source)
            .order_by(func.count().desc())
        )).all()

        rows = [{
            "source":    r.source or "unknown",
            "total":     r.total,
            "contacted": r.contacted,
            "qualified": r.qualified,
            "won":       r.won,
            "lost":      r.lost,
            "conv_pct":  _pct(r.won, r.total),
        } for r in rows_db]

        totals = {
            "total":     sum(r["total"] for r in rows),
            "contacted": sum(r["contacted"] for r in rows),
            "qualified": sum(r["qualified"] for r in rows),
            "won":       sum(r["won"] for r in rows),
            "lost":      sum(r["lost"] for r in rows),
        }
        return ReportResult(
            title=self.title, columns=self.COLUMNS, rows=rows, totals=totals,
            filters={"date_from": str(date_from), "date_to": str(date_to)},
        )


# ─────────────────────────────────────────────────────────────────────────────
# 3. Agent Performance
# ─────────────────────────────────────────────────────────────────────────────


class AgentPerformanceReport(BaseReport):
    """Per-owner KPIs over the cohort of leads created in range, plus
    activity volume in range. avg_first_response_h is the mean of
    (first_contacted_at − created_at) across the agent's cohort leads
    that were contacted at all — the single number NeoDove-style
    telecalling teams manage to."""

    name  = "agent_performance"
    title = "Agent Performance"

    COLUMNS = [
        ReportColumn("agent",        "Agent",               "text",    False, 24),
        ReportColumn("leads",        "Leads (cohort)",      "number",  True,  13),
        ReportColumn("open_now",     "Open now",            "number",  True,  10),
        ReportColumn("activities",   "Touches in range",    "number",  True,  14),
        ReportColumn("won",          "Won",                 "number",  True,  8),
        ReportColumn("lost",         "Lost",                "number",  True,  8),
        ReportColumn("conv_pct",     "Won %",               "percent", False, 9),
        ReportColumn("avg_first_h",  "Avg 1st response (h)","number",  False, 16),
    ]

    OPEN = (LeadStage.NEW, LeadStage.CONTACTED, LeadStage.QUALIFIED, LeadStage.CONSULTED)

    async def run(self, *, session: AsyncSession, branch_id: UUID,
                  date_from: date, date_to: date, **_) -> ReportResult:
        lo, hi = _window(date_from, date_to)

        cohort = (await session.execute(
            select(
                Lead.owner_id,
                func.count().label("leads"),
                func.sum(case((Lead.stage.in_(self.OPEN), 1), else_=0)).label("open_now"),
                func.count(Lead.won_at).label("won"),
                func.count(Lead.lost_at).label("lost"),
                func.avg(
                    func.extract("epoch", Lead.first_contacted_at - Lead.created_at)
                ).label("avg_first_s"),
            ).where(
                _branch_or_unrouted(branch_id),
                Lead.owner_id.isnot(None),
                Lead.created_at >= lo, Lead.created_at <= hi,
            ).group_by(Lead.owner_id)
        )).all()

        touches = dict((await session.execute(
            select(LeadActivity.user_id, func.count())
            .where(
                LeadActivity.user_id.isnot(None),
                LeadActivity.occurred_at >= lo, LeadActivity.occurred_at <= hi,
            ).group_by(LeadActivity.user_id)
        )).all())

        user_ids = [c.owner_id for c in cohort] + list(touches)
        names = dict((await session.execute(
            select(User.id, User.full_name).where(User.id.in_(user_ids))
        )).all()) if user_ids else {}

        by_owner = {c.owner_id: c for c in cohort}
        rows: list[dict[str, Any]] = []
        for uid in {*by_owner, *touches}:
            c = by_owner.get(uid)
            leads = c.leads if c else 0
            won   = c.won if c else 0
            avg_s = float(c.avg_first_s) if c and c.avg_first_s is not None else None
            rows.append({
                "agent":       names.get(uid, str(uid)[:8]),
                "leads":       leads,
                "open_now":    int(c.open_now or 0) if c else 0,
                "activities":  touches.get(uid, 0),
                "won":         won,
                "lost":        c.lost if c else 0,
                "conv_pct":    _pct(won, leads),
                "avg_first_h": round(avg_s / 3600, 1) if avg_s is not None else 0,
            })
        rows.sort(key=lambda r: (-r["leads"], -r["activities"]))

        totals = {
            "leads":      sum(r["leads"] for r in rows),
            "open_now":   sum(r["open_now"] for r in rows),
            "activities": sum(r["activities"] for r in rows),
            "won":        sum(r["won"] for r in rows),
            "lost":       sum(r["lost"] for r in rows),
        }
        return ReportResult(
            title=self.title, columns=self.COLUMNS, rows=rows, totals=totals,
            filters={"date_from": str(date_from), "date_to": str(date_to)},
            notes="Cohort = leads created in range and owned. Touches = all "
                  "activity-log entries by the user in range (incl. unowned leads).",
        )


# ─────────────────────────────────────────────────────────────────────────────
# 4. Lost Reasons
# ─────────────────────────────────────────────────────────────────────────────


class LostReasonsReport(BaseReport):
    name  = "lost_reasons"
    title = "Lost Lead Analysis"

    COLUMNS = [
        ReportColumn("reason",     "Reason",      "text",    False, 18),
        ReportColumn("count",      "Leads lost",  "number",  True,  11),
        ReportColumn("pct",        "% of lost",   "percent", False, 10),
        ReportColumn("top_source", "Top source",  "text",    False, 16),
    ]

    async def run(self, *, session: AsyncSession, branch_id: UUID,
                  date_from: date, date_to: date, **_) -> ReportResult:
        lo, hi = _window(date_from, date_to)
        rows_db = (await session.execute(
            select(Lead.lost_reason, Lead.source, func.count().label("n"))
            .where(
                _branch_or_unrouted(branch_id),
                Lead.lost_at >= lo, Lead.lost_at <= hi,
            ).group_by(Lead.lost_reason, Lead.source)
        )).all()

        per_reason: dict[str, dict[str, int]] = {}
        for r in rows_db:
            key = r.lost_reason.value if r.lost_reason else "UNSPECIFIED"
            per_reason.setdefault(key, {})[r.source or "unknown"] = r.n

        total_lost = sum(sum(v.values()) for v in per_reason.values())
        rows = []
        for reason, sources in sorted(per_reason.items(),
                                      key=lambda kv: -sum(kv[1].values())):
            n = sum(sources.values())
            top = max(sources.items(), key=lambda kv: kv[1])[0]
            rows.append({"reason": reason, "count": n,
                         "pct": _pct(n, total_lost), "top_source": top})

        return ReportResult(
            title=self.title, columns=self.COLUMNS, rows=rows,
            totals={"count": total_lost},
            filters={"date_from": str(date_from), "date_to": str(date_to)},
            notes="Keyed on lost_at in range (the loss event), not creation date.",
        )


# ─────────────────────────────────────────────────────────────────────────────
# 5. Follow-up Activity
# ─────────────────────────────────────────────────────────────────────────────


class FollowupActivityReport(BaseReport):
    """Activity-log pivot per user — the HASTA analogue of NeoDove's
    per-user call reports (we count CRM touches, not dialer minutes)."""

    name  = "followup_activity"
    title = "Follow-up Activity by User"

    COLUMNS = [
        ReportColumn("user",          "User",          "text",   False, 24),
        ReportColumn("contacted",     "Contacted",     "number", True,  11),
        ReportColumn("notes",         "Notes",         "number", True,  9),
        ReportColumn("stage_changes", "Stage changes", "number", True,  13),
        ReportColumn("assignments",   "Assignments",   "number", True,  12),
        ReportColumn("other",         "Other",         "number", True,  9),
        ReportColumn("total",         "Total",         "number", True,  9),
    ]

    BUCKETS = {"CONTACTED": "contacted", "NOTE": "notes",
               "STAGE_CHANGE": "stage_changes", "ASSIGNED": "assignments"}

    async def run(self, *, session: AsyncSession, branch_id: UUID,  # noqa: ARG002
                  date_from: date, date_to: date, **_) -> ReportResult:
        # Branch scope intentionally loose: activities join users across
        # branches rarely; the user list itself is the scope here.
        lo, hi = _window(date_from, date_to)
        rows_db = (await session.execute(
            select(LeadActivity.user_id, LeadActivity.activity_type,
                   func.count().label("n"))
            .where(
                LeadActivity.user_id.isnot(None),
                LeadActivity.occurred_at >= lo, LeadActivity.occurred_at <= hi,
            ).group_by(LeadActivity.user_id, LeadActivity.activity_type)
        )).all()

        names = dict((await session.execute(
            select(User.id, User.full_name)
            .where(User.id.in_({r.user_id for r in rows_db}))
        )).all()) if rows_db else {}

        pivot: dict[UUID, dict[str, int]] = {}
        for r in rows_db:
            bucket = self.BUCKETS.get(r.activity_type.value, "other")
            row = pivot.setdefault(r.user_id, {
                "contacted": 0, "notes": 0, "stage_changes": 0,
                "assignments": 0, "other": 0,
            })
            row[bucket] += r.n

        rows = []
        for uid, counts in pivot.items():
            total = sum(counts.values())
            rows.append({"user": names.get(uid, str(uid)[:8]), **counts, "total": total})
        rows.sort(key=lambda r: -r["total"])

        totals = {k: sum(r[k] for r in rows)
                  for k in ("contacted", "notes", "stage_changes",
                            "assignments", "other", "total")}
        return ReportResult(
            title=self.title, columns=self.COLUMNS, rows=rows, totals=totals,
            filters={"date_from": str(date_from), "date_to": str(date_to)},
        )


# ─────────────────────────────────────────────────────────────────────────────
# 6. Campaign Performance
# ─────────────────────────────────────────────────────────────────────────────


class CampaignPerformanceReport(BaseReport):
    """Per-campaign outcomes from the S16 marketing engine. Sends keyed
    on sent_at in range; engagement/conversions follow their sends'
    campaigns so a window's numbers reconcile against dispatch logs."""

    name  = "campaign_performance"
    title = "Campaign Performance"

    COLUMNS = [
        ReportColumn("campaign",    "Campaign",        "text",     False, 28),
        ReportColumn("status",      "Status",          "text",     False, 10),
        ReportColumn("enrolled",    "Enrolled",        "number",   True,  10),
        ReportColumn("sends",       "Sends",           "number",   True,  9),
        ReportColumn("failed",      "Failed",          "number",   True,  9),
        ReportColumn("engagements", "Engagements",     "number",   True,  12),
        ReportColumn("conversions", "Conversions",     "number",   True,  12),
        ReportColumn("value",       "Attributed (₹)",  "currency", True,  14),
    ]

    async def run(self, *, session: AsyncSession, branch_id: UUID,
                  date_from: date, date_to: date, **_) -> ReportResult:
        lo, hi = _window(date_from, date_to)

        campaigns = (await session.execute(
            select(MarketingCampaign.id, MarketingCampaign.name,
                   MarketingCampaign.status)
            .where(MarketingCampaign.branch_id == branch_id)
        )).all()
        if not campaigns:
            return ReportResult(
                title=self.title, columns=self.COLUMNS, rows=[],
                filters={"date_from": str(date_from), "date_to": str(date_to)},
            )
        ids = [c.id for c in campaigns]

        enrolled = dict((await session.execute(
            select(CampaignEnrollment.campaign_id, func.count())
            .where(CampaignEnrollment.campaign_id.in_(ids),
                   CampaignEnrollment.enrolled_at >= lo,
                   CampaignEnrollment.enrolled_at <= hi)
            .group_by(CampaignEnrollment.campaign_id)
        )).all())

        send_rows = (await session.execute(
            select(
                CampaignSend.campaign_id,
                func.count().label("sends"),
                func.sum(case((CampaignSend.status == "failed", 1), else_=0)).label("failed"),
            )
            .where(CampaignSend.campaign_id.in_(ids),
                   CampaignSend.sent_at >= lo, CampaignSend.sent_at <= hi)
            .group_by(CampaignSend.campaign_id)
        )).all()
        sends = {r.campaign_id: (r.sends, int(r.failed or 0)) for r in send_rows}

        engagements = dict((await session.execute(
            select(CampaignSend.campaign_id, func.count(CampaignEngagement.id))
            .join(CampaignSend, CampaignSend.id == CampaignEngagement.send_id)
            .where(CampaignSend.campaign_id.in_(ids),
                   CampaignEngagement.occurred_at >= lo,
                   CampaignEngagement.occurred_at <= hi)
            .group_by(CampaignSend.campaign_id)
        )).all())

        conv_rows = (await session.execute(
            select(
                CampaignConversion.campaign_id,
                func.count().label("n"),
                func.coalesce(func.sum(CampaignConversion.attributed_value), 0).label("value"),
            )
            .where(CampaignConversion.campaign_id.in_(ids),
                   CampaignConversion.occurred_at >= lo,
                   CampaignConversion.occurred_at <= hi)
            .group_by(CampaignConversion.campaign_id)
        )).all()
        convs = {r.campaign_id: (r.n, Decimal(r.value)) for r in conv_rows}

        rows = []
        for c in campaigns:
            s, f = sends.get(c.id, (0, 0))
            cn, cv = convs.get(c.id, (0, Decimal("0")))
            if not any([enrolled.get(c.id), s, engagements.get(c.id), cn]):
                continue   # silent campaigns don't pad the export
            rows.append({
                "campaign":    c.name,
                "status":      c.status,
                "enrolled":    enrolled.get(c.id, 0),
                "sends":       s,
                "failed":      f,
                "engagements": engagements.get(c.id, 0),
                "conversions": cn,
                "value":       cv,
            })
        rows.sort(key=lambda r: (-r["sends"], -r["conversions"]))

        totals = {
            "enrolled":    sum(r["enrolled"] for r in rows),
            "sends":       sum(r["sends"] for r in rows),
            "failed":      sum(r["failed"] for r in rows),
            "engagements": sum(r["engagements"] for r in rows),
            "conversions": sum(r["conversions"] for r in rows),
            "value":       sum((r["value"] for r in rows), Decimal("0")),
        }
        return ReportResult(
            title=self.title, columns=self.COLUMNS, rows=rows, totals=totals,
            filters={"date_from": str(date_from), "date_to": str(date_to)},
        )
