"""
app/tasks/pdf_tasks.py — P3-13 / P3-14

Tasks:
  generate_invoice_pdf(invoice_id)
    → Loads invoice from DB
    → Renders app/templates/invoice.html via Jinja2
    → Generates PDF with WeasyPrint
    → Writes to /app/uploads/invoices/{invoice_id}.pdf
    → Updates invoice.pdf_url in DB

  send_invoice_whatsapp(invoice_id)
    → Waits for PDF to be ready (retries up to 3 times at 30s intervals)
    → Sends WhatsApp message via CommsService with PDF link
    → Logs delivery status

Both tasks are safe to retry — PDF generation is idempotent (overwrites if
file already exists), and CommsService deduplicates by Redis key.
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from app.worker import celery_app

logger = logging.getLogger(__name__)

UPLOADS_DIR   = Path("/app/uploads/invoices")
TEMPLATE_NAME = "invoice.html"


def _run(coro):
    """Run an async coroutine from a sync Celery task."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _fmt_rupee(v: float) -> str:
    return f"₹{v:,.2f}"


# ── P3-13: PDF generation ─────────────────────────────────────────────────────

@celery_app.task(
    name="app.tasks.pdf_tasks.generate_invoice_pdf",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    queue="pdf_gen",
)
def generate_invoice_pdf(self, invoice_id: str) -> str | None:
    """
    Render the invoice as a PDF and persist it.
    Returns the local file path on success.
    Retries up to 3 times at 30-second intervals on any error.
    """
    return _run(_generate_pdf_async(self, invoice_id))


async def _generate_pdf_async(task, invoice_id: str) -> str | None:
    from jinja2 import Environment, FileSystemLoader
    from weasyprint import HTML

    from app.billing.service import BillingService
    from app.core.database import AsyncSessionLocal

    try:
        async with AsyncSessionLocal() as session:
            svc = BillingService(session)
            # Load invoice without branch restriction (background task, no user context)
            invoice = await svc.repo.get_invoice_by_id(UUID(invoice_id))
            if not invoice:
                logger.error("pdf_tasks: invoice %s not found — skipping", invoice_id)
                return None

            # Build template context from InvoiceResponse shape
            inv_resp = svc._to_invoice(invoice)

            context = {
                "invoice_number":   inv_resp.invoiceNumber,
                "invoice_date":     inv_resp.invoiceDate,
                "due_date":         inv_resp.dueDate,
                "status":           inv_resp.status.value.upper(),
                "branch_name":      inv_resp.branchName,
                "branch_address":   None,
                "branch_phone":     None,
                "branch_gstin":     None,
                "patient_name":     inv_resp.patientName,
                "patient_phone":    inv_resp.patientPhone,
                "patient_hac":      None,
                "doctor_name":      inv_resp.doctorName,
                "appointment_date": None,
                "line_items":       [item.model_dump() for item in inv_resp.lineItems],
                "subtotal":         inv_resp.subtotal,
                "total_discount":   inv_resp.totalDiscount,
                "total_taxable":    inv_resp.totalTaxable,
                "total_cgst":       inv_resp.totalCgst,
                "total_sgst":       inv_resp.totalSgst,
                "total_igst":       inv_resp.totalIgst,
                "grand_total":      inv_resp.grandTotal,
                "amount_paid":      inv_resp.amountPaid,
                "amount_due":       inv_resp.amountDue,
                "payments": [
                    {
                        "date":      p.capturedAt[:10] if p.capturedAt else "",
                        "mode":      p.mode,
                        "reference": p.gatewayRef,
                        "amount":    p.amount,
                    }
                    for p in inv_resp.payments
                ],
                "notes":             inv_resp.notes,
                "terms_conditions":  inv_resp.termsConditions,
                "generated_at":      datetime.now(timezone.utc).strftime("%d %b %Y %H:%M UTC"),
            }

            # Render HTML
            templates_dir = Path(__file__).parent.parent / "templates"
            env = Environment(loader=FileSystemLoader(str(templates_dir)))
            template = env.get_template(TEMPLATE_NAME)
            html_content = template.render(**context)

            # Generate PDF
            UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
            out_path = UPLOADS_DIR / f"{invoice_id}.pdf"
            HTML(string=html_content, base_url=str(templates_dir)).write_pdf(str(out_path))

            # Update invoice record with PDF URL
            pdf_url = f"/api/v1/invoices/{invoice_id}/pdf-file"
            invoice.pdf_url = pdf_url
            await session.commit()

            logger.info("pdf_tasks: PDF generated for invoice %s → %s", invoice_id, out_path)
            return str(out_path)

    except Exception as exc:
        logger.exception("pdf_tasks: error generating PDF for %s", invoice_id)
        raise task.retry(exc=exc)


# ── P3-14: WhatsApp invoice share ─────────────────────────────────────────────

@celery_app.task(
    name="app.tasks.pdf_tasks.send_invoice_whatsapp",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    queue="reminders",
)
def send_invoice_whatsapp(self, invoice_id: str) -> None:
    """
    Send the finalized invoice to the patient via WhatsApp.

    If the PDF has not been generated yet, retries at 30-second intervals
    (up to 3 times).  After the first retry the PDF should exist.
    """
    return _run(_send_whatsapp_async(self, invoice_id))


async def _send_whatsapp_async(task, invoice_id: str) -> None:
    from app.billing.service import BillingService
    from app.comms.service import CommsService
    from app.comms.templates import payment_receipt
    from app.core.database import AsyncSessionLocal
    from app.core.redis_client import get_redis_pool

    async with AsyncSessionLocal() as session:
        redis = await get_redis_pool()

        try:
            svc = BillingService(session)
            invoice = await svc.repo.get_invoice_by_id(UUID(invoice_id))
            if not invoice:
                logger.error("pdf_tasks: invoice %s not found", invoice_id)
                return

            # Redis dedup — don't send twice for the same invoice
            dedup_key = f"invoice_whatsapp_sent:{invoice_id}"
            if await redis.exists(dedup_key):
                logger.info("pdf_tasks: WhatsApp already sent for invoice %s", invoice_id)
                return

            inv_resp = svc._to_invoice(invoice)

            # Check PDF is ready (may still be generating)
            if not invoice.pdf_url:
                logger.warning(
                    "pdf_tasks: PDF not ready for invoice %s — retrying", invoice_id
                )
                raise task.retry(
                    exc=RuntimeError("PDF not yet generated"),
                    countdown=30,
                )

            # Build the message using the payment_receipt template
            comms  = CommsService(redis)
            amount = _fmt_rupee(inv_resp.grandTotal)
            msg    = payment_receipt(
                patient_name   = inv_resp.patientName,
                clinic_name    = inv_resp.branchName,
                invoice_number = inv_resp.invoiceNumber,
                amount         = amount,
                receipt_number = None,
                date_str       = inv_resp.invoiceDate,
            )

            phone = inv_resp.patientPhone
            if phone:
                await comms.send_whatsapp(to=phone, payload=msg)
                logger.info(
                    "pdf_tasks: WhatsApp invoice sent to %s for invoice %s",
                    phone, invoice_id,
                )

            # Mark as sent for 72h to prevent duplicates
            await redis.setex(dedup_key, 60 * 60 * 72, "1")

        except task.MaxRetriesExceededError:
            logger.error(
                "pdf_tasks: exceeded retries sending WhatsApp for invoice %s", invoice_id
            )
        except Exception as exc:
            logger.exception(
                "pdf_tasks: unexpected error for invoice %s", invoice_id
            )
            raise task.retry(exc=exc)
