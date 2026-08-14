"""
Lead model — S4.1.

A Lead is any contactable person who is interested in (or has been
identified as a candidate for) clinic services but has not yet been
converted to a Patient.

Why a separate table from ``callback_requests`` and ``patients``
---------------------------------------------------------------
- callback_requests is a *narrow channel*: someone tapped "Request callback"
  in the customer app. The lifecycle is small (pending → contacted → done)
  and it does not track stages, owner, source, activity, or conversion.
- patients are people who have actually started treatment. Treating an
  inbound enquiry as a Patient pollutes the patient list with people who
  may never walk through the door and breaks every "patients per month"
  metric the clinic cares about.

Leads sit in between: they have a phone number, a source, a pipeline
stage, an owner, and (sometimes) a relationship to a future Patient row
once they convert.

Pipeline stages
---------------
NEW         — just arrived, no one has touched it yet
CONTACTED   — staff has reached out (call, WhatsApp, email)
QUALIFIED   — interested + clinically eligible
CONSULTED   — has been to / attended a consultation
WON         — converted to a paying patient (linked to patients.id)
LOST        — declined, unreachable, not clinically eligible, etc.

Why "WON" instead of just "CONVERTED": every CRM uses WON/LOST. Front
desk pattern-matches to it immediately, no training needed.

Why a separate ``lost_reason`` field
------------------------------------
For analytics. Knowing 60% of LOST leads cite "too expensive" tells the
clinic to adjust pricing or build payment plans; knowing 60% cite
"unreachable" tells them to fix the comms cadence. Free text is useless
for the dashboard — we keep a free text ``notes`` field for nuance, plus
a constrained enum for reason.

Source tracking
---------------
``source`` is a free-string column rather than an enum because the
clinic adds new lead sources continuously (a new ad platform, a new
event, a partnership). Constraining at the DB level guarantees we'd be
adding migrations for marketing decisions, which is the wrong shape.
A small list of common values is enforced in the schema (Pydantic)
layer where it's easier to change.

Encryption
----------
Lead phone and email pass through ``EncryptedString`` for the same
reason patient PII does (S2.5). The clinic stores leads for years; a
DB dump leak would still expose contactable people.
"""
from __future__ import annotations

import enum

from sqlalchemy import Column, DateTime, Enum, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from app.db.types import EncryptedString

from .base import Base, TimestampMixin, UUIDMixin


class LeadStage(str, enum.Enum):
    NEW       = "NEW"
    CONTACTED = "CONTACTED"
    QUALIFIED = "QUALIFIED"
    CONSULTED = "CONSULTED"
    WON       = "WON"
    LOST      = "LOST"


class LeadLostReason(str, enum.Enum):
    PRICE          = "PRICE"
    UNREACHABLE    = "UNREACHABLE"
    NOT_ELIGIBLE   = "NOT_ELIGIBLE"
    COMPETITOR     = "COMPETITOR"
    NO_INTEREST    = "NO_INTEREST"
    DUPLICATE      = "DUPLICATE"
    OTHER          = "OTHER"


class LeadScoreBucket(str, enum.Enum):
    """S12: score buckets, ascending heat order."""
    COLD     = "COLD"
    WARM     = "WARM"
    HOT      = "HOT"
    VERY_HOT = "VERY_HOT"


