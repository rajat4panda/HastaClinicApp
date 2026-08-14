"""
Campaign conversion attribution (S16-09).

Subscribes to INVOICE_FINALIZED. For each finalised invoice, looks back
at recent campaign enrollments for the patient and credits the invoice
to any enrollment within its campaign's attribution window.

Attribution rule (v1, last-touch within window)
-----------------------------------------------
For each finalised invoice with patient P:
  1. Find every CampaignEnrollment for P where:
       enrolled_at + attribution_window_days > invoice.finalized_at
       AND a SENT CampaignSend exists for the enrollment
  2. For each match, insert a CampaignConversion with
       attributed_value = invoice.total_amount
  3. The unique constraint on (enrollment_id, source_id, kind) prevents
     duplicate inserts if INVOICE_FINALIZED is re-fired.

This is "last-touch all-credit" — every active enrollment within window
gets credit. The reporting layer can dedupe to "first campaign that
touched" if the marketing team wants that view, but the raw audit table
stays generous so the analysis stays flexible.

Why a 14-day default window
---------------------------
HCOS specifies "AI Follow-up Sequence" for unconverted quotes with a
short feedback loop. 14 days is the typical aesthetic-clinic decision
cycle for higher-ticket treatments. Override per-campaign via
trigger_config.attribution_window_days.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.models.invoice import Invoice
from app.db.models.marketing import (
    CampaignConversion, CampaignEnrollment, CampaignSend, MarketingCampaign,
)
from app.events.types import EventName

logger = logging.getLogger(__name__)


DEFAULT_ATTRIBUTION_WINDOW_DAYS = 14


async def handle_invoice_finalized(
    envelope:         dict,
    session_factory:  Callable,
) -> None:
    payload     = envelope.get("payload") or {}
    invoice_id  = payload.get("invoice_id")
    patient_id  = payload.get("patient_id")
    branch_id   = envelope.get("branch_id") or payload.get("branch_id")
    if not (invoice_id and patient_id and branch_id):
        return

    try:
        inv_uuid  = UUID(invoice_id) if isinstance(invoice_id, str) else invoice_id
        pt_uuid   = UUID(patient_id) if isinstance(patient_id, str) else patient_id
        br_uuid   = UUID(branch_id)  if isinstance(branch_id, str)  else branch_id
    except (TypeError, ValueError):
        return

    async with session_factory() as session:
        try:
            invoice = await session.get(Invoice, inv_uuid)
            if invoice is None:
                return

            # Defensive: only attribute against a "real" finalised invoice
            # with a positive total. Refunds and zero-value invoices are
            # not conversions.
            total = float(invoice.total_amount or 0)
            if total <= 0:
                return
            finalized_at = invoice.finalized_at or invoice.created_at \
                           or datetime.now(timezone.utc)

            await _attribute_invoice(
                session,
                invoice_id   = inv_uuid,
                patient_id   = pt_uuid,
                branch_id    = br_uuid,
                amount       = total,
                finalized_at = finalized_at,
            )
            await session.commit()
        except Exception as e:
            logger.exception("conversion attribution failed: %s", e)
            await session.rollback()


async def _attribute_invoice(
    session,
    *,
    invoice_id:   UUID,
    patient_id:   UUID,
    branch_id:    UUID,
    amount:       float,
    finalized_at: datetime,
) -> int:
    """Insert CampaignConversion rows for every eligible enrollment.
    Returns the number of rows inserted."""

    # Step 1: find enrollments for this patient with at least one SENT
    # send. INNER JOIN to enforce the "engine actually messaged this
    # patient before they converted" rule. Without the join, a patient
    # who was enrolled but never sent (campaign paused mid-flight) would
    # still get credit.
    q = (
        select(
            CampaignEnrollment.id,
            CampaignEnrollment.campaign_id,
            CampaignEnrollment.enrolled_at,
            MarketingCampaign.trigger_config,
        )
        .join(
            CampaignSend,
            CampaignSend.enrollment_id == CampaignEnrollment.id,
        )
        .join(
            MarketingCampaign,
            MarketingCampaign.id == CampaignEnrollment.campaign_id,
        )
        .where(
            CampaignEnrollment.patient_id == patient_id,
            CampaignSend.status == "SENT",
            CampaignSend.sent_at <= finalized_at,
        )
        .distinct()
    )
    rows = (await session.execute(q)).all()
    if not rows:
        return 0

    inserted = 0
    for enrollment_id, campaign_id, enrolled_at, trigger_config in rows:
        window_days = int(
            (trigger_config or {}).get("attribution_window_days")
            or DEFAULT_ATTRIBUTION_WINDOW_DAYS
        )
        # The window is measured from enrolled_at (not from the first send),
        # which approximates "from the moment we started talking to them".
        # The two differ by ≤ a Beat tick, which is well below the window
        # granularity.
        cutoff = enrolled_at + timedelta(days=window_days)
        if finalized_at > cutoff:
            continue

        conv = CampaignConversion(
            enrollment_id           = enrollment_id,
            campaign_id             = campaign_id,
            patient_id              = patient_id,
            branch_id               = branch_id,
            kind                    = "INVOICE_FINALIZED",
            source_id               = invoice_id,
            occurred_at             = finalized_at,
            attributed_value        = amount,
            attribution_window_days = window_days,
        )
        session.add(conv)
        try:
            await session.flush()
            inserted += 1
        except IntegrityError:
            # Unique constraint hit — already attributed. Reset session
            # state and continue with the next enrollment.
            await session.rollback()
            return inserted

    return inserted


def register(dispatcher) -> None:
    dispatcher.subscribe(EventName.INVOICE_FINALIZED, handle_invoice_finalized)
