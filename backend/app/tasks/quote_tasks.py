"""
app/tasks/quote_tasks.py — S7

Tasks:
  generate_quote_pdf(quote_id)
    → Loads quote + items from DB
    → Renders app/templates/quote.html via Jinja2
    → Generates PDF with WeasyPrint
    → Writes to /app/uploads/quotes/{quote_id}.pdf
    → Updates quote.pdf_url in DB

  send_quote_whatsapp(quote_id)
    → Waits for the PDF to be ready (retries up to 3 times at 30s intervals)
    → Sends MessagePayload via CommsService.dispatch (WABA → SMS → email)
    → Redis dedup key prevents duplicate sends for 72h

  expire_quotes()
    → Periodic (daily 03:00 IST) — walks SENT/VIEWED quotes whose
      valid_until has passed and flips them to EXPIRED. Idempotent.

Patterns mirror app/tasks/pdf_tasks.py (P3-13 / P3-14).
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from datetime import datetime, timezone
from uuid import UUID

from app.worker import celery_app

logger = logging.getLogger(__name__)

UPLOADS_DIR    = Path("/app/uploads/quotes")
TEMPLATE_NAME  = "quote.html"


def _run(coro):
    """Run an async coroutine from a sync Celery task."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _fmt_rupee(v) -> str:
    return f"₹{float(v):,.2f}"


def _public_base_url() -> str:
    """First entry from CORS_ORIGINS is the canonical frontend URL.
    Falls back to localhost:3000 for local dev."""
    from app.core.config import settings
    origins = settings.cors_origins
    return origins[0] if origins else "http://localhost:3000"


# ── PDF generation ──────────────────────────────────────────────────────────


@celery_app.task(
    name="app.tasks.quote_tasks.generate_quote_pdf",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    queue="pdf_gen",
)
def generate_quote_pdf(self, quote_id: str) -> str | None:
    """Render the quote as a PDF. Idempotent — overwrites any existing
    file at the destination path."""
    return _run(_generate_pdf_async(self, quote_id))


