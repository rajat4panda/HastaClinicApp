"""
Quote models — S7.

Three tables:

  quotes              The quote itself. Attached to a patient OR lead
                      (at least one required). Carries totals, validity,
                      acceptance token, status timestamps.

  quote_line_items    Per-line details: service / package / product +
                      qty + unit price + discount % + tax %. Stored
                      with a computed line_total so historical PDFs
                      always reconcile to the same numbers even if the
                      service catalogue prices change later.

  quote_events        Append-only event log: who did what when. Includes
                      public events (customer viewed, customer accepted)
                      where user_id is NULL and actor_label = "customer".

Why a Quote is distinct from a TreatmentPlan
--------------------------------------------
TreatmentPlan is the clinical recommendation (internal-facing). It
tracks sessions_done / sessions_total and lives inside the doctor's
workflow. A Quote is the commercial proposal (customer-facing): it has
a state machine that ends in ACCEPTED / DECLINED / EXPIRED, a public
acceptance URL, a PDF artefact, and a path to an Invoice.

A single TreatmentPlan can spawn multiple Quotes over time (initial
quote → revised quote → final quote). Each Quote can optionally
reference its source plan via treatment_plan_id.

State machine
-------------
  DRAFT     → SENT, CANCELLED
  SENT      → VIEWED, ACCEPTED, DECLINED, EXPIRED, CANCELLED
  VIEWED    → ACCEPTED, DECLINED, EXPIRED, CANCELLED
  ACCEPTED  → CANCELLED  (only before invoice conversion)
  DECLINED  → (terminal)
  EXPIRED   → (terminal)
  CANCELLED → (terminal)

Why we keep DECLINED and EXPIRED as separate statuses
-----------------------------------------------------
For analytics. "Why did we lose this quote?" has different answers:
EXPIRED means the customer ghosted (timing / urgency issue), DECLINED
means they actively said no (price / fit issue). The CRM team needs
to address those two patterns differently.

Why we don't auto-create a Patient on Lead acceptance
-----------------------------------------------------
Sprint scope decision (S7 brief): keep the two-step. QuoteService.accept
marks ACCEPTED and emits an event; staff manually clicks "Convert to
patient" via the existing LeadService.convert_lead. Reasons:
  - Public token endpoints are the highest-attack-surface part of the
    sprint; minimising their side-effects keeps the blast radius small
    if an attacker harvests tokens.
  - Auto-Patient-creation on a remote click would generate Patient rows
    whose medical history is empty, blocking later collection.
  - The staff "Convert" button is the natural moment to gather the
    additional Patient fields (DOB, address, allergies).
"""
from __future__ import annotations

import enum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class QuoteStatus(str, enum.Enum):
    DRAFT     = "DRAFT"
    SENT      = "SENT"
    VIEWED    = "VIEWED"
    ACCEPTED  = "ACCEPTED"
    DECLINED  = "DECLINED"
    EXPIRED   = "EXPIRED"
    CANCELLED = "CANCELLED"


class QuoteEventType(str, enum.Enum):
    CREATED   = "CREATED"
    UPDATED   = "UPDATED"
    SENT      = "SENT"
    VIEWED    = "VIEWED"
    ACCEPTED  = "ACCEPTED"
    DECLINED  = "DECLINED"
    EXPIRED   = "EXPIRED"
    CANCELLED = "CANCELLED"
    CONVERTED = "CONVERTED"   # to invoice
    NOTE      = "NOTE"


