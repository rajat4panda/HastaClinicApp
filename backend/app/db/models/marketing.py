"""
Marketing automation engine — SQLAlchemy models (S16-02).

Eight tables in one module, because they form a single feature surface
and importing them in lockstep is cleaner than scattering across files.

Hierarchy
---------

  MarketingSegment       — saved patient query (rules)
  MarketingStaticList    — frozen audience snapshot
       └── MarketingStaticListMember (M:N)

  MarketingCampaign      — campaign definition
       └── CampaignEnrollment   — one patient × campaign × trigger
                ├── CampaignSend       — per-step audit
                │      └── CampaignEngagement   — webhook-driven events
                └── CampaignConversion  — attributed downstream invoice

Why all enums are str-valued
----------------------------
The migration uses VARCHAR + CHECK constraints rather than Postgres
ENUM types, matching the convention in other S15/S14 models. Migrations
that add a new value to a CHECK constraint are simpler than enum-alter
migrations, and string comparisons are faster than enum casts on hot
paths like the Beat-tick scan.
"""
from __future__ import annotations

import enum

from sqlalchemy import (
    Column, Date, DateTime, ForeignKey, Index, Integer, Numeric, String,
    Text, Boolean,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


# ── Enums (string values; align with migration CHECK constraints) ───────────


class CampaignStatus(str, enum.Enum):
    DRAFT    = "DRAFT"
    ACTIVE   = "ACTIVE"
    PAUSED   = "PAUSED"
    ARCHIVED = "ARCHIVED"


class AudienceKind(str, enum.Enum):
    SEGMENT      = "SEGMENT"
    STATIC_LIST  = "STATIC_LIST"
    TRIGGER_ONLY = "TRIGGER_ONLY"   # No precomputed audience; event-driven only


class TriggerKind(str, enum.Enum):
    EVENT  = "EVENT"   # Driven by domain events (lead.score_bucket_crossed, ...)
    CRON   = "CRON"    # Driven by scheduled segment-evaluation tick
    MANUAL = "MANUAL"  # Admin clicks "send now" on a static list


class EnrollmentStatus(str, enum.Enum):
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED   = "COMPLETED"
    STOPPED     = "STOPPED"


class EnrollmentSource(str, enum.Enum):
    EVENT  = "EVENT"
    CRON   = "CRON"
    MANUAL = "MANUAL"


class SendChannel(str, enum.Enum):
    WHATSAPP = "whatsapp"
    EMAIL    = "email"
    SMS      = "sms"          # S16 — used both as direct channel and as WABA fallback


class SendStatus(str, enum.Enum):
    SENT    = "SENT"
    FAILED  = "FAILED"
    SKIPPED = "SKIPPED"


class EngagementKind(str, enum.Enum):
    DELIVERED    = "DELIVERED"
    READ         = "READ"          # WhatsApp 'read' or email 'open'
    CLICKED      = "CLICKED"
    BOUNCED      = "BOUNCED"
    REPLIED      = "REPLIED"
    UNSUBSCRIBED = "UNSUBSCRIBED"
    FAILED       = "FAILED"


class ConversionKind(str, enum.Enum):
    INVOICE_FINALIZED   = "INVOICE_FINALIZED"
    APPOINTMENT_BOOKED  = "APPOINTMENT_BOOKED"


# S16.5-lite — Preference change source. Append-only audit.
class PreferenceChangeSource(str, enum.Enum):
    CUSTOMER_APP     = "customer_app"
    STAFF_ADMIN      = "staff_admin"
    UNSUBSCRIBE_LINK = "unsubscribe_link"
    WEBHOOK_REPLY    = "webhook_reply"
    IMPORT           = "import"
    SYSTEM_BACKFILL  = "system_backfill"


# ── Segments + Lists ────────────────────────────────────────────────────────


class MarketingSegment(UUIDMixin, TimestampMixin, Base):
    """A saved patient-audience query.

    ``rules`` is a list of {field, op, value} clauses, AND-combined by
    the evaluator. Supported fields/ops are validated by
    ``services/marketing_segments.py``; the column itself is permissive
    so that future fields ship as code-only changes.
    """
    __tablename__ = "marketing_segments"

    branch_id   = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"),
                         nullable=False, index=True)
    name        = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    rules       = Column(JSONB, nullable=False, default=list, server_default="[]")
    is_archived = Column(Boolean, nullable=False, default=False, server_default="false")
    created_by  = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"),
                         nullable=True)


