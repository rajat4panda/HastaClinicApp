"""
Customer progress endpoint — S11-01.

Read-only: a customer can view their own progress timeline + goal, but
cannot record measurements (those originate from the staff app or, in a
later sprint, a vetted device integration).

Routes:
  GET /api/v1/customer/progress/trend?days=90
  GET /api/v1/customer/progress/goal      (active goal only)

Why no measurement POST from the customer app yet
-------------------------------------------------
Customer self-reports are valuable but introduce data-quality concerns:
a customer might enter weight in pounds, mis-key a digit, or report at
an unusual time of day. Phase 8B adds a vetted self-report flow with
validation prompts. Phase 8A (this sprint) keeps the customer view
strictly read-only to avoid contaminating the trend with bad data.

Aggregation across linked patients
----------------------------------
A customer (P1-07) can be linked to multiple Patient rows across
branches. For progress, we use the *primary* linked patient — the one
the customer started with. Showing combined trends across patient
records would mix histories that the clinic treats separately. If the
customer has no linked patient, we return an empty timeline rather
than 404 — same pattern as the wallet endpoint.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.customer.deps import get_current_customer
from app.core.database import get_db
from app.db.models.customer import Customer
from app.db.models.customer_patient import CustomerPatient
from app.schemas.progress import GoalOut, TrendResponse
from app.services.progress_service import ProgressService


router = APIRouter(prefix="/customer/progress", tags=["customer-progress"])


async def _primary_patient_id(
    customer: Customer,
    db: AsyncSession,
):
    """Return the customer's primary linked patient_id, or None.

    "Primary" = the first link by created_at. Matches the wallet
    endpoint's behaviour for cross-branch customers.
    """
    stmt = (
        select(CustomerPatient.patient_id)
        .where(CustomerPatient.customer_id == customer.id)
        .order_by(CustomerPatient.created_at.asc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


@router.get(
    "/trend",
    response_model=TrendResponse,
    summary="Customer's own progress trend over a window",
)
async def my_trend(
    days: int = Query(default=90, ge=7, le=365),
    customer: Customer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
) -> TrendResponse:
    pid = await _primary_patient_id(customer, db)
    if pid is None:
        # Empty timeline — same contract as the wallet endpoint.
        from datetime import date, timedelta
        today = date.today()
        return TrendResponse.model_validate({
            "patient_id":   customer.id,   # surfaces the customer id as a placeholder
            "window_start": today - timedelta(days=days),
            "window_end":   today,
            "points":  [],
            "summary": {
                "first_weight_kg": None, "last_weight_kg": None,
                "weight_delta_kg": None, "weight_delta_pct": None,
                "sessions_attended": 0, "sessions_scheduled": 0,
                "adherence_pct": None, "goal_progress_pct": None,
            },
            "active_goal": None,
        })

    svc = ProgressService(db)
    data = await svc.compute_trend(pid, window_days=days)
    return TrendResponse.model_validate(data)


@router.get(
    "/goal",
    response_model=GoalOut | None,
    summary="Customer's currently active goal, or null",
)
async def my_goal(
    customer: Customer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
) -> GoalOut | None:
    pid = await _primary_patient_id(customer, db)
    if pid is None:
        return None
    svc = ProgressService(db)
    goal = await svc.get_active_goal(pid)
    return GoalOut.model_validate(goal) if goal else None
