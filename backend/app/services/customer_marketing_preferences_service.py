"""
S16.5-lite — Customer marketing preferences service.

Reads + writes the three per-channel opt-out flags on every patient
record linked to the calling customer, and writes one audit row per
channel that actually changed.

Cross-branch semantics
----------------------
A customer can be linked to N patients via CustomerPatient. When the
customer toggles "opt me out of marketing email", the change is
applied across ALL linked patients — that's the correct UX (one
account, one consent, regardless of which branch holds the chart).
We do NOT expose per-branch toggles in the customer app; staff can
still set them individually via the admin path.

Read view
---------
The summary returned to the GET endpoint shows:
  * opted_out: True if ANY linked patient is opted out (the union view —
    conservative, matches what the dispatcher actually does, since a
    send to one patient using a channel they've opted out of would be
    skipped)
  * sends_last_30_days: total SENT campaign_sends across all linked
    patients for that channel in the trailing 30 days
  * last_message_at: most recent SENT timestamp

Idempotency
-----------
A PATCH that doesn't actually change a value (e.g. "set email_opted_out
to False when it's already False everywhere") writes no audit rows and
returns a 200 with the unchanged state. This keeps client-side retries
safe and prevents accidentally inflating the audit log.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.customer import Customer
from app.db.models.customer_patient import CustomerPatient
from app.db.models.marketing import (
    CampaignSend, MarketingPreferenceAudit, PreferenceChangeSource,
)
from app.db.models.patient import Patient

logger = logging.getLogger(__name__)


CHANNELS = ("whatsapp", "email", "sms")


# Column name on Patient for each channel.
_PATIENT_COLUMN = {
    "whatsapp": "marketing_whatsapp_opted_out",
    "email":    "marketing_email_opted_out",
    "sms":      "marketing_sms_opted_out",
}


# ── Helpers ───────────────────────────────────────────────────────────────


async def _linked_patient_ids(
    session: AsyncSession, customer_id: UUID,
) -> list[UUID]:
    """All patient IDs linked to this customer. Empty list if none —
    legitimate state for a newly-registered customer who hasn't booked
    yet, in which case the prefs screen shows toggles defaulting to
    "opted in"."""
    q = (
        select(CustomerPatient.patient_id)
        .where(CustomerPatient.customer_id == customer_id)
    )
    rows = (await session.execute(q)).all()
    return [r[0] for r in rows]


def _column_to_field_name(channel: str) -> str:
    """Map channel → PATCH-body field. E.g. 'whatsapp' → 'whatsapp_opted_out'."""
    return f"{channel}_opted_out"


# ── Read ──────────────────────────────────────────────────────────────────


async def get_marketing_preferences(
    session:  AsyncSession,
    customer: Customer,
) -> dict:
    """Return the GET response payload (matches MarketingPreferencesResponse).

    All three flags are returned even if the customer has zero linked
    patients — in that case all flags default to False (opted in)
    because the dispatcher would respect the per-patient flag at send
    time, and a customer with no patients won't get any messages anyway.
    """
    patient_ids = await _linked_patient_ids(session, customer.id)
    channels:   list[dict] = []

    if not patient_ids:
        # No linked patients — return all-defaults
        for ch in CHANNELS:
            channels.append({
                "channel":            ch,
                "opted_out":          False,
                "sends_last_30_days": 0,
                "last_message_at":    None,
            })
        return {
            "customer_id":          str(customer.id),
            "linked_patient_count": 0,
            "channels":             channels,
            "last_changed_at":      None,
        }

    # ── Per-channel opt-out state ──
    # Conservative union: if ANY linked patient is opted out, report opted out.
    # This matches the dispatcher's behaviour — it would skip a send to that
    # patient even if other linked patients are opted in.
    opt_state: dict[str, bool] = {}
    rows = (await session.execute(
        select(
            Patient.marketing_whatsapp_opted_out,
            Patient.marketing_email_opted_out,
            Patient.marketing_sms_opted_out,
        )
        .where(Patient.id.in_(patient_ids))
    )).all()
    opt_state["whatsapp"] = any(r[0] for r in rows)
    opt_state["email"]    = any(r[1] for r in rows)
    opt_state["sms"]      = any(r[2] for r in rows)

    # ── 30-day send counts per channel ──
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    send_counts = {ch: 0 for ch in CHANNELS}
    last_at:     dict[str, Optional[datetime]] = {ch: None for ch in CHANNELS}

    send_rows = (await session.execute(
        select(
            CampaignSend.channel,
            func.count(CampaignSend.id),
            func.max(CampaignSend.sent_at),
        )
        .where(
            CampaignSend.patient_id.in_(patient_ids),
            CampaignSend.status == "SENT",
            CampaignSend.sent_at >= cutoff,
        )
        .group_by(CampaignSend.channel)
    )).all()
    for ch, n, mx in send_rows:
        if ch in send_counts:
            send_counts[ch] = int(n)
            last_at[ch] = mx

    # ── Last audit timestamp across all linked patients ──
    last_changed = (await session.execute(
        select(func.max(MarketingPreferenceAudit.changed_at))
        .where(MarketingPreferenceAudit.patient_id.in_(patient_ids))
    )).scalar_one_or_none()

    for ch in CHANNELS:
        channels.append({
            "channel":            ch,
            "opted_out":          opt_state[ch],
            "sends_last_30_days": send_counts[ch],
            "last_message_at":    last_at[ch],
        })

    return {
        "customer_id":          str(customer.id),
        "linked_patient_count": len(patient_ids),
        "channels":             channels,
        "last_changed_at":      last_changed,
    }


# ── Write ─────────────────────────────────────────────────────────────────


async def update_marketing_preferences(
    session:    AsyncSession,
    customer:   Customer,
    updates:    dict,
    *,
    ip:         Optional[str] = None,
    user_agent: Optional[str] = None,
) -> dict:
    """Apply per-channel updates across all linked patients.

    ``updates`` is the PATCH body: ``{whatsapp_opted_out, email_opted_out,
    sms_opted_out}`` — any subset, ``None`` skips that channel.

    For each channel that's actually changing on at least one patient,
    we update the patient column AND insert one audit row per
    (patient, channel) where the value flipped. A no-op update (same
    value already set) writes no audit rows.
    """
    patient_ids = await _linked_patient_ids(session, customer.id)
    if not patient_ids:
        # Edge: customer has no clinic record yet. Surface a 422 to the
        # API layer rather than silently dropping the update.
        raise ValueError("no_linked_patient")

    # Fetch current values for all linked patients in one query.
    rows = (await session.execute(
        select(
            Patient.id,
            Patient.marketing_whatsapp_opted_out,
            Patient.marketing_email_opted_out,
            Patient.marketing_sms_opted_out,
        )
        .where(Patient.id.in_(patient_ids))
    )).all()
    current: dict[UUID, dict[str, bool]] = {
        r[0]: {"whatsapp": r[1], "email": r[2], "sms": r[3]}
        for r in rows
    }

    # Walk channels; for each that's in the update payload and differs
    # from the current state on a given patient, write the update + audit.
    audit_rows = 0
    for ch in CHANNELS:
        field = _column_to_field_name(ch)
        target = updates.get(field)
        if target is None:
            continue

        for pid in patient_ids:
            was = current[pid][ch]
            if was == target:
                continue
            # Apply DB update via direct attribute set on a fetched row
            patient = await session.get(Patient, pid)
            if patient is None:
                continue
            setattr(patient, _PATIENT_COLUMN[ch], target)

            audit = MarketingPreferenceAudit(
                patient_id       = pid,
                customer_id      = customer.id,
                channel          = ch,
                was_opted_out    = was,
                became_opted_out = target,
                source           = PreferenceChangeSource.CUSTOMER_APP.value,
                ip               = ip,
                user_agent       = (user_agent or "")[:255] or None,
            )
            session.add(audit)
            audit_rows += 1

    await session.flush()
    logger.info(
        "marketing prefs updated: customer=%s patients=%s audit_rows=%s",
        customer.id, len(patient_ids), audit_rows,
    )

    # Return the new state (re-uses the GET assembly so the wire format
    # is identical — the client can replace its cached value).
    return await get_marketing_preferences(session, customer)
