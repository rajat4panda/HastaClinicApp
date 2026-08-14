"""
Ad attribution analytics — S6.

Pure SQL aggregations against `leads` and `ad_spend_daily`. Mirrors
the design of ``app/analytics/service.py`` (Step 16): one class, one
session, one async method per dashboard panel, no ORM joins loaded
where ``func.sum`` / ``func.count`` will do.

Three panels:

  cpl_by_campaign(start, end, branch_id)
      Cost per lead, per campaign, over a date window.
      Joins ad_spend_daily ↔ leads on LOWER(ad_campaigns.name) =
      LOWER(leads.utm_campaign). Returns one row per campaign with
      leads, won, spend, CPL, CPW, conversion rate.

  funnel_by_source(start, end, branch_id)
      Pipeline funnel grouped by utm_source (where present) or by
      lead.source (where utm_source is null). Returns NEW / CONTACTED /
      QUALIFIED / CONSULTED / WON / LOST counts per source row.

  roi_summary(start, end, branch_id)
      Top-line numbers: total spend, total leads, attributed leads,
      total won, blended CPL, blended CPW.

Why the join is name-based, not FK-based
----------------------------------------
See the long-form note in app/db/models/ad_platform.py: utm_campaign on
the lead is whatever the URL carried, free-form. AdCampaign.name is
what the provider reports. They MOSTLY match (marketing pastes the
same string in both places) but a name-based join handles the cases
where they don't — and surfaces "unmatched" leads in their own bucket
on the dashboard rather than silently dropping them.

Why blended CPL matters
-----------------------
Per-campaign CPL is what marketing optimises on. Blended CPL is what
the operator pays. If 30% of leads are organic (no utm), they cost
zero on the spend side but they still consume staff time — operators
need to see them in the rollup.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import and_, case, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.ad_platform import AdCampaign, AdSpendDaily
from app.db.models.lead import Lead, LeadStage

Q = Decimal("0.01")
D = lambda v: Decimal(str(v or 0)).quantize(Q)


class AdAttributionAnalytics:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    # ── CPL by campaign ──────────────────────────────────────────────────────

    async def cpl_by_campaign(
        self,
        *,
        start: datetime.date,
        end:   datetime.date,
        branch_id: UUID | None = None,
    ) -> list[dict[str, Any]]:
        """
        One row per campaign that either incurred spend or produced
        leads in the window. Sorted by spend descending so the
        dashboard's first screenful is the campaigns the operator is
        actually paying for.

        Output keys per row:
          campaign_name, external_campaign_id (may be NULL — "unmatched"),
          provider (may be NULL — "unmatched"),
          spend, impressions, clicks,
          leads, won,
          cpl, cpw, conversion_rate
        """
        # ── Spend leg: aggregate per (campaign id, name) over date range
        spend_subq = (
            select(
                AdCampaign.id.label("campaign_id"),
                AdCampaign.external_campaign_id.label("external_campaign_id"),
                AdCampaign.name.label("campaign_name"),
                AdCampaign.account.has().label("has_account"),  # noqa: ignored
                func.coalesce(func.sum(AdSpendDaily.spend), 0).label("spend"),
                func.coalesce(func.sum(AdSpendDaily.impressions), 0).label("impressions"),
                func.coalesce(func.sum(AdSpendDaily.clicks), 0).label("clicks"),
            )
            .select_from(AdCampaign)
            .outerjoin(
                AdSpendDaily,
                and_(
                    AdSpendDaily.ad_campaign_id == AdCampaign.id,
                    AdSpendDaily.spend_date >= start,
                    AdSpendDaily.spend_date <= end,
                ),
            )
            .group_by(AdCampaign.id, AdCampaign.external_campaign_id,
                      AdCampaign.name)
            .subquery()
        )

        # ── Leads leg: aggregate per LOWER(utm_campaign) over date range
        lead_filters = [
            Lead.created_at >= datetime.datetime.combine(start, datetime.time.min),
            Lead.created_at <  datetime.datetime.combine(
                end + datetime.timedelta(days=1), datetime.time.min),
        ]
        if branch_id is not None:
            lead_filters.append(Lead.branch_id == branch_id)

        leads_subq = (
            select(
                func.lower(Lead.utm_campaign).label("utm_lower"),
                func.count(Lead.id).label("leads"),
                func.sum(
                    case((Lead.stage == LeadStage.WON, 1), else_=0)
                ).label("won"),
            )
            .where(and_(*lead_filters))
            .where(Lead.utm_campaign.is_not(None))
            .group_by(func.lower(Lead.utm_campaign))
            .subquery()
        )

        # ── Join the two legs on LOWER(name). FULL OUTER JOIN so
        # campaigns with spend but zero leads still appear (you spent
        # money for nothing — operators want to see that), and leads
        # whose utm_campaign matches no known campaign appear in the
        # "unmatched" bucket (we surface those rows with campaign_name
        # taken from the lead-side).
        # SQLAlchemy supports FULL OUTER via .outerjoin(..., full=True).
        joined = (
            select(
                func.coalesce(spend_subq.c.campaign_name,
                              leads_subq.c.utm_lower).label("campaign_name"),
                spend_subq.c.external_campaign_id,
                func.coalesce(spend_subq.c.spend, 0).label("spend"),
                func.coalesce(spend_subq.c.impressions, 0).label("impressions"),
                func.coalesce(spend_subq.c.clicks, 0).label("clicks"),
                func.coalesce(leads_subq.c.leads, 0).label("leads"),
                func.coalesce(leads_subq.c.won, 0).label("won"),
            )
            .select_from(
                spend_subq.outerjoin(
                    leads_subq,
                    func.lower(spend_subq.c.campaign_name) ==
                        leads_subq.c.utm_lower,
                    full=True,
                )
            )
            .order_by(func.coalesce(spend_subq.c.spend, 0).desc())
        )

        rows = (await self._s.execute(joined)).all()
        out: list[dict[str, Any]] = []
        for r in rows:
            spend = D(r.spend)
            leads = int(r.leads or 0)
            won   = int(r.won or 0)
            cpl   = (spend / Decimal(leads)).quantize(Q) if leads else None
            cpw   = (spend / Decimal(won)).quantize(Q)   if won   else None
            conv  = (Decimal(won) * 100 / Decimal(leads)).quantize(Q) if leads else None
            out.append({
                "campaign_name":         r.campaign_name,
                "external_campaign_id":  r.external_campaign_id,
                "spend":                 spend,
                "impressions":           int(r.impressions or 0),
                "clicks":                int(r.clicks or 0),
                "leads":                 leads,
                "won":                   won,
                "cpl":                   cpl,
                "cpw":                   cpw,
                "conversion_rate_pct":   conv,
            })
        return out

    # ── Funnel by source ─────────────────────────────────────────────────────

    async def funnel_by_source(
        self,
        *,
        start: datetime.date,
        end:   datetime.date,
        branch_id: UUID | None = None,
    ) -> list[dict[str, Any]]:
        """
        Group leads by utm_source if present, else by lead.source. Returns
        per-source counts at every stage of the pipeline. The dashboard
        renders this as a stacked-bar funnel.
        """
        source_expr = func.coalesce(Lead.utm_source, Lead.source).label("source")

        filters = [
            Lead.created_at >= datetime.datetime.combine(start, datetime.time.min),
            Lead.created_at <  datetime.datetime.combine(
                end + datetime.timedelta(days=1), datetime.time.min),
        ]
        if branch_id is not None:
            filters.append(Lead.branch_id == branch_id)

        # One COUNT per stage per source via SUM(CASE ...) — keeps the
        # query single-pass and the result one row per source.
        def _count_stage(stage: LeadStage):
            return func.sum(case((Lead.stage == stage, 1), else_=0))

        stmt = (
            select(
                source_expr,
                func.count(Lead.id).label("total"),
                _count_stage(LeadStage.NEW).label("new_"),
                _count_stage(LeadStage.CONTACTED).label("contacted"),
                _count_stage(LeadStage.QUALIFIED).label("qualified"),
                _count_stage(LeadStage.CONSULTED).label("consulted"),
                _count_stage(LeadStage.WON).label("won"),
                _count_stage(LeadStage.LOST).label("lost"),
            )
            .where(and_(*filters))
            .group_by(source_expr)
            .order_by(func.count(Lead.id).desc())
        )
        rows = (await self._s.execute(stmt)).all()
        return [
            {
                "source":     r.source or "unknown",
                "total":      int(r.total or 0),
                "new":        int(r.new_ or 0),
                "contacted":  int(r.contacted or 0),
                "qualified":  int(r.qualified or 0),
                "consulted":  int(r.consulted or 0),
                "won":        int(r.won or 0),
                "lost":       int(r.lost or 0),
            }
            for r in rows
        ]

    # ── ROI summary ──────────────────────────────────────────────────────────

    async def roi_summary(
        self,
        *,
        start: datetime.date,
        end:   datetime.date,
        branch_id: UUID | None = None,
    ) -> dict[str, Any]:
        """
        Headline numbers. Computed across both legs without the join so
        a campaign-name mismatch does not skew the rollup: total spend
        is from ad_spend_daily; lead counts are from leads.
        """
        spend_stmt = (
            select(
                func.coalesce(func.sum(AdSpendDaily.spend), 0).label("spend"),
                func.coalesce(func.sum(AdSpendDaily.impressions), 0).label("impressions"),
                func.coalesce(func.sum(AdSpendDaily.clicks), 0).label("clicks"),
            )
            .where(and_(
                AdSpendDaily.spend_date >= start,
                AdSpendDaily.spend_date <= end,
            ))
        )
        spend_row = (await self._s.execute(spend_stmt)).one()

        lead_filters = [
            Lead.created_at >= datetime.datetime.combine(start, datetime.time.min),
            Lead.created_at <  datetime.datetime.combine(
                end + datetime.timedelta(days=1), datetime.time.min),
        ]
        if branch_id is not None:
            lead_filters.append(Lead.branch_id == branch_id)

        lead_stmt = (
            select(
                func.count(Lead.id).label("total_leads"),
                func.sum(
                    case((Lead.attribution_captured_at.is_not(None), 1),
                         else_=0)
                ).label("attributed_leads"),
                func.sum(
                    case((Lead.stage == LeadStage.WON, 1), else_=0)
                ).label("won"),
            )
            .where(and_(*lead_filters))
        )
        lead_row = (await self._s.execute(lead_stmt)).one()

        spend = D(spend_row.spend)
        total_leads      = int(lead_row.total_leads or 0)
        attributed_leads = int(lead_row.attributed_leads or 0)
        won              = int(lead_row.won or 0)

        blended_cpl = (spend / Decimal(total_leads)).quantize(Q) if total_leads else None
        blended_cpw = (spend / Decimal(won)).quantize(Q) if won else None
        attribution_rate = (
            (Decimal(attributed_leads) * 100 / Decimal(total_leads)).quantize(Q)
            if total_leads else None
        )

        return {
            "since":            start.isoformat(),
            "until":            end.isoformat(),
            "spend":            spend,
            "impressions":      int(spend_row.impressions or 0),
            "clicks":           int(spend_row.clicks or 0),
            "total_leads":      total_leads,
            "attributed_leads": attributed_leads,
            "won":              won,
            "blended_cpl":      blended_cpl,
            "blended_cpw":      blended_cpw,
            "attribution_rate_pct": attribution_rate,
        }
