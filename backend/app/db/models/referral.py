"""
Wallet + Referral models — S9-11.

PatientWallet      one row per patient; current balance + lifetime credit
WalletLedger       append-only credit/debit log with snapshot balances
ReferralEvent      lifecycle state of a referral (PENDING → CREDITED | VOID)

Lifecycle:

  New patient registered with referred_by_code
    → ReferralEvent created in PENDING (referrer_id resolved by lookup)
    → credit_amount snapshotted from config (default ₹500)

  Referee's first appointment marked COMPLETED
    → ReferralEvent flips PENDING → CREDITED
    → WalletLedger CREDIT_REFERRAL row appended on referrer's wallet
    → wallet.balance += credit_amount
    → wallet.lifetime_credit += credit_amount

  Referral voided (e.g. referee cancels, never visits within 90 days)
    → ReferralEvent flips PENDING → VOID
    → no wallet impact

  POS staff applies wallet credit on invoice
    → WalletLedger DEBIT_REDEEM row appended
    → wallet.balance -= amount

Anti-fraud:
  - unique (referee_id) prevents double-counting the same referee
  - Self-referral blocked at service layer (referrer_id != referee_id)
  - Lazy code minting prevents enumeration attacks (patients without
    codes return 404 from /referrals/me, not "this patient exists")
"""
from __future__ import annotations

import enum
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint, Column, DateTime, Enum, ForeignKey, Numeric,
    String, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.models.base import Base


# ── Enums ──────────────────────────────────────────────────────────────────


class WalletLedgerKind(str, enum.Enum):
    CREDIT_REFERRAL = "CREDIT_REFERRAL"
    CREDIT_MANUAL   = "CREDIT_MANUAL"
    DEBIT_REDEEM    = "DEBIT_REDEEM"
    DEBIT_EXPIRY    = "DEBIT_EXPIRY"
    DEBIT_REVERSAL  = "DEBIT_REVERSAL"


class ReferralStatus(str, enum.Enum):
    PENDING  = "PENDING"
    CREDITED = "CREDITED"
    VOID     = "VOID"


# ── Wallet ─────────────────────────────────────────────────────────────────


class PatientWallet(Base):
    __tablename__ = "patient_wallets"
    __table_args__ = (
        CheckConstraint("balance >= 0", name="ck_wallet_balance_nonneg"),
    )

    id              = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    patient_id      = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False, unique=True,
    )
    balance         = Column(Numeric(12, 2), nullable=False, server_default="0")
    # Total credits ever issued — useful for analytics, never decremented
    lifetime_credit = Column(Numeric(12, 2), nullable=False, server_default="0")
    created_at      = Column(DateTime(timezone=True),
                             server_default=func.now(), nullable=False)
    updated_at      = Column(DateTime(timezone=True),
                             server_default=func.now(), onupdate=func.now(),
                             nullable=False)

    patient = relationship("Patient", foreign_keys=[patient_id])


class WalletLedger(Base):
    __tablename__ = "wallet_ledger"

    id              = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    wallet_id       = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("patient_wallets.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind            = Column(
        Enum(WalletLedgerKind, name="wallet_ledger_kind", create_type=False),
        nullable=False,
    )
    # Always positive — sign is implied by kind
    amount          = Column(Numeric(12, 2), nullable=False)
    balance_after   = Column(Numeric(12, 2), nullable=False)
    referral_event_id = Column(PG_UUID(as_uuid=True), nullable=True)
    invoice_id      = Column(PG_UUID(as_uuid=True),
                             ForeignKey("invoices.id"), nullable=True)
    note            = Column(Text, nullable=True)
    performed_by    = Column(PG_UUID(as_uuid=True),
                             ForeignKey("users.id"), nullable=True)
    created_at      = Column(DateTime(timezone=True),
                             server_default=func.now(), nullable=False)


# ── Referrals ──────────────────────────────────────────────────────────────


class ReferralEvent(Base):
    __tablename__ = "referral_events"
    __table_args__ = (
        # Anti-fraud: each patient can be a referee at most once
        UniqueConstraint("referee_id", name="uq_referral_events_referee"),
    )

    id            = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    referrer_id   = Column(PG_UUID(as_uuid=True),
                           ForeignKey("patients.id"), nullable=False)
    referee_id    = Column(PG_UUID(as_uuid=True),
                           ForeignKey("patients.id"), nullable=False)
    # Snapshot of the code at referral time — preserved even if the
    # referrer's code is later regenerated (edge case but worth pinning).
    referrer_code = Column(String(6), nullable=False)

    status = Column(
        Enum(ReferralStatus, name="referral_status", create_type=False),
        nullable=False, server_default="PENDING",
    )
    credit_amount = Column(Numeric(12, 2), nullable=False)

    # Set on transition to CREDITED — the appointment whose completion
    # triggered the credit.
    trigger_appointment_id = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("appointments.id"), nullable=True,
    )
    credited_at = Column(DateTime(timezone=True), nullable=True)
    voided_at   = Column(DateTime(timezone=True), nullable=True)
    void_reason = Column(Text, nullable=True)

    # Set on transition to CREDITED — points to the WalletLedger row
    # we wrote. Not an FK so we can rebuild the link if needed.
    wallet_ledger_id = Column(PG_UUID(as_uuid=True), nullable=True)

    created_at = Column(DateTime(timezone=True),
                        server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True),
                        server_default=func.now(), onupdate=func.now(),
                        nullable=False)

    referrer = relationship("Patient", foreign_keys=[referrer_id])
    referee  = relationship("Patient", foreign_keys=[referee_id])
