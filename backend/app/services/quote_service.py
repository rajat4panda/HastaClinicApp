"""
Quote service — S7.

Owns the business rules around quotes:

  - Create / update DRAFTs (with line-item totals recomputed)
  - Send: assign an accept_token, transition to SENT, emit event,
    enqueue the PDF + WhatsApp share tasks
  - Public lookups by token: mark VIEWED on first read, accept on POST
  - Accept / decline / cancel / expire — guarded state machine
  - Convert to invoice — synthesises an Invoice row from the line items
    using the InvoiceService

What this service deliberately does NOT do
------------------------------------------
- Send WhatsApp / SMS. The send_quote task does that; the service
  just enqueues it. Keeps create_quote testable without comms mocks.
- Auto-create a Patient when a Lead accepts. Sprint scope: staff
  drives the conversion via the existing LeadService.
- Permission checks. The API layer handles role gates. The service
  trusts its inputs.

Recomputed totals
-----------------
On any line-item write we re-derive the four numeric totals on the
quote row. This means the quote's subtotal / discount / tax / total
always reconcile to the sum of its line_totals — useful for PDF
generation and for auditors. The arithmetic uses Decimal with
quantize(0.01, ROUND_HALF_UP) — Indian financial rounding.

Token generation
----------------
secrets.token_urlsafe(32) → ~43 chars of URL-safe base64. We persist
the raw token in a unique-indexed column; lookup is O(1) by index.
For a HIGHER-stakes future iteration (high-value quotes, EMI quotes),
S8 should add a one-time OTP on top of the token; for this sprint
the token alone is sufficient.
"""
from __future__ import annotations

import logging
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.branch import Branch
from app.db.models.lead import Lead, LeadStage
from app.db.models.patient import Patient
from app.db.models.quote import (
    Quote,
    QuoteEvent,
    QuoteEventType,
    QuoteLineItem,
    QuoteStatus,
)

logger = logging.getLogger(__name__)

Q2 = Decimal("0.01")
ZERO = Decimal("0")


# ─── Errors ──────────────────────────────────────────────────────────────────