async def _generate_pdf_async(task, quote_id: str) -> str | None:
    from jinja2 import Environment, FileSystemLoader
    from weasyprint import HTML
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.core.database import AsyncSessionLocal
    from app.db.models.branch import Branch
    from app.db.models.lead import Lead
    from app.db.models.patient import Patient
    from app.db.models.quote import Quote
    from app.db.models.user import User

    try:
        async with AsyncSessionLocal() as session:
            stmt = (
                select(Quote)
                .where(Quote.id == UUID(quote_id))
                .options(selectinload(Quote.items))
            )
            quote = (await session.execute(stmt)).scalar_one_or_none()
            if quote is None:
                logger.error("quote_tasks: quote %s not found — skipping", quote_id)
                return None

            # Hydrate the human-readable bits the template needs.
            branch  = await session.get(Branch, quote.branch_id)
            doctor  = (await session.get(User, quote.doctor_id)
                       if quote.doctor_id else None)
            patient = (await session.get(Patient, quote.patient_id)
                       if quote.patient_id else None)
            lead    = (await session.get(Lead, quote.lead_id)
                       if quote.lead_id else None)

            # Prefer Patient identity over Lead — patients carry better data.
            if patient is not None:
                customer_name  = f"{patient.first_name} {patient.last_name}".strip()
                customer_phone = patient.phone
                customer_email = patient.email
            elif lead is not None:
                customer_name  = lead.full_name
                customer_phone = lead.phone
                customer_email = lead.email
            else:
                customer_name = customer_phone = customer_email = None

            # Construct the public accept URL. PDF only embeds it when
            # the quote is SENT or later — DRAFT PDFs (preview) don't
            # leak the token.
            accept_url = None
            if quote.accept_token and quote.status.value in (
                "SENT", "VIEWED", "ACCEPTED",
            ):
                accept_url = f"{_public_base_url()}/quote/accept/{quote.accept_token}"

            context = {
                "quote_number":    quote.quote_number,
                "title":           quote.title,
                "quote_date":      quote.created_at.strftime("%d %b %Y"),
                "valid_until":     quote.valid_until.strftime("%d %b %Y"),
                "status":          quote.status.value,
                "branch_name":     branch.name if branch else "",
                "branch_address":  branch.address if branch else "",
                "branch_phone":    branch.phone if branch else "",
                "branch_gstin":    branch.gstin if branch else "",
                "doctor_name":     (f"Dr. {doctor.full_name}"
                                    if doctor and doctor.full_name else None),
                "customer_name":   customer_name,
                "customer_phone":  customer_phone,
                "customer_email":  customer_email,
                "line_items": [
                    {
                        "description":  it.description,
                        "hsn_sac_code": it.hsn_sac_code,
                        "quantity":     it.quantity,
                        "unit_price":   it.unit_price,
                        "discount_pct": it.discount_pct,
                        "tax_pct":      it.tax_pct,
                        "line_total":   it.line_total,
                    }
                    for it in quote.items
                ],
                "subtotal":        quote.subtotal,
                "discount_amount": quote.discount_amount,
                "tax_amount":      quote.tax_amount,
                "total":           quote.total,
                "currency":        quote.currency,
                "notes":           quote.notes,
                "terms":           quote.terms,
                "accept_url":      accept_url,
                "generated_at":    datetime.now(timezone.utc).strftime(
                    "%d %b %Y %H:%M UTC"
                ),
            }

            templates_dir = Path(__file__).parent.parent / "templates"
            env  = Environment(loader=FileSystemLoader(str(templates_dir)))
            template = env.get_template(TEMPLATE_NAME)
            html_content = template.render(**context)

            UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
            out_path = UPLOADS_DIR / f"{quote_id}.pdf"
            HTML(string=html_content,
                 base_url=str(templates_dir)).write_pdf(str(out_path))

            quote.pdf_url = f"/api/v1/quotes/{quote_id}/pdf-file"
            await session.commit()

            logger.info("quote_tasks: PDF generated for quote %s → %s",
                        quote_id, out_path)
            return str(out_path)

    except Exception as exc:
        logger.exception("quote_tasks: error generating PDF for %s", quote_id)
        raise task.retry(exc=exc)


# ── WhatsApp share ──────────────────────────────────────────────────────────


@celery_app.task(
    name="app.tasks.quote_tasks.send_quote_whatsapp",
    bind=True,
    max_retries=4,           # one extra retry vs invoice — quote PDFs include more layout
    default_retry_delay=30,
    queue="reminders",
)
def send_quote_whatsapp(
    self,
    quote_id: str,
    staff_message: str | None = None,
) -> None:
    """
    Send the quote to the customer via WhatsApp / SMS / email
    (in that priority order via CommsService.dispatch).

    Retries every 30s up to 4 times if the PDF isn't generated yet.
    A Redis dedup key prevents double-sends for 72h.
    """
    return _run(_send_whatsapp_async(self, quote_id, staff_message))


