"""
Ad platform models — S6.

Three tables form the ad-attribution domain:

  ad_accounts      A credentialled connection to a single Meta or Google
                   ad account. There may be many (one per branch, one
                   per business entity). Credentials are encrypted at
                   rest using the same EncryptedString field type as
                   patient PII (S2.5 pattern).

  ad_campaigns     A campaign as the provider sees it. Mirrors what the
                   provider returns from its campaigns endpoint. We
                   pull the list periodically so the dashboard can name
                   campaigns by their human label rather than by the
                   numeric utm_campaign value the URL carries.

  ad_spend_daily   Daily-grained spend, impressions, and clicks per
                   campaign. The grain is intentional: hourly would be
                   too much data for the dashboard's typical 30-90 day
                   window, weekly hides the day-of-week pattern that
                   matters for clinic ad management.

What lives WHERE
----------------
- The Lead model carries utm_* and click IDs (S6.1). That's the
  per-lead attribution.
- These three tables carry the campaign-level spend that we join leads
  against to compute CPL.

Why not store CPL itself
------------------------
CPL is a derived metric. Storing it would mean recomputing on every
lead-stage change and every spend-row update — and getting that right
is harder than computing on read. The CPL aggregation query is cheap
(few hundred rows for a 90-day window). Compute on read.

Why utm_campaign is a *string* match, not a FK
----------------------------------------------
The Lead.utm_campaign column carries whatever the URL had — which is
free-form copy from the marketing team. The AdCampaign.name from the
provider may or may not match exactly (marketing renames campaigns,
provider IDs differ from URL slugs, etc). The reconciliation lives in
the analytics layer where the looseness can be handled with a
case-insensitive match and an "unmatched" bucket on the dashboard.
Making it a FK would force a rigidity that the data does not have.
"""
from __future__ import annotations

import enum

