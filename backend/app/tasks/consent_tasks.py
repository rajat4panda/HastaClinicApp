"""
Consent PDF rendering + catch-up sweep — P3-16.

Tasks
-----
generate_consent_pdf(consent_id)
    Renders the consent's ``body_html`` into a PDF using ``consent.html``
    and WeasyPrint, embeds the signature image as a data URL, writes the
    PDF to the shared uploads volume, computes SHA-256, and updates the
    row via ``ConsentRepository.set_pdf_url``. The DB trigger
    (migration 046) enforces that this write can only happen once.

sweep_unrendered_consents()
    Catch-up sweep for consents that got committed to Postgres but whose
    Celery enqueue failed (broker down during POST, worker crashed
    mid-render, etc.). Runs every 10 minutes from Celery Beat. Safe to
    run concurrently — the set-once trigger makes duplicate renders a
    no-op instead of corruption.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

from app.worker import celery_app


logger = logging.getLogger(__name__)

UPLOADS_ROOT  = Path(os.getenv("UPLOADS_DIR", "/app/uploads"))
CONSENTS_DIR  = UPLOADS_ROOT / "consents"
TEMPLATE_NAME = "consent.html"

_KIND_DISPLAY = {
    "GENERAL_INTAKE":  "General intake consent",
    "LASER":           "Laser treatment consent",
    "INJECTABLES":     "Injectables consent",
    "CHEMICAL_PEEL":   "Chemical peel consent",
    "SURGICAL":        "Surgical consent",
    "DENTAL":          "Dental procedure consent",
    "PHOTOGRAPHY":     "Clinical photography consent",
    "MINOR_GUARDIAN":  "Guardian consent (minor)",
    "DATA_PROCESSING": "Data processing consent",
    "OTHER":           "Consent record",
}


def _run(coro):
    """Run an async coroutine from a sync Celery task."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# ── generate_consent_pdf ──────────────────────────────────────────────────────


@celery_app.task(
    name="app.tasks.consent_tasks.generate_consent_pdf",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    queue="pdf_gen",
)
def generate_consent_pdf(self, consent_id: str) -> str | None:
    """Render the immutable consent PDF. Retries 3× at 30 s intervals."""
    return _run(_generate_pdf_async(self, consent_id))