class QuoteError(Exception):
    """Base class for quote service errors. API layer maps to 4xx."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class QuoteNotFound(QuoteError):
    def __init__(self) -> None:
        super().__init__("quote_not_found", "Quote not found")


class QuoteInvalidTransition(QuoteError):
    def __init__(self, current: QuoteStatus, requested: QuoteStatus) -> None:
        super().__init__(
            "invalid_transition",
            f"Cannot transition quote from {current.value} to {requested.value}",
        )


class QuoteCustomerNotFound(QuoteError):
    def __init__(self) -> None:
        super().__init__("customer_not_found",
                         "Quote requires a patient or lead that exists")


# ─── State machine ─────────────────────────────────────────────────────────


# Terminal states: no further transitions allowed.
_TERMINAL = {QuoteStatus.DECLINED, QuoteStatus.EXPIRED, QuoteStatus.CANCELLED}

ALLOWED_TRANSITIONS: dict[QuoteStatus, set[QuoteStatus]] = {
    QuoteStatus.DRAFT:    {QuoteStatus.SENT, QuoteStatus.CANCELLED},
    QuoteStatus.SENT:     {QuoteStatus.VIEWED, QuoteStatus.ACCEPTED,
                           QuoteStatus.DECLINED, QuoteStatus.EXPIRED,
                           QuoteStatus.CANCELLED},
    QuoteStatus.VIEWED:   {QuoteStatus.ACCEPTED, QuoteStatus.DECLINED,
                           QuoteStatus.EXPIRED, QuoteStatus.CANCELLED},
    QuoteStatus.ACCEPTED: {QuoteStatus.CANCELLED},
    # Terminal:
    QuoteStatus.DECLINED:  set(),
    QuoteStatus.EXPIRED:   set(),
    QuoteStatus.CANCELLED: set(),
}


def _can_transition(current: QuoteStatus, target: QuoteStatus) -> bool:
    return target in ALLOWED_TRANSITIONS.get(current, set())


# ─── Service ────────────────────────────────────────────────────────────────


class QuoteService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ── Helpers ──────────────────────────────────────────────────────────────

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _quantize(value: Decimal) -> Decimal:
        return value.quantize(Q2, rounding=ROUND_HALF_UP)

    async def _next_quote_number(self, branch_id: UUID, branch_code: str) -> str:
        """
        Per-branch monotonic counter, formatted QT-{code}-YYYYMM-NNNNN.
        Idempotent — the upsert below handles concurrent first-use safely.
        """
        await self.db.execute(
            sql_text("""
                INSERT INTO quote_sequences(branch_id, last_value)
                VALUES (:branch_id, 0)
                ON CONFLICT (branch_id) DO NOTHING
            """),
            {"branch_id": str(branch_id)},
        )
        result = await self.db.execute(
            sql_text("""
                UPDATE quote_sequences
                   SET last_value = last_value + 1, updated_at = now()
                 WHERE branch_id = :branch_id
              RETURNING last_value
            """),
            {"branch_id": str(branch_id)},
        )
        seq: int = result.scalar_one()
        return f"QT-{branch_code}-{datetime.now(timezone.utc).strftime('%Y%m')}-{seq:05d}"

    # ── Totals recompute ─────────────────────────────────────────────────────

    @staticmethod
    def _compute_line_total(
        quantity: Decimal,
        unit_price: Decimal,
        discount_pct: Decimal,
        tax_pct: Decimal,
    ) -> tuple[Decimal, Decimal, Decimal, Decimal]:
        """
        Returns (line_subtotal, line_discount, line_tax, line_total).

        line_subtotal = qty × unit_price
        line_discount = line_subtotal × discount_pct / 100
        line_tax      = (line_subtotal - line_discount) × tax_pct / 100
        line_total    = (line_subtotal - line_discount) + line_tax
        """
        sub      = (quantity * unit_price)
        disc     = (sub * discount_pct / Decimal(100))
        net      = sub - disc
        tax      = (net * tax_pct / Decimal(100))
        total    = net + tax
        return (
            QuoteService._quantize(sub),
            QuoteService._quantize(disc),
            QuoteService._quantize(tax),
            QuoteService._quantize(total),
        )

    def _recalculate(self, quote: Quote) -> None:
        """Recompute and persist the four header totals from line items."""
        sub_acc = ZERO
        disc_acc = ZERO
        tax_acc = ZERO
        total_acc = ZERO
        for item in quote.items:
            sub, disc, tax, total = self._compute_line_total(
                item.quantity, item.unit_price,
                item.discount_pct, item.tax_pct,
            )
            item.line_total = total
            sub_acc   += sub
            disc_acc  += disc
            tax_acc   += tax
            total_acc += total
        quote.subtotal        = self._quantize(sub_acc)
        quote.discount_amount = self._quantize(disc_acc)
        quote.tax_amount      = self._quantize(tax_acc)
        quote.total           = self._quantize(total_acc)

    # ── Validation ───────────────────────────────────────────────────────────

    async def _verify_customer(
        self,
        patient_id: UUID | None,
        lead_id: UUID | None,
    ) -> None:
        """Ensure at least one customer FK resolves to an existing row."""
        if patient_id is not None:
            row = await self.db.get(Patient, patient_id)
            if row is not None:
                return
        if lead_id is not None:
            row = await self.db.get(Lead, lead_id)
            if row is not None:
                return
        raise QuoteCustomerNotFound()

    # ── Event log ────────────────────────────────────────────────────────────

    def _record(
        self,
        quote: Quote,
        *,
        event_type: QuoteEventType,
        user_id: UUID | None,
        actor_label: str = "staff",
        notes: str | None = None,
    ) -> None:
        ev = QuoteEvent(
            quote_id     = quote.id,
            user_id      = user_id,
            event_type   = event_type,
            actor_label  = actor_label,
            notes        = notes,
            occurred_at  = self._now(),
        )
        self.db.add(ev)

    # ── CREATE ───────────────────────────────────────────────────────────────

    async def create_quote(
        self,
        *,
        branch_id: UUID,
        title: str,
        items: list[dict],
        patient_id: UUID | None = None,
        lead_id: UUID | None = None,
        doctor_id: UUID | None = None,
        treatment_plan_id: UUID | None = None,
        notes: str | None = None,
        terms: str | None = None,
        valid_days: int = 14,
        actor_user_id: UUID | None = None,
        # S8 — payment policy at creation time
        deposit_pct: Decimal | None = None,
        allow_emi: bool = False,
    ) -> Quote:
        """
        Create a DRAFT quote. Totals are recomputed from line items.

        ``items`` is a list of dicts matching QuoteLineItemIn fields —
        accepting dicts (rather than typed Pydantic instances) keeps the
        service decoupled from the API schema.
        """
        await self._verify_customer(patient_id, lead_id)

        branch = await self.db.get(Branch, branch_id)
        if branch is None:
            raise QuoteError("branch_not_found", "Branch not found")

        quote_number = await self._next_quote_number(branch_id, branch.code)
        valid_until  = date.today() + timedelta(days=valid_days)

        quote = Quote(
            branch_id         = branch_id,
            patient_id        = patient_id,
            lead_id           = lead_id,
            doctor_id         = doctor_id,
            treatment_plan_id = treatment_plan_id,
            quote_number      = quote_number,
            title             = title,
            notes             = notes,
            terms             = terms,
            status            = QuoteStatus.DRAFT,
            valid_until       = valid_until,
            currency          = "INR",
            deposit_pct       = deposit_pct,
            allow_emi         = bool(allow_emi),
        )
        # Attach line items before flush so the relationship cascade
        # writes both in one round-trip.
        for idx, raw in enumerate(items):
            line = QuoteLineItem(
                sort_order        = raw.get("sort_order", idx),
                description       = raw["description"],
                service_id        = raw.get("service_id"),
                package_id        = raw.get("package_id"),
                inventory_item_id = raw.get("inventory_item_id"),
                hsn_sac_code      = raw.get("hsn_sac_code"),
                quantity          = Decimal(str(raw.get("quantity", "1"))),
                unit_price        = Decimal(str(raw.get("unit_price", "0"))),
                discount_pct      = Decimal(str(raw.get("discount_pct", "0"))),
                tax_pct           = Decimal(str(raw.get("tax_pct", "18"))),
            )
            quote.items.append(line)
        self._recalculate(quote)

        # S8 — derive cached deposit_amount from total × deposit_pct
        if deposit_pct is not None:
            quote.deposit_amount = self._quantize(
                quote.total * deposit_pct / Decimal(100),
            )

        self.db.add(quote)
        await self.db.flush()

        self._record(quote, event_type=QuoteEventType.CREATED,
                     user_id=actor_user_id,
                     notes=f"Created quote {quote_number} with {len(items)} items")
        await self.db.commit()
        await self.db.refresh(quote)
        return quote

    # ── UPDATE (DRAFT only) ──────────────────────────────────────────────────

    async def update_quote(
        self,
        quote_id: UUID,
        *,
        title: str | None = None,
        notes: str | None = None,
        terms: str | None = None,
        valid_until: date | None = None,
        items: list[dict] | None = None,
        actor_user_id: UUID | None = None,
    ) -> Quote:
        quote = await self._get_with_items(quote_id)
        if quote.status != QuoteStatus.DRAFT:
            raise QuoteInvalidTransition(quote.status, quote.status)

        if title       is not None: quote.title = title
        if notes       is not None: quote.notes = notes
        if terms       is not None: quote.terms = terms
        if valid_until is not None: quote.valid_until = valid_until

        if items is not None:
            # Wipe + rebuild. Quote line items have no FK consumers, so
            # a wholesale replace is cheaper than diff-and-patch.
            quote.items.clear()
            await self.db.flush()
            for idx, raw in enumerate(items):
                line = QuoteLineItem(
                    sort_order        = raw.get("sort_order", idx),
                    description       = raw["description"],
                    service_id        = raw.get("service_id"),
                    package_id        = raw.get("package_id"),
                    inventory_item_id = raw.get("inventory_item_id"),
                    hsn_sac_code      = raw.get("hsn_sac_code"),
                    quantity          = Decimal(str(raw.get("quantity", "1"))),
                    unit_price        = Decimal(str(raw.get("unit_price", "0"))),
                    discount_pct      = Decimal(str(raw.get("discount_pct", "0"))),
                    tax_pct           = Decimal(str(raw.get("tax_pct", "18"))),
                )
                quote.items.append(line)
            self._recalculate(quote)

        self._record(quote, event_type=QuoteEventType.UPDATED,
                     user_id=actor_user_id)
        await self.db.commit()
        await self.db.refresh(quote)
        return quote

    # ── SEND ─────────────────────────────────────────────────────────────────

    async def send_quote(
        self,
        quote_id: UUID,
        *,
        actor_user_id: UUID | None = None,
    ) -> Quote:
        """Transition DRAFT → SENT. Mints the accept_token. The actual
        PDF generation + WhatsApp share are enqueued separately by the
        API layer (the service stays side-effect-free)."""
        quote = await self._get_with_items(quote_id)
        if not _can_transition(quote.status, QuoteStatus.SENT):
            raise QuoteInvalidTransition(quote.status, QuoteStatus.SENT)

        if quote.accept_token is None:
            quote.accept_token = secrets.token_urlsafe(32)
        quote.status  = QuoteStatus.SENT
        quote.sent_at = self._now()

        self._record(quote, event_type=QuoteEventType.SENT,
                     user_id=actor_user_id,
                     notes="Quote marked SENT; accept_token issued")
        await self.db.commit()
        await self.db.refresh(quote)
        return quote

    # ── PUBLIC: VIEW (sets VIEWED on first call only) ────────────────────────

    async def public_view(self, token: str) -> Quote:
        """
        Lookup by token. On the first view of a SENT quote, transitions
        to VIEWED. Idempotent on subsequent calls.

        Returns the quote even if expired; the caller decides what UI
        to render. We don't 404 on expired — the customer still wants
        to see what was offered.
        """
        quote = await self._get_by_token(token)
        if quote.status == QuoteStatus.SENT:
            quote.status    = QuoteStatus.VIEWED
            quote.viewed_at = self._now()
            self._record(quote, event_type=QuoteEventType.VIEWED,
                         user_id=None, actor_label="customer")
            await self.db.commit()
            await self.db.refresh(quote)
        return quote

    # ── PUBLIC: ACCEPT ───────────────────────────────────────────────────────

    async def public_accept(
        self,
        token: str,
        *,
        customer_note: str | None = None,
    ) -> Quote:
        quote = await self._get_by_token(token)
        if not _can_transition(quote.status, QuoteStatus.ACCEPTED):
            raise QuoteInvalidTransition(quote.status, QuoteStatus.ACCEPTED)
        # If expired in real time (between view and accept), refuse.
        if quote.valid_until < date.today():
            await self._mark_expired(quote, by_customer=True)
            raise QuoteInvalidTransition(QuoteStatus.EXPIRED, QuoteStatus.ACCEPTED)

        quote.status      = QuoteStatus.ACCEPTED
        quote.accepted_at = self._now()
        self._record(quote, event_type=QuoteEventType.ACCEPTED,
                     user_id=None, actor_label="customer",
                     notes=customer_note)
        await self.db.commit()
        await self.db.refresh(quote)
        return quote

    # ── PUBLIC: DECLINE ──────────────────────────────────────────────────────

    async def public_decline(
        self,
        token: str,
        *,
        reason: str | None = None,
    ) -> Quote:
        quote = await self._get_by_token(token)
        if not _can_transition(quote.status, QuoteStatus.DECLINED):
            raise QuoteInvalidTransition(quote.status, QuoteStatus.DECLINED)
        quote.status      = QuoteStatus.DECLINED
        quote.declined_at = self._now()
        self._record(quote, event_type=QuoteEventType.DECLINED,
                     user_id=None, actor_label="customer", notes=reason)
        await self.db.commit()
        await self.db.refresh(quote)
        return quote

    # ── STAFF: CANCEL ────────────────────────────────────────────────────────

    async def cancel_quote(
        self,
        quote_id: UUID,
        *,
        actor_user_id: UUID | None = None,
        reason: str | None = None,
    ) -> Quote:
        quote = await self._get_with_items(quote_id)
        if not _can_transition(quote.status, QuoteStatus.CANCELLED):
            raise QuoteInvalidTransition(quote.status, QuoteStatus.CANCELLED)
        # An accepted quote that has already been converted to an
        # invoice should not be silently cancelled — cancel the invoice
        # first.
        if quote.converted_invoice_id is not None:
            raise QuoteError(
                "already_invoiced",
                "Quote has already been converted to an invoice; cancel the invoice instead",
            )
        quote.status       = QuoteStatus.CANCELLED
        quote.cancelled_at = self._now()
        self._record(quote, event_type=QuoteEventType.CANCELLED,
                     user_id=actor_user_id, notes=reason)
        await self.db.commit()
        await self.db.refresh(quote)
        return quote

    # ── EXPIRY SWEEP (called from a Celery beat task) ────────────────────────

    async def expire_due(self) -> int:
        """
        Walk SENT/VIEWED quotes whose valid_until has passed and mark
        them EXPIRED. Returns number of rows updated. Idempotent.
        """
        cutoff = date.today()
        stmt = select(Quote).where(
            Quote.status.in_([QuoteStatus.SENT, QuoteStatus.VIEWED]),
            Quote.valid_until < cutoff,
        )
        rows = (await self.db.execute(stmt)).scalars().all()
        n = 0
        for q in rows:
            await self._mark_expired(q, by_customer=False)
            n += 1
        if n:
            await self.db.commit()
        return n

    async def _mark_expired(self, quote: Quote, *, by_customer: bool) -> None:
        quote.status     = QuoteStatus.EXPIRED
        quote.expired_at = self._now()
        self._record(
            quote,
            event_type=QuoteEventType.EXPIRED,
            user_id=None,
            actor_label="customer" if by_customer else "system",
            notes="Marked EXPIRED on access" if by_customer else
                  "Marked EXPIRED by daily sweep",
        )

    # ── CONVERT TO INVOICE ───────────────────────────────────────────────────

    async def convert_to_invoice_payload(self, quote_id: UUID) -> dict[str, Any]:
        """
        Build a payload dict suitable for the InvoiceService's create
        method. We return a dict (not an Invoice row) because the
        InvoiceService owns the invoice creation logic and has its own
        validators + number generation. The API endpoint composes:

            payload = quote_svc.convert_to_invoice_payload(qid)
            invoice = await invoice_svc.create_from_quote(quote, payload)
            quote.converted_invoice_id = invoice.id

        This keeps the two services decoupled — QuoteService doesn't
        import InvoiceService, avoiding a cycle.
        """
        quote = await self._get_with_items(quote_id)
        if quote.status != QuoteStatus.ACCEPTED:
            raise QuoteError(
                "not_accepted",
                "Only ACCEPTED quotes can be converted to an invoice",
            )
        if quote.converted_invoice_id is not None:
            raise QuoteError(
                "already_converted",
                "Quote has already been converted to an invoice",
            )
        if quote.patient_id is None:
            # We refuse here rather than silently inventing a Patient.
            raise QuoteError(
                "patient_required",
                "Quote is attached to a Lead — convert the lead to a patient first",
            )
        # Payload mirrors the InvoiceService's CreateInvoiceRequest shape.
        return {
            "branch_id":         str(quote.branch_id),
            "patient_id":        str(quote.patient_id),
            "doctor_id":         str(quote.doctor_id) if quote.doctor_id else None,
            "treatment_plan_id": (str(quote.treatment_plan_id)
                                  if quote.treatment_plan_id else None),
            "notes":             f"Auto-created from quote {quote.quote_number}",
            "terms_conditions":  quote.terms or "Payment due on receipt",
            "items": [
                {
                    "description":  it.description,
                    "quantity":     float(it.quantity),
                    "unitPrice":    float(it.unit_price),
                    "discountPct":  float(it.discount_pct),
                    "gstPct":       float(it.tax_pct),
                    "hsnSac":       it.hsn_sac_code,
                }
                for it in quote.items
            ],
        }

    async def mark_converted(
        self,
        quote_id: UUID,
        invoice_id: UUID,
        *,
        actor_user_id: UUID | None = None,
    ) -> Quote:
        quote = await self._get_with_items(quote_id)
        quote.converted_invoice_id = invoice_id
        self._record(quote, event_type=QuoteEventType.CONVERTED,
                     user_id=actor_user_id,
                     notes=f"Converted to invoice {invoice_id}")
        await self.db.commit()
        await self.db.refresh(quote)
        return quote

    # ── S8: Payment policy & captured-state caching ─────────────────────────

    async def set_payment_policy(
        self,
        quote_id: UUID,
        *,
        deposit_pct: Decimal | None,
        allow_emi: bool,
        actor_user_id: UUID | None = None,
    ) -> Quote:
        """
        Configure the deposit-on-accept policy + EMI opt-in for a quote.

        Only allowed while the quote is still in DRAFT or SENT — once
        VIEWED/ACCEPTED, the customer is mid-flight and changing the
        policy would create a confusing UX. After ACCEPTED, payment is
        complete and there's nothing further to gate.

        deposit_pct is 0..100. None means "no deposit required" (the
        customer can pay full or pay later but not partial).

        deposit_amount is recomputed each time as a denormalised cache.
        """
        quote = await self._get_with_items(quote_id)
        if quote.status not in (QuoteStatus.DRAFT, QuoteStatus.SENT):
            raise QuoteError(
                "policy_locked",
                f"Payment policy can only be changed in DRAFT or SENT (current: {quote.status.value})",
            )
        if deposit_pct is not None:
            if deposit_pct < Decimal(0) or deposit_pct > Decimal(100):
                raise QuoteError(
                    "invalid_deposit_pct",
                    "deposit_pct must be between 0 and 100",
                )
        quote.deposit_pct = deposit_pct
        quote.deposit_amount = (
            self._quantize(quote.total * deposit_pct / Decimal(100))
            if deposit_pct is not None else None
        )
        quote.allow_emi = bool(allow_emi)

        self._record(
            quote,
            event_type=QuoteEventType.UPDATED,
            user_id=actor_user_id,
            notes=(f"Payment policy set: "
                   f"deposit={deposit_pct or 'none'}%, "
                   f"emi={'on' if allow_emi else 'off'}"),
        )
        await self.db.commit()
        await self.db.refresh(quote)
        return quote

    async def mark_payment_captured(
        self,
        quote_id: UUID,
        *,
        purpose_value: str,         # "QUOTE_DEPOSIT" | "QUOTE_FULL"
        captured_at: datetime | None = None,
    ) -> Quote:
        """
        Called by the Razorpay webhook handler when a quote-purpose
        intent flips to CAPTURED. Updates the denormalised payment
        timestamps on the quote, idempotently.

        We don't transition the quote status here — the *accept action*
        already did that (QuoteService.public_accept fires on click).
        This method only caches the timestamps and emits a NOTE event.
        """
        quote = await self._get_with_items(quote_id)
        ts = captured_at or self._now()

        if purpose_value == "QUOTE_DEPOSIT":
            if quote.deposit_collected_at is None:
                quote.deposit_collected_at = ts
                self._record(
                    quote,
                    event_type=QuoteEventType.NOTE,
                    user_id=None,
                    actor_label="system",
                    notes=f"Deposit captured at {ts.isoformat()}",
                )
        elif purpose_value == "QUOTE_FULL":
            if quote.paid_at is None:
                # Full payment also implies deposit_collected_at if
                # the staff had configured a deposit but customer
                # chose to pay full instead.
                quote.paid_at = ts
                if quote.deposit_collected_at is None:
                    quote.deposit_collected_at = ts
                self._record(
                    quote,
                    event_type=QuoteEventType.NOTE,
                    user_id=None,
                    actor_label="system",
                    notes=f"Full payment captured at {ts.isoformat()}",
                )
        else:
            # Unknown purpose — log via event but don't fail (webhook
            # idempotency requires we accept whatever comes in).
            self._record(
                quote,
                event_type=QuoteEventType.NOTE,
                user_id=None,
                actor_label="system",
                notes=f"Ignored unknown payment purpose: {purpose_value}",
            )
        await self.db.commit()
        await self.db.refresh(quote)
        return quote

    # ── Internals ────────────────────────────────────────────────────────────

    async def _get_with_items(self, quote_id: UUID) -> Quote:
        stmt = (
            select(Quote)
            .where(Quote.id == quote_id)
            .options(selectinload(Quote.items))
        )
        row = (await self.db.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise QuoteNotFound()
        return row

    async def _get_by_token(self, token: str) -> Quote:
        stmt = (
            select(Quote)
            .where(Quote.accept_token == token)
            .options(selectinload(Quote.items))
        )
        row = (await self.db.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise QuoteNotFound()
        return row
