"""
Recommendation engine models — S15-01.

Three tables that implement the rule + CF hybrid recommendation engine:

  Recommendation              one row per (patient, type, item) — composite unique
  RecommendationInteraction   append-only audit log
  CfItemSimilarity            precomputed item-item similarity matrix

Design notes
------------

**Why a single Recommendation table for all types.** The seven rec types
(NEXT_PACKAGE, COMPLEMENTARY_SERVICE, REENGAGEMENT, POST_TREATMENT_FOLLOWUP,
PLATEAU_RESPONSE, GOAL_REACHED_UPSELL, BIRTHDAY_OFFER) share 90% of the same
columns: patient, score, reason, lifecycle timestamps. Splitting by type
would mean N tables with N near-identical schemas and N times the index
maintenance. The polymorphic ``item_id + item_kind`` columns are the price
of admission.

**Why a separate interaction log.** The Recommendation row tells you the
current state. The InteractionLog tells you how it got there. Without it,
debugging "why did this rec disappear yesterday afternoon?" requires
audit-log archaeology in the application logs. With it, one query.

**Why precomputed CF, not on-demand.** Computing item-item cosine
similarity over the (patient × service) interaction matrix takes 30+
seconds on a clinic with a few hundred patients. We can't do that on
every page load. The weekly Beat job rebuilds the table; reads during
scoring are sub-millisecond.

**Why RESTRICT on converted_invoice_id (not CASCADE).** If a finalised
invoice is deleted (which it shouldn't be — invoice deletion goes
through credit-note flow), we want the rec row to NULL out rather than
disappear. The conversion event is auditable evidence the recommendation
worked; we don't want a stale invoice delete erasing it.

**Why item_kind as a column, not a polymorphic FK pattern.** Tried the
polymorphic-association pattern in earlier work; the SQLAlchemy
ergonomics are awful (every read needs a manual switch on kind). A
plain string column plus app-layer routing is uglier but works.
"""
from __future__ import annotations

import enum

