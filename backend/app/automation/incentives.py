"""Staff incentive accrual/reversal handler — S14-03.

Subscribes to two domain events:

  INVOICE_FINALIZED   → IncentiveService.accrue_for_invoice
  INVOICE_REFUNDED    → IncentiveService.reverse_for_invoice

Unlike progress_alerts or lead_hot, this handler does NOT bridge into
the rule engine — commission is an accounting computation, not a
customer-comms trigger. It writes the events table directly. Branch
manager notifications (e.g. "your top therapist just crossed ₹50k")
become a separate handler in S14.5 if usage shows demand.

About INVOICE_REFUNDED
----------------------
The existing PaymentIntent service logs ``payment_intent.refunded``
locally but does not publish a domain event for it (P2 didn't need
one). S14 introduces ``INVOICE_REFUNDED`` as a proper EventName
member and patches the PaymentIntent service to publish it when an
intent's parent invoice is refunded. Without this event, the
reversal pathway would be unreachable.

Partial refunds (S14.5 territory) will need richer signalling — the
event payload would need to specify which lines or amounts were
refunded. For now we treat any refund event as "reverse the full
accrual" and document the limitation.
"""
from __future__ import annotations

import logging
from typing import Callable
from uuid import UUID

from app.events.types import EventName

logger = logging.getLogger(__name__)


async def handle_invoice_finalized(envelope: dict, session_factory: Callable) -> None:
    """Run accrual when an invoice is finalized."""
    payload = envelope.get("payload") or {}
    invoice_id = payload.get("invoice_id")
    if not invoice_id:
        logger.warning("invoice.finalized event missing invoice_id (event_id=%s)",
                       envelope.get("event_id"))
        return

    # Lazy imports for test isolation — mirrors the progress/lead handlers.
    from app.services.incentive_service import IncentiveService, NoActiveRuleError

    async with session_factory() as session:
        svc = IncentiveService(session)
        try:
            events = await svc.accrue_for_invoice(UUID(invoice_id))
        except NoActiveRuleError as exc:
            logger.warning(
                "Skipping commission accrual for invoice %s: %s",
                invoice_id, exc,
            )
            return
        except Exception as exc:                                      # noqa: BLE001
            logger.exception(
                "Commission accrual failed for invoice %s: %s",
                invoice_id, exc,
            )
            return

        await session.commit()
        if events:
            logger.info(
                "Accrued %d commission events for invoice %s", len(events), invoice_id,
            )


async def handle_invoice_refunded(envelope: dict, session_factory: Callable) -> None:
    """Reverse accruals when an invoice is refunded."""
    payload = envelope.get("payload") or {}
    invoice_id = payload.get("invoice_id")
    if not invoice_id:
        logger.warning(
            "invoice.refunded event missing invoice_id (event_id=%s)",
            envelope.get("event_id"),
        )
        return

    from app.services.incentive_service import IncentiveService

    async with session_factory() as session:
        svc = IncentiveService(session)
        try:
            reversals = await svc.reverse_for_invoice(UUID(invoice_id))
        except Exception as exc:                                      # noqa: BLE001
            logger.exception(
                "Commission reversal failed for invoice %s: %s",
                invoice_id, exc,
            )
            return

        await session.commit()
        if reversals:
            logger.info(
                "Reversed %d commission events for invoice %s",
                len(reversals), invoice_id,
            )


def register(dispatcher) -> None:
    """Subscribe to invoice lifecycle events.

    Called from ``automation/event_handlers.py`` sibling-registration
    block.
    """
    dispatcher.subscribe(EventName.INVOICE_FINALIZED, handle_invoice_finalized)
    dispatcher.subscribe(EventName.INVOICE_REFUNDED,  handle_invoice_refunded)