from sqlalchemy import (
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
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.types import EncryptedString

from .base import Base, TimestampMixin, UUIDMixin


class AdProvider(str, enum.Enum):
    META   = "META"
    GOOGLE = "GOOGLE"


class AdAccountStatus(str, enum.Enum):
    ACTIVE      = "ACTIVE"
    DISABLED    = "DISABLED"
    AUTH_FAILED = "AUTH_FAILED"
    # FIXTURE is set by the fixture adapter so we can demo without real
    # credentials. Sync tasks treat it like ACTIVE but never touch the
    # network.
    FIXTURE     = "FIXTURE"


class AdAccount(UUIDMixin, TimestampMixin, Base):
    """
    A credentialled connection to one Meta or Google ad account.

    A clinic typically has one Meta and one Google account. Larger
    franchisees may have multiples (per-region splits). Per-branch
    scoping is optional — a national campaign with attribution to many
    branches lives on branch_id=NULL.
    """
    __tablename__ = "ad_accounts"

    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    provider = Column(
        Enum(AdProvider, name="ad_provider"),
        nullable=False,
        index=True,
    )
    # The provider's account identifier (Meta: act_1234567; Google: 123-456-7890)
    external_account_id = Column(String(50), nullable=False)
    display_name = Column(String(200), nullable=False)

    # Credentials. Encrypted at rest using the same envelope key as
    # patient PII. Pydantic schemas at the API layer scrub these out of
    # the response payload — they are never returned to the client.
    access_token   = Column(EncryptedString, nullable=True)  # Meta
    refresh_token  = Column(EncryptedString, nullable=True)  # Google
    developer_token = Column(EncryptedString, nullable=True)  # Google
    extra_credentials_json = Column(EncryptedString, nullable=True)  # forward-compat

    status = Column(
        Enum(AdAccountStatus, name="ad_account_status"),
        nullable=False,
        default=AdAccountStatus.ACTIVE,
        server_default=AdAccountStatus.ACTIVE.value,
    )

    # Last successful sync — used by the daily job to decide what
    # window to pull, and by the dashboard's "data freshness" indicator.
    last_synced_at = Column(DateTime(timezone=True), nullable=True)
    # Last error from a sync attempt (truncated to 1k). Cleared on a
    # successful sync. The frontend surfaces this on the AdAccounts page.
    last_error = Column(Text, nullable=True)

    # Relationships
    campaigns     = relationship("AdCampaign", back_populates="account",
                                  cascade="all, delete-orphan")
    spend_records = relationship("AdSpendDaily", back_populates="account",
                                  cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("provider", "external_account_id",
                         name="uq_ad_accounts_provider_external"),
        Index("ix_ad_accounts_provider_status", "provider", "status"),
    )


class AdCampaign(UUIDMixin, TimestampMixin, Base):
    """
    A campaign mirrored from the provider. We refresh the list on each
    sync — campaigns appear / disappear / get renamed all the time and
    we want the dashboard to keep up.

    Why we don't delete campaigns when they vanish from the provider:
    we still need them for historical reports. The provider may stop
    returning a paused campaign in its "active" listing but we want to
    show last quarter's ROI for it. Soft-state via status + last_seen_at.
    """
    __tablename__ = "ad_campaigns"

    ad_account_id = Column(
        UUID(as_uuid=True),
        ForeignKey("ad_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Provider's campaign ID (numeric for Meta, numeric for Google).
    # We index this because lead intake DOES NOT carry the provider ID
    # — it carries utm_campaign which is the human name — so the join
    # happens by name. But admin actions (re-sync this one campaign,
    # disable this campaign) go by external_id.
    external_campaign_id = Column(String(50), nullable=False)
    # Free-text campaign name as the provider sees it. We compare
    # case-insensitively against Lead.utm_campaign.
    name = Column(String(300), nullable=False)
    # The provider's status string. Not constrained — providers add new
    # ones (DELETED, ARCHIVED, etc) and we just want to surface them.
    provider_status = Column(String(50), nullable=True)
    objective       = Column(String(50), nullable=True)
    # Marketing structure — useful for granular ROI views in a later sprint.
    adset_id        = Column(String(50), nullable=True)
    ad_id           = Column(String(50), nullable=True)
    last_seen_at    = Column(DateTime(timezone=True), nullable=True)

    account = relationship("AdAccount", back_populates="campaigns")
    spend_records = relationship("AdSpendDaily", back_populates="campaign",
                                  cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("ad_account_id", "external_campaign_id",
                         name="uq_ad_campaigns_account_external"),
        # Name lookups happen during analytics. ILIKE on a non-trigram-
        # indexed text column would be slow at scale; this gets us the
        # cheap case-insensitive exact match path.
        Index("ix_ad_campaigns_name_lower", func.lower(name)),
    )


class AdSpendDaily(UUIDMixin, Base):
    """
    Per-campaign, per-day spend record.

    No TimestampMixin: we keep our own `last_synced_at` because we
    re-fetch yesterday's spend for a few days (the provider sometimes
    revises numbers within 72h as it deduplicates). updated_at as a
    side-effect of every sync would obscure what we actually care
    about: "was this row revised after I looked at it?"
    """
    __tablename__ = "ad_spend_daily"

    ad_account_id = Column(
        UUID(as_uuid=True),
        ForeignKey("ad_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ad_campaign_id = Column(
        UUID(as_uuid=True),
        ForeignKey("ad_campaigns.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Day of spend in the provider's timezone (we normalise to IST in
    # the analytics layer). UTC date would be off-by-one for spend
    # incurred between 18:30 UTC and midnight local.
    spend_date = Column(Date, nullable=False, index=True)

    impressions = Column(Integer, nullable=False, server_default="0")
    clicks      = Column(Integer, nullable=False, server_default="0")
    # Stored in the provider's currency. Almost always INR for an
    # Indian clinic, but we keep currency explicit so a global rollout
    # doesn't silently sum dollars and rupees.
    spend       = Column(Numeric(12, 2), nullable=False, server_default="0")
    currency    = Column(String(3), nullable=False, server_default="INR")

    last_synced_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    account  = relationship("AdAccount",  back_populates="spend_records")
    campaign = relationship("AdCampaign", back_populates="spend_records")

    __table_args__ = (
        # The hot path: upsert on (campaign_id, date). Without this
        # unique key, re-running yesterday's sync would duplicate rows.
        UniqueConstraint("ad_campaign_id", "spend_date",
                         name="uq_ad_spend_campaign_date"),
        # The analytics query path: walk all spend for an account over a
        # date window, group by campaign.
        Index("ix_ad_spend_account_date", "ad_account_id", "spend_date"),
    )