class MarketingStaticList(UUIDMixin, Base):
    """A frozen snapshot of patients.

    Members are added via the API once, then the list is the audience
    for a one-off broadcast. ``member_count`` is denormalised so the UI
    can show the audience size without a count(*) per list.
    """
    __tablename__ = "marketing_static_lists"

    branch_id    = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"),
                          nullable=False, index=True)
    name         = Column(String(200), nullable=False)
    description  = Column(Text, nullable=True)
    member_count = Column(Integer, nullable=False, default=0, server_default="0")
    created_by   = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"),
                          nullable=True)
    created_at   = Column(DateTime(timezone=True), nullable=False,
                          server_default="now()")

    members = relationship(
        "MarketingStaticListMember", cascade="all, delete-orphan", lazy="dynamic",
    )


class MarketingStaticListMember(Base):
    """List ↔ patient join. Composite PK enforces dedup."""
    __tablename__ = "marketing_static_list_members"

    list_id    = Column(UUID(as_uuid=True),
                        ForeignKey("marketing_static_lists.id", ondelete="CASCADE"),
                        primary_key=True)
    patient_id = Column(UUID(as_uuid=True),
                        ForeignKey("patients.id", ondelete="CASCADE"),
                        primary_key=True)
    added_at   = Column(DateTime(timezone=True), nullable=False,
                        server_default="now()")


# ── Campaigns ───────────────────────────────────────────────────────────────


class MarketingCampaign(UUIDMixin, TimestampMixin, Base):
    """A trigger-based marketing campaign.

    Lifecycle: DRAFT → ACTIVE → PAUSED → ACTIVE → ARCHIVED.

    ``steps`` is the multi-step sequence. v1 supports 1 or 2 steps:

      step 0: fires at enrollment (delay_hours=0)
      step 1: fires step-1.delay_hours later, only if not engaged

    Each step is:
      {
        "step_index": 0,
        "delay_hours": 0 | 72,
        "channel":    "whatsapp" | "email",
        "template_key": "lapsed_winback",
        "skip_if_engaged": true | false
      }

    ``trigger_config`` shape depends on ``trigger_kind``:
      EVENT:  {"event_name": "lead.score_bucket_crossed",
               "filter": {"new_bucket": "HOT"}}
      CRON:   {"cron": "0 9 * * *", "tz": "Asia/Kolkata"}
              — for daily segment refresh; one-off broadcasts use MANUAL
      MANUAL: {} — admin clicks "Send now"

    ``sent_today_count`` is reset to 0 when ``sent_today_date`` is not
    today's date. The dispatcher checks ``sent_today_count < max_per_day``
    before each send and increments after success. Per-day throttle, per
    campaign per branch.
    """
    __tablename__ = "marketing_campaigns"

    branch_id          = Column(UUID(as_uuid=True),
                                ForeignKey("branches.id", ondelete="RESTRICT"),
                                nullable=False, index=True)
    name               = Column(String(200), nullable=False)
    description        = Column(Text, nullable=True)
    status             = Column(String(20), nullable=False,
                                default="DRAFT", server_default="DRAFT")
    audience_kind      = Column(String(20), nullable=False)
    audience_ref_id    = Column(UUID(as_uuid=True), nullable=True)
    trigger_kind       = Column(String(20), nullable=False)
    trigger_config     = Column(JSONB, nullable=False, default=dict, server_default="{}")
    steps              = Column(JSONB, nullable=False, default=list, server_default="[]")
    max_per_day        = Column(Integer, nullable=False, default=500, server_default="500")
    quiet_hours_start  = Column(Integer, nullable=False, default=9,  server_default="9")
    quiet_hours_end    = Column(Integer, nullable=False, default=21, server_default="21")
    throttle_days      = Column(Integer, nullable=False, default=14, server_default="14")
    start_at           = Column(DateTime(timezone=True), nullable=True)
    end_at             = Column(DateTime(timezone=True), nullable=True)
    sent_today_count   = Column(Integer, nullable=False, default=0, server_default="0")
    sent_today_date    = Column(Date, nullable=True)
    created_by         = Column(UUID(as_uuid=True),
                                ForeignKey("users.id", ondelete="SET NULL"),
                                nullable=True)

    enrollments = relationship(
        "CampaignEnrollment", cascade="all, delete-orphan", lazy="dynamic",
    )


# ── Enrollments + Sends + Engagement + Conversions ──────────────────────────


