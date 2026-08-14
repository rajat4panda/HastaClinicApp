"""
Unit tests — Lead attribution capture (S6.4).

Proves the attribution-capture branch of LeadService.create_lead:

  - Lead created with any utm_* or click ID flips attribution_captured_at
  - Lead created with no attribution leaves attribution_captured_at NULL
  - Duplicate-detection on phone returns the EXISTING lead WITHOUT
    overwriting its attribution (first-touch policy)
  - All new fields (utm_term, utm_content, gclid, fbclid, fbp, fbc,
    referrer, landing_url) are persisted onto the lead
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.db.models.lead import LeadStage
from app.services.lead_service import LeadService


# ─── Fixtures (mirror test_lead_service.py) ─────────────────────────────────


@pytest.fixture
def db_stub():
    db = MagicMock()
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    db.execute = AsyncMock()
    db.get = AsyncMock()
    return db


@pytest.fixture
def svc(db_stub):
    svc = LeadService(db_stub)
    # Stub the duplicate-detection helper so the path is deterministic.
    svc._find_by_phone = AsyncMock(return_value=None)
    return svc


# ─── Tests ──────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_attribution_marker_set_when_utm_present(svc, db_stub):
    """One utm field is enough to flip the marker."""
    lead, created = await svc.create_lead(
        full_name="Alpha",
        phone="+919999000001",
        utm_campaign="laser_promo_summer_2025",
    )
    assert created is True
    assert lead.attribution_captured_at is not None
    assert isinstance(lead.attribution_captured_at, datetime)


@pytest.mark.asyncio
async def test_attribution_marker_set_when_gclid_only(svc):
    """Click ID alone (no UTMs) still flips the marker."""
    lead, _ = await svc.create_lead(
        full_name="Beta",
        phone="+919999000002",
        gclid="Cj0KCQiAxxxxxx",
    )
    assert lead.attribution_captured_at is not None


@pytest.mark.asyncio
async def test_attribution_marker_set_when_fbp_cookie_only(svc):
    """Pixel cookie alone is enough."""
    lead, _ = await svc.create_lead(
        full_name="Gamma",
        phone="+919999000003",
        fbp="fb.1.1700000000.123456789",
    )
    assert lead.attribution_captured_at is not None


@pytest.mark.asyncio
async def test_no_attribution_no_marker(svc):
    """Walk-in lead with zero attribution fields leaves marker NULL."""
    lead, _ = await svc.create_lead(
        full_name="Delta",
        phone="+919999000004",
        source="walk_in",
    )
    assert lead.attribution_captured_at is None


@pytest.mark.asyncio
async def test_all_attribution_fields_persisted(svc):
    """Every new field threads through to the Lead row."""
    lead, _ = await svc.create_lead(
        full_name="Epsilon",
        phone="+919999000005",
        utm_source="meta",
        utm_medium="paid_social",
        utm_campaign="laser_promo_summer_2025",
        utm_term="laser kerala",
        utm_content="ad_variant_A",
        gclid="GCL123",
        fbclid="FB456",
        fbp="fb.1.123.456",
        fbc="fb.1.789.FB456",
        referrer="https://google.com/search?q=clinic",
        landing_url="https://clinic.hasta.in/lp/laser",
    )
    assert lead.utm_source   == "meta"
    assert lead.utm_medium   == "paid_social"
    assert lead.utm_campaign == "laser_promo_summer_2025"
    assert lead.utm_term     == "laser kerala"
    assert lead.utm_content  == "ad_variant_A"
    assert lead.gclid        == "GCL123"
    assert lead.fbclid       == "FB456"
    assert lead.fbp          == "fb.1.123.456"
    assert lead.fbc          == "fb.1.789.FB456"
    assert lead.referrer.startswith("https://google.com")
    assert lead.landing_url.startswith("https://clinic.hasta.in")


@pytest.mark.asyncio
async def test_first_touch_attribution_on_duplicate(svc):
    """
    When a duplicate is detected on phone, the existing lead is returned
    UNCHANGED. The new attribution must NOT overwrite the first-touch
    attribution. This is the policy choice baked into create_lead's
    docstring.
    """
    existing_id = uuid4()
    # Build a fake existing lead with first-touch attribution.
    existing = MagicMock(
        id=existing_id,
        utm_campaign="first_touch_campaign",
        gclid="ORIGINAL_GCL",
        attribution_captured_at=datetime.now(timezone.utc),
    )
    # Stub _find_by_phone to return the existing lead.
    svc._find_by_phone = AsyncMock(return_value=existing)

    returned, created = await svc.create_lead(
        full_name="Zeta",
        phone="+919999000099",
        utm_campaign="LATER_touch_campaign",   # would clobber if implemented wrong
        gclid="LATER_GCL",
    )

    assert created is False                  # duplicate detected
    assert returned is existing              # SAME object
    assert returned.utm_campaign == "first_touch_campaign"   # preserved
    assert returned.gclid == "ORIGINAL_GCL"                  # preserved
