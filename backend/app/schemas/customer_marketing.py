"""
S16.5-lite — Customer marketing preferences schemas.

Three booleans + 30-day per-channel send counts. The GET response also
reports the *number of linked patient records* so the customer can see
at a glance whether their toggles will reach across branches.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class MarketingChannelSummary(BaseModel):
    """Per-channel summary visible to the customer in the prefs screen."""
    channel:              str            # "whatsapp" | "email" | "sms"
    opted_out:            bool
    # Messages sent across the last 30 days, across all linked patients.
    # Helps the customer answer "should I turn this off?" with data
    # rather than guessing.
    sends_last_30_days:   int = 0
    last_message_at:      Optional[datetime] = None


class MarketingPreferencesResponse(BaseModel):
    """Returned by GET /customer/profile/marketing-preferences."""
    customer_id:          str
    # How many patient records the customer is linked to. A typical
    # customer has 1 (their own clinic chart); chain-clinic patients
    # may have multiple. The UI displays "Updates will apply to N
    # records across your linked clinics" when count > 1.
    linked_patient_count: int
    channels:             list[MarketingChannelSummary]
    # Last time ANY preference was changed across ALL linked patients.
    # NULL if no changes have ever been recorded (newly-linked customer).
    last_changed_at:      Optional[datetime] = None


class MarketingPreferencesUpdate(BaseModel):
    """PATCH body. Each field is independently optional — omit a field
    to leave that channel unchanged.

    Important: ``True`` means "opt me OUT". Mirroring the patients
    column (``marketing_*_opted_out``) keeps the wire format consistent
    with the DB. The frontend toggle UI flips the semantics ("Receive
    promotional emails" ON → send `email_opted_out: false`).
    """
    whatsapp_opted_out: Optional[bool] = Field(None,
        description="True = opt out of marketing WhatsApp messages")
    email_opted_out:    Optional[bool] = Field(None,
        description="True = opt out of marketing emails")
    sms_opted_out:      Optional[bool] = Field(None,
        description="True = opt out of marketing SMS (also gates WABA→SMS fallback)")


class MarketingPreferenceAuditEntry(BaseModel):
    """Single row of the audit log — exposed only to staff, not to the
    customer themselves. Defined here because the staff-side admin UI
    (S16.5 frontend) will read this list, and the model lives in the
    marketing schemas group."""
    model_config = {"from_attributes": True}

    id:               str
    patient_id:       str
    channel:          str
    was_opted_out:    bool
    became_opted_out: bool
    source:           str
    actor_user_id:    Optional[str] = None
    ip:               Optional[str] = None
    user_agent:       Optional[str] = None
    note:             Optional[str] = None
    changed_at:       datetime