async def _generate_pdf_async(task, consent_id: str) -> str | None:
    from jinja2 import Environment, FileSystemLoader
    from weasyprint import HTML

    from app.core.database import AsyncSessionLocal
    from app.db.models.branch import Branch
    from app.db.models.patient import Patient
    from app.db.models.patient_consent import PatientConsent
    from app.db.models.user import User

    try:
        async with AsyncSessionLocal() as session:
            consent = (await session.execute(
                select(PatientConsent).where(PatientConsent.id == UUID(consent_id))
            )).scalar_one_or_none()
            if not consent:
                logger.error("consent_tasks: consent %s not found — skipping", consent_id)
                return None

            if consent.pdf_url:
                # Immutability trigger will reject a second write — short-circuit.
                logger.info("consent_tasks: consent %s already rendered", consent_id)
                return None

            patient = (await session.execute(
                select(Patient).where(Patient.id == consent.patient_id)
            )).scalar_one_or_none()
            branch = (await session.execute(
                select(Branch).where(Branch.id == consent.branch_id)
            )).scalar_one_or_none()
            signed_by = None
            if consent.signed_by_user_id:
                signed_by = (await session.execute(
                    select(User).where(User.id == consent.signed_by_user_id)
                )).scalar_one_or_none()

            # Encode the on-disk signature as a data URL so WeasyPrint does
            # not have to resolve a network URL — keeps the renderer
            # deterministic and offline-capable.
            sig_src = _signature_data_url(consent.id)

            signed_at_display = consent.signed_at.astimezone(timezone.utc).strftime(
                "%d %b %Y · %H:%M UTC"
            )
            rendered_at_display = datetime.now(timezone.utc).strftime(
                "%d %b %Y · %H:%M UTC"
            )

            context = {
                "consent_id_full":          str(consent.id),
                "consent_id_short":         str(consent.id)[:8].upper(),
                "branch_name":              branch.name    if branch else "HASTA Clinic",
                "branch_address":           branch.address if branch else None,
                "branch_phone":             branch.phone   if branch else None,
                "patient_name":             consent.patient_name_at_signing,
                "patient_name_at_signing":  consent.patient_name_at_signing,
                "patient_hac":              patient.hac_code if patient else None,
                "patient_phone":            patient.phone    if patient else None,
                "treatment_label":          consent.treatment_label,
                "kind_display":             _KIND_DISPLAY.get(
                    consent.kind, consent.kind.replace("_", " ").title()
                ),
                "body_html":                consent.body_html,
                "signature_src":            sig_src,
                "signed_by_name":           signed_by.full_name if signed_by else None,
                "signed_at_display":        signed_at_display,
                "ip_address":               consent.ip_address,
                "rendered_at_display":      rendered_at_display,
            }

            templates_dir = Path(__file__).parent.parent / "templates"
            env      = Environment(loader=FileSystemLoader(str(templates_dir)))
            template = env.get_template(TEMPLATE_NAME)
            html_content = template.render(**context)

            CONSENTS_DIR.mkdir(parents=True, exist_ok=True)
            out_path = CONSENTS_DIR / f"{consent.id}.pdf"
            HTML(string=html_content, base_url=str(templates_dir)).write_pdf(str(out_path))

            pdf_bytes  = out_path.read_bytes()
            pdf_sha256 = hashlib.sha256(pdf_bytes).hexdigest()
            pdf_url    = f"/api/v1/consents/{consent.id}/pdf"

            # Single, set-once UPDATE — trigger rejects retries.
            consent.pdf_url         = pdf_url
            consent.pdf_sha256      = pdf_sha256
            consent.pdf_rendered_at = datetime.now(timezone.utc)
            await session.commit()

            logger.info(
                "consent_tasks: pdf rendered id=%s bytes=%d sha256=%s",
                consent.id, len(pdf_bytes), pdf_sha256[:16],
            )
            return str(out_path)

    except Exception as exc:
        logger.exception("consent_tasks: error rendering consent %s", consent_id)
        raise task.retry(exc=exc)


def _signature_data_url(consent_id: UUID) -> str:
    """Read the on-disk signature PNG and return it as a data URL.

    WeasyPrint happily renders ``src="data:image/png;base64,..."``, which
    is what we want — no HTTP fetch, no auth round-trip. If the signature
    file is missing (shouldn't happen — the INSERT and the file write
    share a transaction boundary) we return a 1x1 transparent PNG so the
    PDF still renders rather than crashing the task.
    """
    path = CONSENTS_DIR / f"{consent_id}.png"
    if not path.exists():
        # 1x1 transparent PNG
        return (
            "data:image/png;base64,"
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
            "+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


# ── sweep_unrendered_consents (catch-up) ──────────────────────────────────────


@celery_app.task(
    name="app.tasks.consent_tasks.sweep_unrendered_consents",
    queue="default",
)
def sweep_unrendered_consents(limit: int = 100) -> int:
    """Catch-up: enqueue PDF generation for rows that still have pdf_url NULL.

    Returns the number of rows nudged. Designed to be idempotent — the
    first worker that actually renders a given consent locks out the
    rest via the immutability trigger.
    """
    return _run(_sweep_async(limit))


async def _sweep_async(limit: int) -> int:
    from app.core.database import AsyncSessionLocal
    from app.db.models.patient_consent import PatientConsent

    count = 0
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(
            select(PatientConsent.id)
                .where(PatientConsent.pdf_url.is_(None))
                .order_by(PatientConsent.signed_at.asc())
                .limit(limit)
        )).scalars().all()

        for cid in rows:
            try:
                generate_consent_pdf.delay(str(cid))
                count += 1
            except Exception:
                logger.exception("consent_tasks: sweep failed to enqueue %s", cid)

    if count:
        logger.info("consent_tasks: sweep enqueued %d unrendered consents", count)
    return count
