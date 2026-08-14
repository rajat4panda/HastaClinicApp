"""Recommendation conversion-tracking handler — S15-05.

Subscribes to ``INVOICE_FINALIZED``. When an invoice finalises, we
walk the buyer's open/snoozed recommendations and stamp any that the
invoice satisfies as CONVERTED.

This is the only way the engine learns whether its recommendations
worked. Conversion-tracking is the feedback signal.

Why subscribe at FINALIZED, not PAID
------------------------------------
A finalised invoice with a 50%-deposit payment that later goes unpaid
still represents an intent-to-buy: the patient agreed to the
recommendation, that's the conversion signal. Reading payment status
is a separate question. If we waited for full payment, we'd lose
visibility on the bulk of EMI invoices.
"""
from __future__ import annotations

import logging
from typing import Callable
from uuid import UUID

from app.events.types import EventName

logger = logging.getLogger(__name__)


async def handle_invoice_finalized(envelope: dict, session_factory: Callable) -> None:
    payload = envelope.get("payload") or {}
    invoice_id = payload.get("invoice_id")
    if not invoice_id:
        return

    # Lazy import to keep test isolation clean — mirrors the incentives handler.
    from app.services.recommendation_service import RecommendationService

    async with session_factory() as session:
        svc = RecommendationService(session)
        try:
            converted = await svc.handle_invoice_finalized(UUID(invoice_id))
        except Exception as exc:                                  # noqa: BLE001
            logger.exception(
                "Recommendation conversion-tracking failed for invoice %s: %s",
                invoice_id, exc,
            )
            return
        await session.commit()
        if converted:
            logger.info(
                "Marked %d recommendation(s) CONVERTED from invoice %s",
                converted, invoice_id,
            )


def register(dispatcher) -> None:
    dispatcher.subscribe(EventName.INVOICE_FINALIZED, handle_invoice_finalized)