class CampaignEnrollment(UUIDMixin, Base):
    """One patient × one campaign × one trigger instance.

    ``current_step`` points at the *next* step to fire. After step N is
    SENT, it's incremented to N+1 and ``next_step_due_at`` set to the
    SENT time + step N+1's delay_hours.

    When ``current_step`` >= len(campaign.steps), the enrollment is
    marked COMPLETED.

    A STOPPED enrollment carries a ``stop_reason`` — opt-out,
    branch-disabled, manual-stop, expired (campaign ended).
    """
    __tablename__ = "campaign_enrollments"

    campaign_id      = Column(UUID(as_uuid=True),
                              ForeignKey("marketing_campaigns.id", ondelete="CASCADE"),
                              nullable=False, index=True)
    patient_id       = Column(UUID(as_uuid=True),
                              ForeignKey("patients.id", ondelete="CASCADE"),
                              nullable=False, index=True)
    branch_id        = Column(UUID(as_uuid=True),
                              ForeignKey("branches.id", ondelete="RESTRICT"),
                              nullable=False)
    enrolled_at      = Column(DateTime(timezone=True), nullable=False,
                              server_default="now()")
    source           = Column(String(20), nullable=False)
    source_payload   = Column(JSONB, nullable=False, default=dict, server_default="{}")
    current_step     = Column(Integer, nullable=False, default=0, server_default="0")
    status           = Column(String(20), nullable=False,
                              default="IN_PROGRESS", server_default="IN_PROGRESS")
    next_step_due_at = Column(DateTime(timezone=True), nullable=True)
    completed_at     = Column(DateTime(timezone=True), nullable=True)
    stopped_at       = Column(DateTime(timezone=True), nullable=True)
    stop_reason      = Column(String(80), nullable=True)

    sends = relationship(
        "CampaignSend", cascade="all, delete-orphan", lazy="dynamic",
    )


class CampaignSend(UUIDMixin, Base):
    """Per-step send audit.

    One row per (enrollment, step_index, attempt) — if a step is SKIPPED
    because of quiet-hours or opt-out, we still write a row so the
    audit trail is complete.

    Both PII fields (``to_phone_suffix``, ``to_email_redacted``) are
    deliberately partial — the full phone/email lives on the Patient
    row already, and storing it again here would multiply the GDPR
    surface for no operational gain. The suffix/redacted form is enough
    to investigate "did it ring my phone, or was it sent to the wrong
    number".
    """
    __tablename__ = "campaign_sends"

    enrollment_id       = Column(UUID(as_uuid=True),
                                 ForeignKey("campaign_enrollments.id", ondelete="CASCADE"),
                                 nullable=False, index=True)
    campaign_id         = Column(UUID(as_uuid=True),
                                 ForeignKey("marketing_campaigns.id", ondelete="CASCADE"),
                                 nullable=False)
    patient_id          = Column(UUID(as_uuid=True),
                                 ForeignKey("patients.id", ondelete="CASCADE"),
                                 nullable=False)
    branch_id           = Column(UUID(as_uuid=True),
                                 ForeignKey("branches.id", ondelete="RESTRICT"),
                                 nullable=False)
    step_index          = Column(Integer, nullable=False)
    channel             = Column(String(20), nullable=False)
    # A/B variant identifier (e.g., "A", "B"). NULL for campaigns without
    # variants. The dispatcher picks via hash(enrollment_id + step_index)
    # so a given enrollment always sees the same variant at a given step
    # (consistent A/B per patient).
    variant_id          = Column(String(20), nullable=True)
    status              = Column(String(20), nullable=False)
    skip_reason         = Column(String(80), nullable=True)
    template_key        = Column(String(120), nullable=False)
    provider_message_id = Column(String(255), nullable=True)
    to_phone_suffix     = Column(String(4),   nullable=True)
    to_email_redacted   = Column(String(120), nullable=True)
    # S16 — when this send is an automatic SMS retry after a WhatsApp
    # failure, points back to the original send. NULL otherwise. Lets
    # the performance report distinguish "real" sends from fallback chains.
    fallback_from_send_id = Column(
        UUID(as_uuid=True),
        ForeignKey("campaign_sends.id", ondelete="SET NULL"),
        nullable=True,
    )
    sent_at             = Column(DateTime(timezone=True), nullable=False,
                                 server_default="now()")
    error               = Column(Text, nullable=True)

    engagements = relationship(
        "CampaignEngagement", cascade="all, delete-orphan", lazy="dynamic",
    )