class Lead(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "leads"

    # ── Branch scope ──────────────────────────────────────────────────────────
    # Nullable: leads that come in before a branch is chosen (national ad
    # campaign landing page) live with branch_id=NULL until assigned.
    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # ── Identity (encrypted) ──────────────────────────────────────────────────
    full_name = Column(String(200), nullable=False)
    phone     = Column(EncryptedString, nullable=False)   # primary contact
    email     = Column(EncryptedString, nullable=True)

    # ── Stage + ownership ─────────────────────────────────────────────────────
    stage = Column(
        Enum(LeadStage, name="lead_stage"),
        nullable=False,
        default=LeadStage.NEW,
        server_default=LeadStage.NEW.value,
        index=True,
    )
    owner_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # ── Source + UTM ──────────────────────────────────────────────────────────
    # source is human-readable: "customer_app", "walk_in", "meta_ad",
    # "google_ad", "instagram_dm", "referral", "partner_xyz".
    source = Column(String(50), nullable=False, server_default="unknown")
    # UTM tags only populated when source came from an ad click landing
    # page; null for walk-ins.
    utm_source   = Column(String(100), nullable=True)
    utm_medium   = Column(String(100), nullable=True)
    utm_campaign = Column(String(100), nullable=True)
    # S6: completes the standard UTM 5-tuple.
    # term    — keyword the ad was matched on (Google more than Meta)
    # content — A/B variant identifier inside the campaign
    utm_term     = Column(String(100), nullable=True)
    utm_content  = Column(String(200), nullable=True)

    # ── Click IDs (S6) ────────────────────────────────────────────────────────
    # These are what Meta and Google use to reconcile a conversion back to
    # the click that produced it. Without them, the Conversions API
    # uplink (S7) cannot attribute server-side events. We capture both
    # the URL-borne click ID and the cookie-borne click ID; downstream
    # aggregations prefer the URL one because it's set first and survives
    # cookie loss.
    gclid  = Column(String(200), nullable=True)   # Google Click Identifier
    fbclid = Column(String(200), nullable=True)   # Meta / Facebook Click Identifier
    fbp    = Column(String(100), nullable=True)   # _fbp browser cookie
    fbc    = Column(String(200), nullable=True)   # _fbc browser cookie

    # ── Landing context (S6) ──────────────────────────────────────────────────
    # Useful when the same campaign points to multiple landing pages
    # (e.g. A/B test on hero copy). Also a debug aid when campaigns are
    # mis-tagged: we can reconstruct attribution from the raw URL.
    referrer     = Column(Text, nullable=True)
    landing_url  = Column(Text, nullable=True)

    # ── Attribution capture marker (S6) ───────────────────────────────────────
    # Set when ANY of the above attribution fields were filled. Lets
    # analytics queries cheaply distinguish "lead with attribution" from
    # "walk-in / typed direct" without OR-ing across nine columns.
    attribution_captured_at = Column(DateTime(timezone=True), nullable=True)

    # ── Interest signal ───────────────────────────────────────────────────────
    interested_service_ids = Column(Text, nullable=True)  # comma-separated UUIDs
    notes                  = Column(Text, nullable=True)

    # ── Lifecycle timestamps ──────────────────────────────────────────────────
    first_contacted_at = Column(DateTime(timezone=True), nullable=True)
    last_contacted_at  = Column(DateTime(timezone=True), nullable=True)
    qualified_at       = Column(DateTime(timezone=True), nullable=True)
    consulted_at       = Column(DateTime(timezone=True), nullable=True)
    won_at             = Column(DateTime(timezone=True), nullable=True)
    lost_at            = Column(DateTime(timezone=True), nullable=True)

    # ── Loss tracking ─────────────────────────────────────────────────────────
    lost_reason = Column(
        Enum(LeadLostReason, name="lead_lost_reason"),
        nullable=True,
    )
    lost_notes = Column(Text, nullable=True)

    # ── Conversion link ───────────────────────────────────────────────────────
    # When the lead is WON, we point to the patient record they became.
    # SET NULL on cascade so deleting a Patient doesn't lose lead history.
    converted_patient_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patients.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # ── Provenance for backfill from callback_requests ───────────────────────
    # When a lead was created by importing a CallbackRequest, this points
    # back so the migration is idempotent and we can audit the import.
    source_callback_request_id = Column(
        UUID(as_uuid=True),
        ForeignKey("callback_requests.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )

    # ── SLA alert throttle (S5) ──────────────────────────────────────────────
    # When the sweep_stale_leads task last alerted on this lead. Throttles
    # re-alerts so a stuck NEW lead doesn't ping the owner every 5 minutes.
    last_sla_alert_at = Column(DateTime(timezone=True), nullable=True)

    # ── Score (S12-01) ───────────────────────────────────────────────────────
    # Denormalised so list / sort queries don't recompute per row. The
    # service writes both columns + factors_jsonb atomically; the DB
    # CHECK constraint (range 0..100) is the safety net.
    score             = Column(Integer, nullable=False, server_default="0")
    score_bucket      = Column(
        Enum(LeadScoreBucket, name="lead_score_bucket", create_type=False),
        nullable=False,
        default=LeadScoreBucket.COLD,
        server_default=LeadScoreBucket.COLD.value,
    )
    # List of {"category", "factor", "points"} dicts; powers the
    # "Why this score?" panel in the UI.
    score_factors     = Column(JSONB, nullable=False, server_default="'[]'::jsonb")
    score_updated_at  = Column(DateTime(timezone=True), nullable=True)

    # ── Relationships ────────────────────────────────────────────────────────
    owner               = relationship("User", foreign_keys=[owner_id])
    converted_patient   = relationship("Patient", foreign_keys=[converted_patient_id])
    activities          = relationship(
        "LeadActivity",
        back_populates="lead",
        cascade="all, delete-orphan",
        order_by="desc(LeadActivity.occurred_at)",
    )

    __table_args__ = (
        # Common queries are pipeline view per branch (stage + branch),
        # and "my leads" (owner + stage). One composite covers both.
        Index("ix_leads_branch_stage_created", "branch_id", "stage", "created_at"),
        Index("ix_leads_owner_stage",          "owner_id",  "stage"),
        # S6: CPL aggregation walks leads by campaign over a date window.
        # Without this index, the dashboard does a seq scan of leads
        # every time someone changes the date filter.
        Index("ix_leads_utm_campaign_created", "utm_campaign", "created_at"),
    )


class LeadActivityType(str, enum.Enum):
    CREATED       = "CREATED"
    ASSIGNED      = "ASSIGNED"
    CONTACTED     = "CONTACTED"
    NOTE          = "NOTE"
    STAGE_CHANGE  = "STAGE_CHANGE"
    CONVERTED     = "CONVERTED"
    LOST          = "LOST"


class LeadActivity(UUIDMixin, Base):
    """
    Append-only activity log for a lead. Every staff touch produces one
    row. Designed so we can answer:

      - Who has worked this lead?
      - When was the customer last contacted?
      - Why is the lead still in NEW after 7 days? (no activity = neglect)

    Why no TimestampMixin: ``occurred_at`` is the authoritative time and
    is set by the service at write time. created_at/updated_at would
    just be noise.
    """
    __tablename__ = "lead_activities"

    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    activity_type = Column(
        Enum(LeadActivityType, name="lead_activity_type"),
        nullable=False,
    )
    channel = Column(String(30), nullable=True)   # "call" | "whatsapp" | "email" | "in_person" | null
    summary = Column(Text, nullable=True)
    occurred_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=__import__("sqlalchemy").text("now()"),
    )

    lead = relationship("Lead", back_populates="activities")
    user = relationship("User", foreign_keys=[user_id])
