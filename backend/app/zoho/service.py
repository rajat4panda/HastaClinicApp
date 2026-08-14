"""
app/zoho/service.py — Step 15

ZohoSyncService: high-level sync operations with full idempotency.

Each sync method:
  1. Computes a payload hash.
  2. Checks ZohoSyncLog — if already synced with same hash, skips.
  3. Calls Zoho API.
  4. On success: writes zoho_id back to the local record + logs SUCCESS.
  5. On failure: logs FAILED with error, marks invoice.zoho_sync_status = PENDING
     so the retry task can pick it up.

Retry strategy: Celery task polls PENDING/RETRY records every 15 minutes,
up to 5 attempts. After 5 failures the record is marked FAILED permanently.
"""
from __future__ import annotations

import datetime
import logging
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.invoice import Invoice, InvoiceStatus
from app.db.models.patient import Patient
from app.db.models.payment import Payment, PaymentStatus
from app.db.models.zoho import ZohoEntityType, ZohoStatus, ZohoSyncLog
from app.zoho.client import ZohoClient
from app.zoho.mapper import (
    invoice_to_zoho, patient_to_contact, payment_to_zoho,
)

logger = logging.getLogger(__name__)

MAX_RETRY_ATTEMPTS = 5


class ZohoSyncService:
    def __init__(self, session: AsyncSession) -> None:
        self._s      = session
        self._client = ZohoClient()

    # ── Contact sync ──────────────────────────────────────────────────────────

    async def sync_contact(self, patient_id: UUID) -> ZohoSyncLog:
        """
        Sync a patient as a Zoho Contact.
        Idempotent: finds existing Zoho contact by email before creating.
        Returns the ZohoSyncLog entry.
        """
        patient = await self._s.get(Patient, patient_id)
        if not patient:
            raise ValueError(f"Patient {patient_id} not found")

        payload = patient_to_contact(patient)
        phash   = ZohoClient.payload_hash(payload)

        # Check existing log — skip if already successfully synced with same payload
        log = await self._get_log(ZohoEntityType.CONTACT, patient_id)
        if log and log.status == ZohoStatus.SUCCESS and log.payload_hash == phash:
            logger.info("Contact %s already synced (hash match) — skipping", patient_id)
            return log

        zoho_contact_id: Optional[str] = log.zoho_id if log else None

        # Try to find existing contact in Zoho by email
        if not zoho_contact_id and patient.email:
            find_resp = await self._client.find_contact_by_email(patient.email)
            if find_resp.success:
                contacts = find_resp.data.get("contacts", [])
                if contacts:
                    zoho_contact_id = contacts[0]["contact_id"]

        # Create or update
        if zoho_contact_id:
            resp = await self._client.update_contact(zoho_contact_id, payload)
        else:
            resp = await self._client.create_contact(payload)
            if resp.success:
                zoho_contact_id = (
                    resp.data.get("contact", {}).get("contact_id")
                )

        return await self._record_log(
            entity_type=ZohoEntityType.CONTACT,
            entity_id=patient_id,
            zoho_id=zoho_contact_id,
            phash=phash,
            success=resp.success,
            error=resp.error_msg if not resp.success else None,
            existing_log=log,
        )

    # ── Invoice sync ──────────────────────────────────────────────────────────

    async def sync_invoice(self, invoice_id: UUID) -> ZohoSyncLog:
        """
        Sync a HASTA invoice to Zoho Books.
        Pre-condition: the patient must already have a Zoho contact ID.
        """
        invoice = await self._s.execute(
            select(Invoice)
            .options(
                selectinload(Invoice.patient),
                selectinload(Invoice.items),
                selectinload(Invoice.doctor),
            )
            .where(Invoice.id == invoice_id)
        )
        invoice = invoice.scalar_one_or_none()
        if not invoice:
            raise ValueError(f"Invoice {invoice_id} not found")

        # Ensure contact exists in Zoho
        contact_log = await self._get_log(ZohoEntityType.CONTACT, invoice.patient_id)
        if not contact_log or not contact_log.zoho_id:
            contact_log = await self.sync_contact(invoice.patient_id)

        if not contact_log.zoho_id:
            return await self._record_log(
                entity_type=ZohoEntityType.INVOICE,
                entity_id=invoice_id,
                zoho_id=None,
                phash=None,
                success=False,
                error="Patient contact could not be synced to Zoho",
            )

        payload = invoice_to_zoho(invoice, contact_log.zoho_id)
        phash   = ZohoClient.payload_hash(payload)

        log = await self._get_log(ZohoEntityType.INVOICE, invoice_id)
        if log and log.status == ZohoStatus.SUCCESS and log.payload_hash == phash:
            logger.info("Invoice %s already synced — skipping", invoice.invoice_number)
            return log

        zoho_invoice_id: Optional[str] = log.zoho_id if log else None

        # Check if invoice already exists in Zoho by number
        if not zoho_invoice_id:
            find_resp = await self._client.find_invoice_by_number(invoice.invoice_number)
            if find_resp.success:
                invs = find_resp.data.get("invoices", [])
                if invs:
                    zoho_invoice_id = invs[0]["invoice_id"]

        if zoho_invoice_id:
            # Already exists — no update needed (Zoho restricts updates after payment)
            resp_success = True
            resp_error   = None
        else:
            resp = await self._client.create_invoice(payload)
            resp_success = resp.success
            resp_error   = resp.error_msg if not resp.success else None
            if resp.success:
                zoho_invoice_id = resp.data.get("invoice", {}).get("invoice_id")

        # Write Zoho ID back to local invoice
        if resp_success and zoho_invoice_id:
            invoice.zoho_invoice_id  = zoho_invoice_id
            invoice.zoho_invoice_url = (
                f"https://books.zoho.in/app#/invoices/{zoho_invoice_id}"
            )
            invoice.zoho_sync_status = "SYNCED"
            invoice.zoho_synced_at   = datetime.datetime.utcnow().isoformat()
            invoice.zoho_error       = None
        else:
            invoice.zoho_sync_status = "FAILED"
            invoice.zoho_error       = resp_error

        await self._s.flush()

        return await self._record_log(
            entity_type=ZohoEntityType.INVOICE,
            entity_id=invoice_id,
            zoho_id=zoho_invoice_id,
            phash=phash,
            success=resp_success,
            error=resp_error,
            existing_log=log,
        )

    # ── Payment sync ──────────────────────────────────────────────────────────

    async def sync_payment(self, payment_id: UUID) -> ZohoSyncLog:
        """
        Record a payment against the Zoho invoice.
        Skips if payment mode is PACKAGE or COMPLIMENTARY.
        """
        payment = await self._s.execute(
            select(Payment)
            .options(selectinload(Payment.invoice))
            .where(Payment.id == payment_id)
        )
        payment = payment.scalar_one_or_none()
        if not payment:
            raise ValueError(f"Payment {payment_id} not found")

        if payment.status != PaymentStatus.SUCCESS:
            return await self._record_log(
                entity_type=ZohoEntityType.PAYMENT,
                entity_id=payment_id,
                zoho_id=None, phash=None,
                success=False, error="Payment not in SUCCESS state",
            )

        # Get Zoho invoice ID
        invoice_log = await self._get_log(ZohoEntityType.INVOICE, payment.invoice_id)
        if not invoice_log or not invoice_log.zoho_id:
            invoice_log = await self.sync_invoice(payment.invoice_id)

        if not invoice_log or not invoice_log.zoho_id:
            return await self._record_log(
                entity_type=ZohoEntityType.PAYMENT,
                entity_id=payment_id,
                zoho_id=None, phash=None,
                success=False, error="Invoice not synced to Zoho",
            )

        # Get Zoho contact ID (via patient)
        invoice = payment.invoice
        contact_log = await self._get_log(ZohoEntityType.CONTACT, invoice.patient_id)
        zoho_contact_id = contact_log.zoho_id if contact_log else None

        payload = payment_to_zoho(
            payment=payment,
            zoho_invoice_id=invoice_log.zoho_id,
            zoho_contact_id=zoho_contact_id or "",
            invoice_number=invoice.invoice_number,
        )

        if payload is None:
            # Skip PACKAGE / COMPLIMENTARY modes
            return await self._record_log(
                entity_type=ZohoEntityType.PAYMENT,
                entity_id=payment_id,
                zoho_id=None, phash=None,
                success=True,
                error=None,
                extra_status=ZohoStatus.SKIPPED,
            )

        phash = ZohoClient.payload_hash(payload)
        log   = await self._get_log(ZohoEntityType.PAYMENT, payment_id)
        if log and log.status == ZohoStatus.SUCCESS and log.payload_hash == phash:
            return log

        resp = await self._client.record_payment(payload)
        zoho_payment_id = None
        if resp.success:
            zoho_payment_id = resp.data.get("payment", {}).get("payment_id")

        return await self._record_log(
            entity_type=ZohoEntityType.PAYMENT,
            entity_id=payment_id,
            zoho_id=zoho_payment_id,
            phash=phash,
            success=resp.success,
            error=resp.error_msg if not resp.success else None,
            existing_log=log,
        )

    # ── Batch retry ───────────────────────────────────────────────────────────

    async def retry_failed(self, branch_id: Optional[UUID] = None) -> dict:
        """
        Retry all PENDING/RETRY sync log entries.
        Called by the Celery retry task every 15 minutes.
        """
        stmt = select(ZohoSyncLog).where(
            ZohoSyncLog.status.in_([ZohoStatus.PENDING, ZohoStatus.RETRY]),
            ZohoSyncLog.attempt_count < MAX_RETRY_ATTEMPTS,
        )
        result = await self._s.execute(stmt)
        logs   = result.scalars().all()

        counts = {"retried": 0, "succeeded": 0, "failed": 0}
        for log in logs:
            counts["retried"] += 1
            try:
                if log.entity_type == ZohoEntityType.CONTACT:
                    new_log = await self.sync_contact(log.entity_id)
                elif log.entity_type == ZohoEntityType.INVOICE:
                    new_log = await self.sync_invoice(log.entity_id)
                elif log.entity_type == ZohoEntityType.PAYMENT:
                    new_log = await self.sync_payment(log.entity_id)
                else:
                    continue

                if new_log.status == ZohoStatus.SUCCESS:
                    counts["succeeded"] += 1
                else:
                    counts["failed"] += 1
            except Exception as exc:
                logger.exception("Retry failed for log %s", log.id)
                log.status        = ZohoStatus.RETRY
                log.last_error    = str(exc)
                log.attempt_count = (log.attempt_count or 0) + 1
                counts["failed"] += 1

        await self._s.commit()
        return counts

    # ── Helpers ───────────────────────────────────────────────────────────────

    async def _get_log(
        self, entity_type: ZohoEntityType, entity_id: UUID
    ) -> Optional[ZohoSyncLog]:
        result = await self._s.execute(
            select(ZohoSyncLog).where(
                ZohoSyncLog.entity_type == entity_type,
                ZohoSyncLog.entity_id   == entity_id,
            ).order_by(ZohoSyncLog.created_at.desc()).limit(1)
        )
        return result.scalar_one_or_none()

    async def _record_log(
        self,
        entity_type:  ZohoEntityType,
        entity_id:    UUID,
        zoho_id:      Optional[str],
        phash:        Optional[str],
        success:      bool,
        error:        Optional[str],
        existing_log: Optional[ZohoSyncLog] = None,
        extra_status: Optional[ZohoStatus]  = None,
    ) -> ZohoSyncLog:
        status = (
            extra_status
            if extra_status
            else (ZohoStatus.SUCCESS if success else ZohoStatus.RETRY)
        )

        if existing_log:
            log = existing_log
        else:
            log = ZohoSyncLog(
                entity_type=entity_type,
                entity_id=entity_id,
            )
            self._s.add(log)

        log.zoho_id       = zoho_id or log.zoho_id
        log.status        = status
        log.last_error    = error
        log.payload_hash  = phash or log.payload_hash
        log.attempt_count = (log.attempt_count or 0) + 1
        if success:
            log.synced_at = datetime.datetime.utcnow()

        await self._s.flush()
        await self._s.commit()
        return log

    async def list_logs(self, limit: int = 100) -> list[dict]:
        result = await self._s.execute(
            select(ZohoSyncLog)
            .order_by(ZohoSyncLog.updated_at.desc())
            .limit(limit)
        )
        logs = result.scalars().all()
        return [
            {
                "id":            log.id,
                "entity_type":   log.entity_type.value,
                "entity_id":     str(log.entity_id),
                "zoho_id":       log.zoho_id,
                "status":        log.status.value,
                "attempt_count": log.attempt_count,
                "last_error":    log.last_error,
                "synced_at":     log.synced_at.isoformat() if log.synced_at else None,
                "updated_at":    log.updated_at.isoformat() if log.updated_at else None,
            }
            for log in logs
        ]
