"""
app/analytics/service.py — Step 16

Pure async SQL aggregation queries.  No ORM relationships loaded —
all queries use func.sum / func.count / group_by directly for performance.

Endpoints served:
  dashboard_kpis()         → today's 4 KPI cards + quick lists
  revenue_trend(days)      → daily revenue for past N days
  appointments_by_status() → today's appointment counts by status
  appointments_by_doctor() → appointments per doctor (last 30 days)
  service_mix()            → revenue by invoice item type / category
  top_services(limit)      → top N services by revenue (MTD)
  patient_retention()      → new / returning / lapsed patient counts
  utilisation_heatmap()    → appointments by day-of-week × hour
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from sqlalchemy import and_, case, cast, extract, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.appointment import Appointment, AppointmentStatus
from app.db.models.invoice import Invoice, InvoiceItem, InvoiceItemType, InvoiceStatus
from app.db.models.inventory import InventoryItem
from app.db.models.patient import Patient
from app.db.models.payment import Payment, PaymentStatus
from app.db.models.user import User

Q = Decimal("0.01")
D = lambda v: Decimal(str(v or 0)).quantize(Q)


class AnalyticsService:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    # ── Dashboard KPIs ────────────────────────────────────────────────────────

    async def dashboard_kpis(self, branch_id: UUID) -> dict:
        """
        All KPIs for the dashboard header cards — single round-trip to the DB
        via multiple scalar subqueries assembled in Python.
        """
        today = datetime.date.today()
        month_start = today.replace(day=1)

        # Today's appointments
        appt_today = await self._scalar(
            select(func.count()).select_from(Appointment).where(
                Appointment.branch_id       == branch_id,
                Appointment.appointment_date == today,
            )
        )
        appt_completed = await self._scalar(
            select(func.count()).select_from(Appointment).where(
                Appointment.branch_id        == branch_id,
                Appointment.appointment_date  == today,
                Appointment.status            == AppointmentStatus.COMPLETED,
            )
        )
        appt_pending = await self._scalar(
            select(func.count()).select_from(Appointment).where(
                Appointment.branch_id        == branch_id,
                Appointment.appointment_date  == today,
                Appointment.status.in_([
                    AppointmentStatus.BOOKED,
                    AppointmentStatus.CONFIRMED,
                    AppointmentStatus.CHECKED_IN,
                    AppointmentStatus.IN_PROGRESS,
                ]),
            )
        )

        # Revenue this month (from paid invoices)
        revenue_mtd = await self._scalar(
            select(func.coalesce(func.sum(Invoice.total_amount), 0)).where(
                Invoice.branch_id   == branch_id,
                Invoice.invoice_date >= month_start.isoformat(),
                Invoice.status.in_([InvoiceStatus.PAID, InvoiceStatus.PARTIALLY_PAID]),
            )
        )

        # Revenue today
        revenue_today = await self._scalar(
            select(func.coalesce(func.sum(Invoice.total_amount), 0)).where(
                Invoice.branch_id   == branch_id,
                Invoice.invoice_date == today.isoformat(),
                Invoice.status.in_([InvoiceStatus.PAID, InvoiceStatus.PARTIALLY_PAID]),
            )
        )

        # Pending invoices (CONFIRMED + PARTIALLY_PAID)
        pending_invoices = await self._scalar(
            select(func.count()).select_from(Invoice).where(
                Invoice.branch_id == branch_id,
                Invoice.status.in_([InvoiceStatus.CONFIRMED, InvoiceStatus.PARTIALLY_PAID]),
            )
        )
        pending_amount = await self._scalar(
            select(func.coalesce(func.sum(Invoice.balance_due), 0)).where(
                Invoice.branch_id == branch_id,
                Invoice.status.in_([InvoiceStatus.CONFIRMED, InvoiceStatus.PARTIALLY_PAID]),
            )
        )

        # Active patients
        active_patients = await self._scalar(
            select(func.count()).select_from(Patient).where(
                Patient.branch_id == branch_id,
                Patient.is_active.is_(True),
            )
        )
        new_patients_today = await self._scalar(
            select(func.count()).select_from(Patient).where(
                Patient.branch_id == branch_id,
                func.date(Patient.created_at) == today,
            )
        )

        # Low stock alerts
        low_stock = await self._scalar(
            select(func.count()).select_from(InventoryItem).where(
                InventoryItem.branch_id     == branch_id,
                InventoryItem.is_active.is_(True),
                InventoryItem.current_stock <= InventoryItem.reorder_level,
                InventoryItem.reorder_level > 0,
            )
        )

        # No-shows today
        no_shows_today = await self._scalar(
            select(func.count()).select_from(Appointment).where(
                Appointment.branch_id        == branch_id,
                Appointment.appointment_date  == today,
                Appointment.status            == AppointmentStatus.NO_SHOW,
            )
        )

        return {
            "today": today.isoformat(),
            "appointments": {
                "total":     int(appt_today or 0),
                "completed": int(appt_completed or 0),
                "pending":   int(appt_pending or 0),
                "no_shows":  int(no_shows_today or 0),
            },
            "revenue": {
                "today":     float(D(revenue_today)),
                "mtd":       float(D(revenue_mtd)),
                "month":     today.strftime("%B %Y"),
            },
            "invoices": {
                "pending_count":  int(pending_invoices or 0),
                "pending_amount": float(D(pending_amount)),
            },
            "patients": {
                "active":    int(active_patients or 0),
                "new_today": int(new_patients_today or 0),
            },
            "low_stock_alerts": int(low_stock or 0),
        }

    # ── Revenue trend ─────────────────────────────────────────────────────────

    async def revenue_trend(self, branch_id: UUID, days: int = 30) -> list[dict]:
        """Daily revenue for the past N days (paid invoices only)."""
        today     = datetime.date.today()
        from_date = today - datetime.timedelta(days=days - 1)

        result = await self._s.execute(
            select(
                Invoice.invoice_date.label("day"),
                func.coalesce(func.sum(Invoice.total_amount), 0).label("revenue"),
                func.count().label("invoice_count"),
            )
            .where(
                Invoice.branch_id    == branch_id,
                Invoice.invoice_date >= from_date.isoformat(),
                Invoice.invoice_date <= today.isoformat(),
                Invoice.status.in_([InvoiceStatus.PAID, InvoiceStatus.PARTIALLY_PAID]),
            )
            .group_by(Invoice.invoice_date)
            .order_by(Invoice.invoice_date)
        )
        rows = result.all()

        # Fill gaps with 0
        row_map = {r.day: {"revenue": float(D(r.revenue)), "invoices": int(r.invoice_count)}
                   for r in rows}
        trend = []
        for i in range(days):
            d = from_date + datetime.timedelta(days=i)
            day_str = d.isoformat()
            day_data = row_map.get(day_str, {"revenue": 0.0, "invoices": 0})
            trend.append({
                "date":     day_str,
                "label":    d.strftime("%-d %b"),
                "revenue":  day_data["revenue"],
                "invoices": day_data["invoices"],
            })
        return trend

    # ── Appointments by status ────────────────────────────────────────────────

    async def appointments_by_status(
        self, branch_id: UUID, appt_date: Optional[datetime.date] = None
    ) -> list[dict]:
        """Appointment counts grouped by status for a given date (default: today)."""
        target = appt_date or datetime.date.today()

        result = await self._s.execute(
            select(
                Appointment.status.label("status"),
                func.count().label("count"),
            )
            .where(
                Appointment.branch_id        == branch_id,
                Appointment.appointment_date  == target,
            )
            .group_by(Appointment.status)
        )
        rows = result.all()

        STATUS_COLOR = {
            "BOOKED":      "#3B82F6",
            "CONFIRMED":   "#8B5CF6",
            "CHECKED_IN":  "#F59E0B",
            "IN_PROGRESS": "#F97316",
            "COMPLETED":   "#10B981",
            "CANCELLED":   "#EF4444",
            "NO_SHOW":     "#6B7280",
        }
        return [
            {
                "status": r.status.value if hasattr(r.status, "value") else str(r.status),
                "count":  int(r.count),
                "color":  STATUS_COLOR.get(
                    r.status.value if hasattr(r.status, "value") else str(r.status),
                    "#94A3B8"
                ),
            }
            for r in rows
        ]

    # ── Appointments by doctor ─────────────────────────────────────────────────

    async def appointments_by_doctor(
        self, branch_id: UUID, days: int = 30
    ) -> list[dict]:
        """Appointments per doctor over the past N days."""
        # appointments.appointment_date is a real DATE column — must pass a date
        # object, not an ISO string, otherwise asyncpg raises:
        #   operator does not exist: date >= character varying
        from_date = datetime.date.today() - datetime.timedelta(days=days)

        result = await self._s.execute(
            select(
                User.id.label("doctor_id"),
                User.full_name.label("doctor_name"),
                func.count().label("total"),
                func.sum(
                    case((Appointment.status == AppointmentStatus.COMPLETED, 1), else_=0)
                ).label("completed"),
            )
            .join(Appointment, Appointment.doctor_id == User.id)
            .where(
                Appointment.branch_id        == branch_id,
                Appointment.appointment_date >= from_date,
                Appointment.doctor_id.isnot(None),
            )
            .group_by(User.id, User.full_name)
            .order_by(func.count().desc())
            .limit(10)
        )
        rows = result.all()
        return [
            {
                "doctor_id":   str(r.doctor_id),
                "doctor_name": r.doctor_name.strip(),
                "total":       int(r.total),
                "completed":   int(r.completed or 0),
            }
            for r in rows
        ]

    # ── Service revenue mix ───────────────────────────────────────────────────

    async def service_mix(
        self, branch_id: UUID, days: int = 30
    ) -> list[dict]:
        """Revenue breakdown by invoice item type over the past N days."""
        from_date = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
        today     = datetime.date.today().isoformat()

        result = await self._s.execute(
            select(
                InvoiceItem.item_type.label("item_type"),
                func.coalesce(func.sum(InvoiceItem.total_amount), 0).label("revenue"),
                func.count().label("count"),
            )
            .join(Invoice, InvoiceItem.invoice_id == Invoice.id)
            .where(
                Invoice.branch_id    == branch_id,
                Invoice.invoice_date >= from_date,
                Invoice.invoice_date <= today,
                Invoice.status.in_([InvoiceStatus.PAID, InvoiceStatus.PARTIALLY_PAID]),
                InvoiceItem.item_type != InvoiceItemType.DISCOUNT,
            )
            .group_by(InvoiceItem.item_type)
            .order_by(func.sum(InvoiceItem.total_amount).desc())
        )
        rows = result.all()

        TYPE_COLOR = {
            "SERVICE":            "#0F6E56",
            "PRODUCT":            "#3B82F6",
            "PACKAGE_PURCHASE":   "#8B5CF6",
            "PACKAGE_REDEMPTION": "#F59E0B",
            "DISCOUNT":           "#EF4444",
        }
        TYPE_LABEL = {
            "SERVICE":            "Services",
            "PRODUCT":            "Products",
            "PACKAGE_PURCHASE":   "Package Sales",
            "PACKAGE_REDEMPTION": "Package Sessions",
            "DISCOUNT":           "Discounts",
        }
        total_rev = sum(float(D(r.revenue)) for r in rows)
        return [
            {
                "type":    r.item_type.value if hasattr(r.item_type, "value") else str(r.item_type),
                "label":   TYPE_LABEL.get(
                    r.item_type.value if hasattr(r.item_type, "value") else str(r.item_type),
                    str(r.item_type)
                ),
                "revenue": float(D(r.revenue)),
                "count":   int(r.count),
                "pct":     round(float(D(r.revenue)) / total_rev * 100, 1) if total_rev else 0,
                "color":   TYPE_COLOR.get(
                    r.item_type.value if hasattr(r.item_type, "value") else str(r.item_type),
                    "#94A3B8"
                ),
            }
            for r in rows
        ]

    # ── Top services ──────────────────────────────────────────────────────────

    async def top_services(
        self, branch_id: UUID, limit: int = 10, days: int = 30
    ) -> list[dict]:
        """Top N services by revenue this month."""
        from_date = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()

        result = await self._s.execute(
            select(
                InvoiceItem.description.label("name"),
                func.coalesce(func.sum(InvoiceItem.total_amount), 0).label("revenue"),
                func.count().label("count"),
            )
            .join(Invoice, InvoiceItem.invoice_id == Invoice.id)
            .where(
                Invoice.branch_id    == branch_id,
                Invoice.invoice_date >= from_date,
                Invoice.status.in_([InvoiceStatus.PAID, InvoiceStatus.PARTIALLY_PAID]),
                InvoiceItem.item_type == InvoiceItemType.SERVICE,
            )
            .group_by(InvoiceItem.description)
            .order_by(func.sum(InvoiceItem.total_amount).desc())
            .limit(limit)
        )
        rows = result.all()
        return [
            {
                "name":    r.name,
                "revenue": float(D(r.revenue)),
                "count":   int(r.count),
            }
            for r in rows
        ]

    # ── Patient retention ──────────────────────────────────────────────────────

    async def patient_retention(self, branch_id: UUID) -> dict:
        """
        Segment patients into:
          new_this_month  — registered this month
          returning       — had appointment both last 30 days and before
          lapsed          — active but no appointment in 60+ days
        """
        today       = datetime.date.today()
        month_start = today.replace(day=1)
        cutoff_30   = today - datetime.timedelta(days=30)
        cutoff_60   = today - datetime.timedelta(days=60)

        new_this_month = await self._scalar(
            select(func.count()).select_from(Patient).where(
                Patient.branch_id == branch_id,
                Patient.is_active.is_(True),
                func.date(Patient.created_at) >= month_start,
            )
        )

        # Patients with at least one appointment in last 30 days
        recent_patient_ids = select(Appointment.patient_id.distinct()).where(
            Appointment.branch_id        == branch_id,
            Appointment.appointment_date >= cutoff_30,
        )

        # Patients with appointments before last 30 days
        old_patient_ids = select(Appointment.patient_id.distinct()).where(
            Appointment.branch_id        == branch_id,
            Appointment.appointment_date <  cutoff_30,
        )

        returning = await self._scalar(
            select(func.count(func.distinct(Appointment.patient_id))).where(
                Appointment.branch_id        == branch_id,
                Appointment.appointment_date >= cutoff_30,
                Appointment.patient_id.in_(old_patient_ids),
            )
        )

        # Lapsed: had an appointment more than 60 days ago but none since
        lapsed = await self._scalar(
            select(func.count(func.distinct(Patient.id))).where(
                Patient.branch_id == branch_id,
                Patient.is_active.is_(True),
                Patient.id.in_(old_patient_ids),
                Patient.id.notin_(recent_patient_ids),
            )
        )

        return {
            "new_this_month": int(new_this_month or 0),
            "returning":      int(returning or 0),
            "lapsed":         int(lapsed or 0),
        }

    # ── Utilisation heatmap ────────────────────────────────────────────────────

    async def utilisation_heatmap(
        self, branch_id: UUID, days: int = 90
    ) -> list[dict]:
        """
        Appointment counts grouped by day-of-week (0=Mon) and hour.
        Used to render a heatmap showing peak booking times.
        """
        # appointments.appointment_date is DATE — pass a date object, not a string
        from_date = datetime.date.today() - datetime.timedelta(days=days)

        result = await self._s.execute(
            select(
                extract("dow", Appointment.appointment_date).label("dow"),
                extract("hour", Appointment.start_time).label("hour"),
                func.count().label("count"),
            )
            .where(
                Appointment.branch_id        == branch_id,
                Appointment.appointment_date >= from_date,
                Appointment.status.notin_([
                    AppointmentStatus.CANCELLED,
                    AppointmentStatus.NO_SHOW,
                ]),
            )
            .group_by("dow", "hour")
            .order_by("dow", "hour")
        )
        rows = result.all()
        # Postgres DOW: 0=Sunday, convert to 0=Monday
        DOW_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        return [
            {
                "dow":   DOW_LABELS[max(0, int(r.dow or 0) - 1)],
                "hour":  int(r.hour or 0),
                "count": int(r.count),
            }
            for r in rows
        ]

    # ── CRM summary (S17-B) ───────────────────────────────────────────────────

    async def crm_summary(self, branch_id: UUID) -> dict:
        """Month-to-date lead pipeline pulse for the dashboard CRM tile:
        created / contacted / won / conversion %, unassigned count, and
        top 5 agents by won leads. Includes branch_id-NULL leads (national
        intake not yet routed) so the tile never hides pipeline."""
        from sqlalchemy import or_ as _or
        from app.db.models.lead import Lead, LeadStage

        today = datetime.date.today()
        month_start = datetime.datetime.combine(
            today.replace(day=1), datetime.time.min,
            tzinfo=datetime.timezone.utc,
        )
        scope = _or(Lead.branch_id == branch_id, Lead.branch_id.is_(None))

        row = (await self._s.execute(
            select(
                func.count().label("created"),
                func.count(Lead.first_contacted_at).label("contacted"),
                func.count(Lead.won_at).label("won"),
                func.count(Lead.lost_at).label("lost"),
            ).where(scope, Lead.created_at >= month_start)
        )).one()

        open_stages = (LeadStage.NEW, LeadStage.CONTACTED,
                       LeadStage.QUALIFIED, LeadStage.CONSULTED)
        unassigned = await self._scalar(
            select(func.count()).select_from(Lead).where(
                scope, Lead.owner_id.is_(None), Lead.stage.in_(open_stages))
        )

        top = (await self._s.execute(
            select(User.full_name, func.count().label("won"))
            .join(Lead, Lead.owner_id == User.id)
            .where(scope, Lead.won_at >= month_start)
            .group_by(User.full_name)
            .order_by(func.count().desc())
            .limit(5)
        )).all()

        created = int(row.created)
        won = int(row.won)
        return {
            "created_mtd":   created,
            "contacted_mtd": int(row.contacted),
            "won_mtd":       won,
            "lost_mtd":      int(row.lost),
            "conversion_pct": round((won / created) * 100, 1) if created else 0.0,
            "unassigned_open": int(unassigned),
            "top_agents": [{"name": n, "won": int(w)} for n, w in top],
        }

    # ── Helper ────────────────────────────────────────────────────────────────

    async def _scalar(self, stmt) -> object:
        result = await self._s.execute(stmt)
        return result.scalar_one_or_none() or 0
