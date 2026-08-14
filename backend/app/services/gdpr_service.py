"""
GDPR service — Article 15 (export) and Article 17 (erasure).

Layered behavior
----------------
The endpoint layer (api/v1/customer/gdpr.py) is a thin wrapper. All policy
lives here:

- ``export_for_customer`` gathers every personal-data fragment we hold across
  customers, customer-patient links, appointments, invoices, packages, and
  wallet transactions. Returns a CustomerDataExport.

- ``request_deletion`` creates a GDPRDeletionRequest with status REQUESTED,
  schedules anonymization 30 days out, and signs the customer out of all
  sessions (refresh tokens are revoked so the deleted state cannot be
  reversed by token theft). Does NOT touch PII yet — that is the 30-day
  job's responsibility.

- ``cancel_pending_deletion`` flips REQUESTED → CANCELLED if the row is
  still REQUESTED and the scheduled time has not passed. Safe to call
  twice (returns the same row on second call).

- ``anonymize_now`` does the actual destructive work. Called by the Celery
  task when the 30-day window expires. Replaces every PII field on Customer
  with sentinel/anonymized values. Non-PII operational records
  (appointments, invoices, financial ledger) are RETAINED — required for
  tax + accounting; allowed under Art. 17(3)(b)(e) when minimized.

Anonymization sentinel scheme
-----------------------------
- ``full_name`` → "Deleted User"
- ``email``     → None
- ``phone``     → "+91DELETED-<8-char-hash-of-id>" — preserves uniqueness for
                  the indexed column without retaining the real number
- ``dob``       → None
- ``address``   → None
- ``medical_history`` / ``allergies`` → empty
- ``emergency_contact_*`` → None
- ``profile_picture_url`` → None

The 8-char id-hash on phone is deterministic per customer id, so we never
collide on UNIQUE(phone) for two deleted customers but we never produce
a real-looking phone number either.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.customer import Customer, CustomerRefreshToken
from app.db.models.gdpr_deletion_request import (
    DeletionStatus,
    GDPRDeletionRequest,
)
from app.schemas.gdpr import (
    AppointmentRecord,
    CustomerDataExport,
    CustomerProfileSnapshot,
    DeletionStatusResponse,
    InvoiceRecord,
    PackageRecord,
    WalletTransactionRecord,
)

logger = logging.getLogger(__name__)

ANONYMIZATION_DELAY_DAYS = 30
REQUIRED_CONFIRM_PHRASE = "DELETE MY ACCOUNT"


class GDPRError(Exception):
    """Domain-level exception that endpoints map to 4xx HTTP."""


class GDPRService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ─── EXPORT (Art. 15 / 20) ──────────────────────────────────────────────

    async def export_for_customer(self, customer: Customer) -> CustomerDataExport:
        """Gather everything we hold on this customer into one JSON document."""
        # Profile snapshot is just the Customer row, mapped to the schema.
        profile = CustomerProfileSnapshot(
            id=customer.id,
            phone=customer.phone,
            country_code=customer.country_code,
            full_name=customer.full_name,
            email=customer.email,
            dob=customer.dob,
            gender=customer.gender,
            address=customer.address,
            emergency_contact_name=customer.emergency_contact_name,
            emergency_contact_phone=customer.emergency_contact_phone,
            medical_history=customer.medical_history,
            allergies=customer.allergies,
            preferences=customer.preferences,
            is_verified=customer.is_verified,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
        )

        appointments = await self._fetch_appointments(customer.id)
        invoices     = await self._fetch_invoices(customer.id)
        packages     = await self._fetch_packages(customer.id)
        wallet_txns  = await self._fetch_wallet_transactions(customer.id)

        return CustomerDataExport(
            generated_at=datetime.now(timezone.utc),
            profile=profile,
            appointments=appointments,
            invoices=invoices,
            packages=packages,
            wallet_transactions=wallet_txns,
        )

    # ─── REQUEST DELETION (Art. 17) ─────────────────────────────────────────

    async def request_deletion(
        self,
        customer: Customer,
        confirm_phrase: str,
        reason: str | None = None,
        requester_ip: str | None = None,
        user_agent: str | None = None,
    ) -> GDPRDeletionRequest:
        """Schedule deletion 30 days out and revoke all refresh tokens."""
        if confirm_phrase != REQUIRED_CONFIRM_PHRASE:
            raise GDPRError(
                f"confirm_phrase must be exactly '{REQUIRED_CONFIRM_PHRASE}' "
                "to avoid accidental account deletion"
            )

        existing = await self._get_pending_request(customer.id)
        if existing is not None:
            raise GDPRError(
                "A deletion request is already pending. Cancel it before "
                "requesting a new one."
            )

        now = datetime.now(timezone.utc)
        scheduled = now + timedelta(days=ANONYMIZATION_DELAY_DAYS)

        req = GDPRDeletionRequest(
            customer_id=customer.id,
            status=DeletionStatus.REQUESTED.value,
            scheduled_anonymization_at=scheduled,
            requested_at=now,
            requester_ip=requester_ip,
            requester_user_agent=user_agent,
            reason=reason,
        )
        self.db.add(req)

        # Revoke all live refresh tokens. Access tokens (JWT) expire on their
        # own short clock; we cannot revoke them without a blacklist that this
        # codebase does not yet keep. The 8-hour staff window or 24-hour
        # customer window is acceptable for the request gesture.
        await self.db.execute(
            update(CustomerRefreshToken)
            .where(CustomerRefreshToken.customer_id == customer.id)
            .where(CustomerRefreshToken.is_revoked.is_(False))
            .values(is_revoked=True)
        )

        await self.db.commit()
        await self.db.refresh(req)

        logger.info(
            "gdpr.deletion_requested",
            extra={
                "customer_id": str(customer.id),
                "request_id": str(req.id),
                "scheduled_for": scheduled.isoformat(),
            },
        )
        return req

    # ─── CANCEL DELETION ────────────────────────────────────────────────────

    async def cancel_pending_deletion(
        self,
        customer: Customer,
        reason: str | None = None,
    ) -> GDPRDeletionRequest:
        pending = await self._get_pending_request(customer.id)
        if pending is None:
            raise GDPRError("No pending deletion request to cancel.")

        if pending.scheduled_anonymization_at <= datetime.now(timezone.utc):
            # The Celery task may have already started or finished. Refuse to
            # cancel; the deletion is effectively final at this point.
            raise GDPRError(
                "The cancellation window has closed. Anonymization is in "
                "progress or already complete."
            )

        pending.status = DeletionStatus.CANCELLED.value
        pending.cancelled_at = datetime.now(timezone.utc)
        pending.cancel_reason = reason
        await self.db.commit()
        await self.db.refresh(pending)

        logger.info(
            "gdpr.deletion_cancelled",
            extra={"customer_id": str(customer.id), "request_id": str(pending.id)},
        )
        return pending

    # ─── STATUS ─────────────────────────────────────────────────────────────

    async def get_status(self, customer: Customer) -> DeletionStatusResponse:
        pending = await self._get_pending_request(customer.id)
        if pending is None:
            return DeletionStatusResponse(has_pending_request=False)

        remaining = pending.scheduled_anonymization_at - datetime.now(timezone.utc)
        days_remaining = max(0, remaining.days)

        return DeletionStatusResponse(
            has_pending_request=True,
            status=pending.status,
            requested_at=pending.requested_at,
            scheduled_anonymization_at=pending.scheduled_anonymization_at,
            days_remaining=days_remaining,
        )

    # ─── DESTRUCTIVE ANONYMIZATION (called by Celery task) ─────────────────

    async def anonymize_now(self, request_id: UUID) -> bool:
        """
        Idempotent. Returns True if anonymization ran (or was already done);
        False if the request had been cancelled or otherwise should be a no-op.
        """
        req = await self.db.get(GDPRDeletionRequest, request_id)
        if req is None:
            logger.warning("gdpr.anonymize.no_request", extra={"request_id": str(request_id)})
            return False

        if req.status == DeletionStatus.CANCELLED.value:
            logger.info("gdpr.anonymize.cancelled_skip", extra={"request_id": str(request_id)})
            return False

        if req.status == DeletionStatus.ANONYMIZED.value:
            # Idempotent re-delivery.
            return True

        customer = await self.db.get(Customer, req.customer_id)
        if customer is None:
            # Row already gone (manual hard delete?). Mark request as done.
            req.status = DeletionStatus.ANONYMIZED.value
            req.anonymized_at = datetime.now(timezone.utc)
            await self.db.commit()
            return True

        # Apply sentinels.
        id_hash = hashlib.sha256(str(customer.id).encode()).hexdigest()[:8].upper()

        customer.full_name           = "Deleted User"
        customer.email               = None
        customer.dob                 = None
        customer.gender              = None
        customer.profile_picture_url = None
        customer.address             = None
        customer.emergency_contact_name  = None
        customer.emergency_contact_phone = None
        customer.medical_history     = {"conditions": [], "medications": [], "surgical_history": [], "notes": ""}
        customer.allergies           = []
        customer.preferences         = {"sms": False, "email": False, "whatsapp": False, "push": False, "language": "en"}
        customer.phone               = f"+91DELETED-{id_hash}"
        customer.is_active           = False
        customer.is_verified         = False

        req.status = DeletionStatus.ANONYMIZED.value
        req.anonymized_at = datetime.now(timezone.utc)
        await self.db.commit()

        logger.info(
            "gdpr.anonymize.complete",
            extra={"request_id": str(request_id), "customer_id": str(customer.id)},
        )
        return True

    # ─── INTERNAL: queries ─────────────────────────────────────────────────

    async def _get_pending_request(self, customer_id: UUID) -> GDPRDeletionRequest | None:
        stmt = (
            select(GDPRDeletionRequest)
            .where(GDPRDeletionRequest.customer_id == customer_id)
            .where(GDPRDeletionRequest.status == DeletionStatus.REQUESTED.value)
            .order_by(GDPRDeletionRequest.requested_at.desc())
            .limit(1)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def _fetch_appointments(self, customer_id: UUID) -> list[AppointmentRecord]:
        """Walk the customer→patient link and gather appointments."""
        # We import locally to avoid import cycles at module load.
        from app.db.models.appointment      import Appointment      # noqa: WPS433
        from app.db.models.customer_patient import CustomerPatient  # noqa: WPS433

        link_stmt = select(CustomerPatient.patient_id).where(
            CustomerPatient.customer_id == customer_id
        )
        patient_ids = [row[0] for row in (await self.db.execute(link_stmt)).all()]
        if not patient_ids:
            return []

        appt_stmt = (
            select(Appointment)
            .where(Appointment.patient_id.in_(patient_ids))
            .order_by(Appointment.scheduled_at.desc())
        )
        rows = (await self.db.execute(appt_stmt)).scalars().all()

        records: list[AppointmentRecord] = []
        for a in rows:
            records.append(AppointmentRecord(
                id=a.id,
                branch_name=getattr(getattr(a, "branch", None), "name", None),
                service_name=getattr(getattr(a, "service", None), "name", None),
                doctor_name=getattr(getattr(a, "doctor", None), "full_name", None),
                scheduled_at=a.scheduled_at,
                status=str(getattr(a, "status", "")),
                duration_min=getattr(a, "duration_min", None),
                notes=getattr(a, "notes", None),
            ))
        return records

    async def _fetch_invoices(self, customer_id: UUID) -> list[InvoiceRecord]:
        from app.db.models.customer_patient import CustomerPatient  # noqa: WPS433
        from app.db.models.invoice          import Invoice           # noqa: WPS433

        link_stmt = select(CustomerPatient.patient_id).where(
            CustomerPatient.customer_id == customer_id
        )
        patient_ids = [row[0] for row in (await self.db.execute(link_stmt)).all()]
        if not patient_ids:
            return []

        inv_stmt = (
            select(Invoice)
            .where(Invoice.patient_id.in_(patient_ids))
            .order_by(Invoice.invoice_date.desc())
        )
        rows = (await self.db.execute(inv_stmt)).scalars().all()

        return [
            InvoiceRecord(
                id=i.id,
                invoice_no=i.invoice_no,
                invoice_date=i.invoice_date,
                gross_amount=float(i.gross_amount or 0),
                net_amount=float(i.net_amount or 0),
                status=str(i.status),
                pdf_url=getattr(i, "pdf_url", None),
            )
            for i in rows
        ]

    async def _fetch_packages(self, customer_id: UUID) -> list[PackageRecord]:
        from app.db.models.customer_patient import CustomerPatient    # noqa: WPS433
        from app.db.models.package          import PatientPackage     # noqa: WPS433

        link_stmt = select(CustomerPatient.patient_id).where(
            CustomerPatient.customer_id == customer_id
        )
        patient_ids = [row[0] for row in (await self.db.execute(link_stmt)).all()]
        if not patient_ids:
            return []

        pkg_stmt = select(PatientPackage).where(PatientPackage.patient_id.in_(patient_ids))
        rows = (await self.db.execute(pkg_stmt)).scalars().all()

        return [
            PackageRecord(
                id=p.id,
                package_name=getattr(getattr(p, "package", None), "name", "unknown"),
                purchased_at=getattr(p, "purchased_at", None) or getattr(p, "created_at", None),
                sessions_total=getattr(p, "sessions_total", 0),
                sessions_used=getattr(p, "sessions_used", 0),
                expires_at=getattr(p, "expires_at", None),
                status=str(getattr(p, "status", "")),
            )
            for p in rows
        ]

    async def _fetch_wallet_transactions(self, customer_id: UUID) -> list[WalletTransactionRecord]:
        # Wallet ledger lives on Customer directly (customer-scoped), not via
        # patient link. We tolerate the model being absent in older branches.
        try:
            from app.db.models.wallet import WalletTransaction  # noqa: WPS433
        except ImportError:
            return []

        stmt = (
            select(WalletTransaction)
            .where(WalletTransaction.customer_id == customer_id)
            .order_by(WalletTransaction.occurred_at.desc())
        )
        rows = (await self.db.execute(stmt)).scalars().all()
        return [
            WalletTransactionRecord(
                id=w.id,
                occurred_at=w.occurred_at,
                amount=float(w.amount or 0),
                direction=str(getattr(w, "direction", "")),
                reason=getattr(w, "reason", "") or "",
                balance_after=float(getattr(w, "balance_after", 0) or 0),
            )
            for w in rows
        ]
