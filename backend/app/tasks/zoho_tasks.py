"""
app/tasks/zoho_tasks.py — Step 15

Celery tasks:

  sync_paid_invoices()          — every 15 min: find PAID invoices with
                                   zoho_sync_status=PENDING and push them
  retry_failed_zoho_syncs()     — every 15 min: retry RETRY-status log entries
  sync_invoice_task(invoice_id) — one-off task triggered after payment recorded
  sync_contact_task(patient_id) — one-off task triggered after patient created
"""
from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from app.worker import celery_app

logger = logging.getLogger(__name__)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# ── One-off tasks (triggered from billing/patient service) ────────────────────

@celery_app.task(
    name="app.tasks.zoho_tasks.sync_invoice_task",
    bind=True, max_retries=3, default_retry_delay=120,
)
def sync_invoice_task(self, invoice_id: str):
    """Sync a single invoice to Zoho Books after payment. Includes payment sync."""
    return _run_async(_sync_invoice_async(UUID(invoice_id)))


async def _sync_invoice_async(invoice_id: UUID) -> dict:
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.zoho.service import ZohoSyncService
    from sqlalchemy import select
    from app.db.models.invoice import Invoice
    from app.db.models.payment import Payment, PaymentStatus

    async with async_session_factory() as session:
        svc = ZohoSyncService(session)

        # Sync invoice first
        inv_log = await svc.sync_invoice(invoice_id)
        logger.info("Invoice %s sync: %s", invoice_id, inv_log.status.value)

        # Sync all successful payments for this invoice
        result = await session.execute(
            select(Payment).where(
                Payment.invoice_id == invoice_id,
                Payment.status     == PaymentStatus.SUCCESS,
            )
        )
        payments = result.scalars().all()
        pmt_results = []
        for pmt in payments:
            pmt_log = await svc.sync_payment(pmt.id)
            pmt_results.append({"payment_id": str(pmt.id), "status": pmt_log.status.value})

        return {
            "invoice_id":  str(invoice_id),
            "invoice_sync": inv_log.status.value,
            "payment_syncs": pmt_results,
        }


@celery_app.task(
    name="app.tasks.zoho_tasks.sync_contact_task",
    bind=True, max_retries=3, default_retry_delay=60,
)
def sync_contact_task(self, patient_id: str):
    """Sync a newly registered patient to Zoho Books as a contact."""
    return _run_async(_sync_contact_async(UUID(patient_id)))


async def _sync_contact_async(patient_id: UUID) -> dict:
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.zoho.service import ZohoSyncService

    async with async_session_factory() as session:
        svc     = ZohoSyncService(session)
        log     = await svc.sync_contact(patient_id)
        return {"patient_id": str(patient_id), "status": log.status.value, "zoho_id": log.zoho_id}


# ── Periodic tasks ────────────────────────────────────────────────────────────

@celery_app.task(
    name="app.tasks.zoho_tasks.sync_paid_invoices",
    bind=True, max_retries=2, default_retry_delay=60,
)
def sync_paid_invoices(self):
    """
    Periodic: find PAID invoices not yet synced to Zoho and push them.
    Runs every 15 minutes.
    """
    return _run_async(_sync_paid_invoices_async())


async def _sync_paid_invoices_async() -> dict:
    from sqlalchemy import select
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.zoho.service import ZohoSyncService
    from app.db.models.invoice import Invoice, InvoiceStatus

    synced = 0
    failed = 0

    async with async_session_factory() as session:
        result = await session.execute(
            select(Invoice).where(
                Invoice.status == InvoiceStatus.PAID,
                Invoice.zoho_invoice_id.is_(None),   # not yet synced
            ).limit(50)
        )
        invoices = result.scalars().all()
        svc = ZohoSyncService(session)

        for invoice in invoices:
            try:
                log = await svc.sync_invoice(invoice.id)
                if log.status.value == "SUCCESS":
                    synced += 1
                else:
                    failed += 1
            except Exception as exc:
                logger.exception("Failed to sync invoice %s", invoice.id)
                failed += 1

    logger.info("sync_paid_invoices: synced=%d failed=%d", synced, failed)
    return {"synced": synced, "failed": failed}


@celery_app.task(
    name="app.tasks.zoho_tasks.retry_failed_zoho_syncs",
    bind=True, max_retries=2,
)
def retry_failed_zoho_syncs(self):
    """
    Periodic: retry all RETRY-status sync log entries.
    Runs every 15 minutes, up to MAX_RETRY_ATTEMPTS per record.
    """
    return _run_async(_retry_async())


async def _retry_async() -> dict:
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.zoho.service import ZohoSyncService

    async with async_session_factory() as session:
        svc    = ZohoSyncService(session)
        counts = await svc.retry_failed()

    logger.info("retry_failed_zoho_syncs: %s", counts)
    return counts