async def _send_whatsapp_async(task, quote_id: str,
                                staff_message: str | None) -> None:
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.comms.service import CommsService
    from app.comms.templates import quote_share
    from app.core.database import AsyncSessionLocal
    from app.core.redis_client import get_redis_pool
    from app.db.models.branch import Branch
    from app.db.models.lead import Lead
    from app.db.models.patient import Patient
    from app.db.models.quote import Quote

    async with AsyncSessionLocal() as session:
        redis = await get_redis_pool()

        try:
            stmt = (
                select(Quote)
                .where(Quote.id == UUID(quote_id))
                .options(selectinload(Quote.items))
            )
            quote = (await session.execute(stmt)).scalar_one_or_none()
            if quote is None:
                logger.error("quote_tasks: quote %s not found", quote_id)
                return

            # Redis dedup — don't send twice. 72h matches the invoice
            # pattern so a manual re-send window matches operator
            # expectations.
            dedup_key = f"quote_whatsapp_sent:{quote_id}"
            if await redis.exists(dedup_key):
                logger.info("quote_tasks: WhatsApp already sent for quote %s",
                            quote_id)
                return

            # Wait for PDF — share message links to the public accept
            # page, but having a generated PDF means the email channel
            # can attach it later.
            if not quote.pdf_url:
                logger.warning(
                    "quote_tasks: PDF not ready for quote %s — retrying",
                    quote_id,
                )
                raise task.retry(
                    exc=RuntimeError("PDF not yet generated"),
                    countdown=30,
                )

            # Resolve customer identity & contact details.
            patient = (await session.get(Patient, quote.patient_id)
                       if quote.patient_id else None)
            lead    = (await session.get(Lead, quote.lead_id)
                       if quote.lead_id else None)
            branch  = await session.get(Branch, quote.branch_id)

            if patient is not None:
                customer_name  = f"{patient.first_name} {patient.last_name}".strip()
                customer_phone = patient.phone
                customer_email = patient.email
            elif lead is not None:
                customer_name  = lead.full_name
                customer_phone = lead.phone
                customer_email = lead.email
            else:
                logger.error("quote_tasks: quote %s has no customer", quote_id)
                return

            if not customer_phone and not customer_email:
                logger.error(
                    "quote_tasks: quote %s has no contact channel — skip",
                    quote_id,
                )
                return

            # Build the public URL the customer will tap.
            accept_url = (
                f"{_public_base_url()}/quote/accept/{quote.accept_token}"
            )

            payload = quote_share(
                customer_name = customer_name or "there",
                clinic_name   = branch.name if branch else "HASTA",
                quote_number  = quote.quote_number,
                title         = quote.title,
                total_amount  = _fmt_rupee(quote.total),
                valid_until   = quote.valid_until.strftime("%d %b %Y"),
                accept_url    = accept_url,
                staff_message = staff_message,
            )

            comms = CommsService()
            result = await comms.dispatch(
                payload    = payload,
                to_phone   = customer_phone,
                to_email   = customer_email,
                to_name    = customer_name or "",
                branch_id  = str(quote.branch_id) if quote.branch_id else None,
                prefer_email = False,    # WABA first — same as appointment reminders
            )
            if result and getattr(result, "success", False):
                logger.info(
                    "quote_tasks: dispatched quote %s via %s",
                    quote_id, getattr(result, "channel", "?"),
                )
                # Set dedup AFTER successful send so a transient failure
                # remains retryable.
                await redis.setex(dedup_key, 60 * 60 * 72, "1")
            else:
                logger.warning(
                    "quote_tasks: dispatch returned no success for quote %s",
                    quote_id,
                )

        except task.MaxRetriesExceededError:
            logger.error(
                "quote_tasks: exceeded retries for quote %s", quote_id
            )
        except Exception as exc:
            logger.exception("quote_tasks: unexpected error for quote %s",
                             quote_id)
            raise task.retry(exc=exc)


# ── Daily expiry sweep ──────────────────────────────────────────────────────


@celery_app.task(
    name="app.tasks.quote_tasks.expire_quotes",
    bind=False,
    queue="default",
)
def expire_quotes() -> dict:
    """
    Walk SENT/VIEWED quotes whose valid_until is in the past and flip
    them to EXPIRED. Idempotent — the state-machine guard inside
    QuoteService prevents double-expiry.

    Returns a small dict for the result backend so flower or the
    admin API can surface the run summary.
    """
    return _run(_expire_async())


async def _expire_async() -> dict:
    from app.core.database import AsyncSessionLocal
    from app.services.quote_service import QuoteService

    async with AsyncSessionLocal() as session:
        svc = QuoteService(session)
        n = await svc.expire_due()
    logger.info("quote_tasks: expired %d quotes", n)
    return {"expired": n,
            "at": datetime.now(timezone.utc).isoformat()}