class CampaignEngagement(UUIDMixin, Base):
    """Webhook-derived engagement events.

    For WABA, comes via the existing /comms/webhook/waba endpoint, which
    already verifies HMAC. For SendGrid, comes via the new
    /comms/webhook/sendgrid endpoint, which verifies the EventWebhook
    signature.

    A single send may produce multiple engagement rows (DELIVERED, then
    READ, then CLICKED). The N+1 step is gated on whether any engagement
    of kind in {READ, CLICKED, REPLIED} exists for the step-N send.
    """
    __tablename__ = "campaign_engagement"

    send_id     = Column(UUID(as_uuid=True),
                         ForeignKey("campaign_sends.id", ondelete="CASCADE"),
                         nullable=False, index=True)
    kind        = Column(String(20), nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False,
                         server_default="now()")
    detail      = Column(JSONB, nullable=False, default=dict, server_default="{}")


class CampaignConversion(UUIDMixin, Base):
    """Attributed downstream event.

    Created by the INVOICE_FINALIZED / APPOINTMENT_BOOKED subscriber in
    ``automation/campaign_conversion.py``. Attribution rule: an invoice
    is credited to the most recent campaign enrollment for the patient
    within ``attribution_window_days`` (defaults to 14 days post-step-0
    send for the campaign).

    Unique on (enrollment_id, source_id, kind) prevents double-credit
    if the conversion handler fires twice for the same invoice.
    """
    __tablename__ = "campaign_conversions"

    enrollment_id           = Column(UUID(as_uuid=True),
                                     ForeignKey("campaign_enrollments.id", ondelete="CASCADE"),
                                     nullable=False, index=True)
    campaign_id             = Column(UUID(as_uuid=True),
                                     ForeignKey("marketing_campaigns.id", ondelete="CASCADE"),
                                     nullable=False)
    patient_id              = Column(UUID(as_uuid=True),
                                     ForeignKey("patients.id", ondelete="CASCADE"),
                                     nullable=False)
    branch_id               = Column(UUID(as_uuid=True),
                                     ForeignKey("branches.id", ondelete="RESTRICT"),
                                     nullable=False)
    kind                    = Column(String(40), nullable=False)
    source_id               = Column(UUID(as_uuid=True), nullable=False)
    occurred_at             = Column(DateTime(timezone=True), nullable=False)
    attributed_value        = Column(Numeric(12, 2), nullable=False,
                                     default=0, server_default="0")
    attribution_window_days = Column(Integer, nullable=False)
    created_at              = Column(DateTime(timezone=True), nullable=False,
                                     server_default="now()")


# ── S16.5-lite Marketing Preference Audit ──────────────────────────────────


class MarketingPreferenceAudit(UUIDMixin, Base):
    """Append-only audit row for every marketing preference change.

    One row per (patient, channel) toggled. A single customer-app PATCH
    that flips two channels at once writes two rows — that keeps the
    per-channel history queryable without parsing JSON.

    ``customer_id`` is nullable so that staff-driven changes (no logged-in
    customer) and migration backfills can write rows too. ``actor_user_id``
    is set when the change came from a staff user via admin tooling.

    ``ip`` and ``user_agent`` are captured for the customer-app path
    only — defensible record under DPDP §6 / GDPR Art 7 / CAN-SPAM
    §316.5. Both are bounded VARCHARs (64 / 255) so the audit row stays
    a fixed maximum size.
    """
    __tablename__ = "marketing_preference_audit"

    patient_id       = Column(UUID(as_uuid=True),
                              ForeignKey("patients.id", ondelete="CASCADE"),
                              nullable=False, index=True)
    customer_id      = Column(UUID(as_uuid=True),
                              ForeignKey("customers.id", ondelete="SET NULL"),
                              nullable=True)
    channel          = Column(String(20),  nullable=False)
    was_opted_out    = Column(Boolean,     nullable=False)
    became_opted_out = Column(Boolean,     nullable=False)
    source           = Column(String(40),  nullable=False)
    actor_user_id    = Column(UUID(as_uuid=True),
                              ForeignKey("users.id", ondelete="SET NULL"),
                              nullable=True)
    ip               = Column(String(64),  nullable=True)
    user_agent       = Column(String(255), nullable=True)
    note             = Column(Text,        nullable=True)
    changed_at       = Column(DateTime(timezone=True), nullable=False,
                              server_default="now()")
