"""
WhatsAppMessage model — S29.

Persistent store for the WhatsApp conversation thread shown in the
Communications → WhatsApp inbox. Holds BOTH directions:

  INBOUND  — a message the customer sent to the clinic number. Created by
             the inbound webhook (app/comms/inbound.py). Each inbound row
             also drives lead creation/attachment.
  OUTBOUND — a free-text reply a staff member sent back from the inbox.
             Persisted so the thread renders as a real two-sided
             conversation rather than a one-way feed.

Why a dedicated table (vs the Redis comms log)
----------------------------------------------
The Redis comms log (app/comms/service.py) is a 7-day ring buffer keyed by
branch — fine for "did the reminder go out?" telemetry, useless for a
durable conversation. An inbox needs: ordering, unread state, lead linkage,
and retention beyond a week. That is a table.

Why ``wa_id`` is stored in clear (and ``body`` is encrypted)
------------------------------------------------------------
``wa_id`` is the contact's WhatsApp phone (digits only) and is the natural
thread/group/sort key. We cannot group threads on an EncryptedString column
(every read decrypts in Python; you can't GROUP BY it). Staff already see
this number inside the WhatsApp Business app itself, so storing it as the
conversation key is an accepted, deliberate trade-off. Message ``body`` —
the actual conversation content — IS encrypted at rest via EncryptedString,
matching how patient/lead PII is handled (S2.5). The linked Lead's own
``phone`` column remains encrypted as before.

Idempotency
-----------
Meta retries webhook deliveries aggressively and re-sends the same message
on any non-2xx. ``wa_message_id`` (Meta's ``wamid.*``) is UNIQUE; the
inbound handler inserts before doing side effects and treats an
IntegrityError as "already processed".

Branch scope
------------
All branches share one clinic WhatsApp number (S29 decision), so inbound
rows land with ``branch_id = NULL`` and the inbox is intentionally global
(not branch-filtered). When front desk later assigns the resulting lead to
a branch, the message rows stay NULL — they belong to the shared number,
not a branch.
"""
from __future__ import annotations

import enum

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.types import EncryptedString

from .base import Base, UUIDMixin


class WhatsAppDirection(str, enum.Enum):
    INBOUND  = "INBOUND"
    OUTBOUND = "OUTBOUND"


class WhatsAppMessage(UUIDMixin, Base):
    __tablename__ = "whatsapp_messages"

    # Meta's per-message id (wamid.*). Unique → dedup key. Nullable because a
    # graceful-degraded outbound send (WABA not configured) has no provider id
    # but we still want the reply in the thread.
    wa_message_id = Column(String(128), nullable=True, unique=True)

    direction = Column(
        String(10),  # stored as WhatsAppDirection value; see migration enum
        nullable=False,
        index=True,
    )

    # Contact's WhatsApp phone (digits, e.g. "919876543210"). Thread key.
    wa_id = Column(String(32), nullable=False, index=True)

    # WhatsApp profile display name from the inbound `contacts[]` block.
    profile_name = Column(String(200), nullable=True)

    # Lead this conversation belongs to. SET NULL so deleting a lead doesn't
    # destroy the message history (audit / re-link).
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # NULL for the shared clinic number (S29). Present only if a future
    # per-branch number mapping is introduced.
    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # text | image | document | audio | video | sticker | location | contacts
    # | button | interactive | unsupported
    msg_type = Column(String(24), nullable=False, server_default="text")

    # Conversation content (encrypted at rest). For non-text inbound messages
    # this holds a short human placeholder, e.g. "[image]" or a caption.
    body = Column(EncryptedString, nullable=True)

    # Outbound delivery status mirrored from later status webhooks
    # (sent/delivered/read/failed). NULL for inbound.
    status = Column(String(20), nullable=True)

    # Meta's message timestamp (epoch → tz-aware). Authoritative ordering for
    # inbound; outbound uses created_at.
    wa_timestamp = Column(DateTime(timezone=True), nullable=True)

    # Full raw payload slice for debugging mis-parsed / new message types.
    raw = Column(JSONB, nullable=True)

    # Unread tracking. Inbound rows start unread (NULL); set when a staff
    # member opens the thread. Always NULL for outbound.
    read_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    lead = relationship("Lead", foreign_keys=[lead_id])

    __table_args__ = (
        # Inbox thread list: newest message per wa_id.
        Index("ix_wa_messages_wa_id_created", "wa_id", "created_at"),
        # Unread badge: count inbound rows with read_at IS NULL.
        Index("ix_wa_messages_direction_read", "direction", "read_at"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return (
            f"<WhatsAppMessage {self.direction} wa_id={self.wa_id} "
            f"type={self.msg_type}>"
        )