class Quote(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "quotes"

    # ── Ownership ──────────────────────────────────────────────────────────
    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    # At least one of patient_id / lead_id is required (CHECK constraint
    # in the migration). Both allowed for a quote where a lead has since
    # converted.
    patient_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patients.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    doctor_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Optional clinical link — most quotes come from a consultation,
    # but standalone quotes (POS-side upsell, walk-in interest) are valid.
    treatment_plan_id = Column(
        UUID(as_uuid=True),
        ForeignKey("treatment_plans.id", ondelete="SET NULL"),
        nullable=True,
    )

    # ── Identity & content ─────────────────────────────────────────────────
    quote_number = Column(String(50), nullable=False, unique=True, index=True)
    title        = Column(String(300), nullable=False)
    notes        = Column(Text)
    # Free-text Terms & Conditions, defaulted by the service when blank.
    terms        = Column(Text)

    # ── State ──────────────────────────────────────────────────────────────
    status = Column(
        Enum(QuoteStatus, name="quote_status_enum"),
        nullable=False,
        default=QuoteStatus.DRAFT,
        server_default=QuoteStatus.DRAFT.value,
        index=True,
    )

    # ── Totals ─────────────────────────────────────────────────────────────
    # Computed by QuoteService._recalculate(). Stored so the PDF and the
    # JSON response always agree, and so historical quotes don't shift
    # when service prices change.
    subtotal        = Column(Numeric(12, 2), nullable=False, server_default="0")
    discount_amount = Column(Numeric(12, 2), nullable=False, server_default="0")
    tax_amount      = Column(Numeric(12, 2), nullable=False, server_default="0")
    total           = Column(Numeric(12, 2), nullable=False, server_default="0")
    currency        = Column(String(3), nullable=False, server_default="INR")

    # ── Validity & public-link token ───────────────────────────────────────
    valid_until = Column(Date, nullable=False)
    # Random url-safe string. Lookup by token must be O(1) — indexed.
    # NULL until SENT so a DRAFT quote isn't publicly accessible by
    # guessing tokens.
    accept_token = Column(String(64), nullable=True, unique=True, index=True)

    # ── Lifecycle timestamps ───────────────────────────────────────────────
    sent_at      = Column(DateTime(timezone=True), nullable=True)
    viewed_at    = Column(DateTime(timezone=True), nullable=True)
    accepted_at  = Column(DateTime(timezone=True), nullable=True)
    declined_at  = Column(DateTime(timezone=True), nullable=True)
    expired_at   = Column(DateTime(timezone=True), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)

    # ── PDF artefact ───────────────────────────────────────────────────────
    pdf_url = Column(String(500), nullable=True)

    # ── Payment policy (S8) ────────────────────────────────────────────────
    # deposit_pct is the staff-set policy for this quote (0..100).
    # deposit_amount is derived = total × deposit_pct / 100, cached so the
    # public accept page can render without recomputing.
    # deposit_collected_at and paid_at are caches of the latest CAPTURED
    # PaymentIntent for this quote — updated by the webhook handler.
    # allow_emi lets staff opt-in EMI per quote (defaults off so low-value
    # quotes don't surface EMI UI to the customer).
    deposit_pct          = Column(Numeric(5, 2),  nullable=True)
    deposit_amount       = Column(Numeric(12, 2), nullable=True)
    deposit_collected_at = Column(DateTime(timezone=True), nullable=True)
    paid_at              = Column(DateTime(timezone=True), nullable=True)
    allow_emi            = Column(Boolean, nullable=False, server_default="false")

    # ── Forward-link once converted ────────────────────────────────────────
    # SET NULL so deleting an invoice doesn't lose the quote history.
    converted_invoice_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="SET NULL"),
        nullable=True,
    )

    # ── Relationships ──────────────────────────────────────────────────────
    branch     = relationship("Branch",        foreign_keys=[branch_id])
    patient    = relationship("Patient",       foreign_keys=[patient_id])
    lead       = relationship("Lead",          foreign_keys=[lead_id])
    doctor     = relationship("User",          foreign_keys=[doctor_id])
    items      = relationship(
        "QuoteLineItem",
        back_populates="quote",
        cascade="all, delete-orphan",
        order_by="QuoteLineItem.sort_order",
    )
    events     = relationship(
        "QuoteEvent",
        back_populates="quote",
        cascade="all, delete-orphan",
        order_by="desc(QuoteEvent.occurred_at)",
    )

    __table_args__ = (
        # Either a Patient or a Lead is required. Anonymous quotes are
        # not a thing — every quote belongs to someone.
        CheckConstraint(
            "patient_id IS NOT NULL OR lead_id IS NOT NULL",
            name="ck_quotes_patient_or_lead",
        ),
        # Quote-by-status-per-branch is the main list query — paged by
        # created_at descending.
        Index("ix_quotes_branch_status_created", "branch_id", "status", "created_at"),
        # The expiry sweep walks active quotes whose valid_until has
        # passed. Filtering on the small "active" set first is much
        # cheaper than walking all quotes.
        Index("ix_quotes_active_valid_until",    "status", "valid_until"),
    )


class QuoteLineItem(Base):
    """
    Compact INT primary key (like TreatmentPlanItem) — there are no
    cross-table FK references to a line item, so a UUID would be wasted.
    """
    __tablename__ = "quote_line_items"

    id        = Column(Integer, primary_key=True, autoincrement=True)
    quote_id  = Column(
        UUID(as_uuid=True),
        ForeignKey("quotes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sort_order = Column(Integer, nullable=False, server_default="0")

    # Descriptions are the durable record. Catalogue references are
    # optional and only used for cross-linking; if the service catalogue
    # row is deleted we still know what the line was.
    description    = Column(String(500), nullable=False)
    service_id     = Column(UUID(as_uuid=True),
                            ForeignKey("services.id", ondelete="SET NULL"),
                            nullable=True)
    package_id     = Column(UUID(as_uuid=True),
                            ForeignKey("packages.id", ondelete="SET NULL"),
                            nullable=True)
    inventory_item_id = Column(UUID(as_uuid=True),
                            ForeignKey("inventory_items.id", ondelete="SET NULL"),
                            nullable=True)
    hsn_sac_code   = Column(String(10), nullable=True)

    # Quantities support fractional units (e.g. 1.5 hours of consultation).
    quantity     = Column(Numeric(10, 3), nullable=False, server_default="1")
    unit_price   = Column(Numeric(12, 2), nullable=False, server_default="0")
    discount_pct = Column(Numeric(5, 2),  nullable=False, server_default="0")
    tax_pct      = Column(Numeric(5, 2),  nullable=False, server_default="18")
    # Stored line total — equals (qty × unit_price × (1 - discount_pct/100)) + tax.
    # Stored because PDF / accountancy must agree with the live JSON
    # response, and we don't want drift if anyone edits the math in
    # one place and not the other.
    line_total   = Column(Numeric(12, 2), nullable=False, server_default="0")

    quote = relationship("Quote", back_populates="items")


class QuoteEvent(UUIDMixin, Base):
    """
    Append-only log of every state change and every notable interaction.
    user_id is nullable so customer-side events (VIEWED, ACCEPTED via
    public token) can be recorded — those rows carry actor_label="customer".
    """
    __tablename__ = "quote_events"

    quote_id = Column(
        UUID(as_uuid=True),
        ForeignKey("quotes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id  = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type   = Column(
        Enum(QuoteEventType, name="quote_event_type_enum"),
        nullable=False,
    )
    # "staff" | "customer" | "system" — denormalised so the dashboard
    # doesn't have to NULL-check user_id to know who acted.
    actor_label  = Column(String(20), nullable=False, server_default="staff")
    notes        = Column(Text)
    occurred_at  = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=__import__("sqlalchemy").text("now()"),
    )

    quote = relationship("Quote", back_populates="events")