from sqlalchemy import (
    Column, DateTime, Enum, ForeignKey, Index, Integer, Numeric, String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


# ─── Enums ──────────────────────────────────────────────────────────────────

class RecommendationType(str, enum.Enum):
    NEXT_PACKAGE            = "NEXT_PACKAGE"
    COMPLEMENTARY_SERVICE   = "COMPLEMENTARY_SERVICE"
    REENGAGEMENT            = "REENGAGEMENT"
    POST_TREATMENT_FOLLOWUP = "POST_TREATMENT_FOLLOWUP"
    PLATEAU_RESPONSE        = "PLATEAU_RESPONSE"
    GOAL_REACHED_UPSELL     = "GOAL_REACHED_UPSELL"
    BIRTHDAY_OFFER          = "BIRTHDAY_OFFER"


class RecommendationStatus(str, enum.Enum):
    OPEN      = "OPEN"
    SNOOZED   = "SNOOZED"
    DISMISSED = "DISMISSED"
    CONVERTED = "CONVERTED"
    EXPIRED   = "EXPIRED"


class RecommendationConfidence(str, enum.Enum):
    LOW    = "LOW"
    MEDIUM = "MEDIUM"
    HIGH   = "HIGH"


class RecommendationSource(str, enum.Enum):
    RULE   = "RULE"
    CF     = "CF"
    HYBRID = "HYBRID"


class RecommendationInteractionKind(str, enum.Enum):
    GENERATED  = "GENERATED"
    SHOWN      = "SHOWN"
    SNOOZED    = "SNOOZED"
    DISMISSED  = "DISMISSED"
    RESURFACED = "RESURFACED"
    CONVERTED  = "CONVERTED"


# ─── Recommendation ─────────────────────────────────────────────────────────

class Recommendation(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "recommendations"
    # The "one (patient, type, item)" partial unique lives in raw SQL
    # because it uses COALESCE on item_id — declarative can't express it.
    __table_args__ = (
        Index("ix_recommendations_branch_recent", "branch_id", "generated_at"),
    )

    patient_id = Column(UUID(as_uuid=True),
                        ForeignKey("patients.id", ondelete="CASCADE"),
                        nullable=False)
    branch_id  = Column(UUID(as_uuid=True),
                        ForeignKey("branches.id", ondelete="CASCADE"),
                        nullable=False)

    recommendation_type = Column(Enum(RecommendationType,
                                      name="recommendation_type", create_type=False),
                                 nullable=False)
    status              = Column(Enum(RecommendationStatus,
                                      name="recommendation_status", create_type=False),
                                 nullable=False,
                                 default=RecommendationStatus.OPEN,
                                 server_default=RecommendationStatus.OPEN.value)
    source              = Column(Enum(RecommendationSource,
                                      name="recommendation_source", create_type=False),
                                 nullable=False)
    confidence          = Column(Enum(RecommendationConfidence,
                                      name="recommendation_confidence", create_type=False),
                                 nullable=False)

    # Polymorphic by recommendation_type. ``item_kind`` is 'service' or
    # 'package'; NULL for type-only recs (some BIRTHDAY_OFFER, some
    # REENGAGEMENT cases).
    item_id   = Column(UUID(as_uuid=True), nullable=True)
    item_kind = Column(String(40), nullable=True)

    score        = Column(Numeric(4, 3), nullable=False)
    reason       = Column(Text, nullable=False)
    factors_jsonb = Column(JSONB, nullable=False, default=dict, server_default="{}")

    generated_at  = Column(DateTime(timezone=True), nullable=False)
    shown_at      = Column(DateTime(timezone=True), nullable=True)
    snoozed_until = Column(DateTime(timezone=True), nullable=True)
    dismissed_at  = Column(DateTime(timezone=True), nullable=True)
    converted_at  = Column(DateTime(timezone=True), nullable=True)

    converted_invoice_id      = Column(UUID(as_uuid=True),
                                       ForeignKey("invoices.id", ondelete="SET NULL"),
                                       nullable=True)
    converted_invoice_item_id = Column(Integer,
                                       ForeignKey("invoice_items.id", ondelete="SET NULL"),
                                       nullable=True)

    expires_at = Column(DateTime(timezone=True), nullable=True)

    patient = relationship("Patient", foreign_keys=[patient_id])
    branch  = relationship("Branch",  foreign_keys=[branch_id])


# ─── RecommendationInteraction ──────────────────────────────────────────────

class RecommendationInteraction(UUIDMixin, Base):
    __tablename__ = "recommendation_interactions"
    __table_args__ = (
        Index("ix_rec_interactions_rec_occurred", "recommendation_id", "occurred_at"),
    )

    recommendation_id = Column(UUID(as_uuid=True),
                               ForeignKey("recommendations.id", ondelete="CASCADE"),
                               nullable=False)
    kind             = Column(Enum(RecommendationInteractionKind,
                                   name="recommendation_interaction_kind", create_type=False),
                              nullable=False)
    actor_user_id    = Column(UUID(as_uuid=True),
                              ForeignKey("users.id", ondelete="SET NULL"),
                              nullable=True)
    note             = Column(Text, nullable=True)
    detail_jsonb     = Column(JSONB, nullable=False, default=dict, server_default="{}")
    occurred_at      = Column(DateTime(timezone=True), nullable=False)


# ─── CfItemSimilarity ──────────────────────────────────────────────────────

class CfItemSimilarity(UUIDMixin, Base):
    __tablename__ = "cf_item_similarities"
    __table_args__ = (
        Index("ix_cf_item_a_similarity", "branch_id", "item_a_id", "similarity"),
    )

    branch_id   = Column(UUID(as_uuid=True),
                         ForeignKey("branches.id", ondelete="CASCADE"),
                         nullable=False)
    item_a_id   = Column(UUID(as_uuid=True), nullable=False)
    item_a_kind = Column(String(40), nullable=False)
    item_b_id   = Column(UUID(as_uuid=True), nullable=False)
    item_b_kind = Column(String(40), nullable=False)
    similarity  = Column(Numeric(5, 4), nullable=False)
    rebuilt_at  = Column(DateTime(timezone=True), nullable=False)
