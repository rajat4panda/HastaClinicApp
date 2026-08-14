"""
Unit tests for QuoteService convert_to_invoice_payload (S7).

These tests verify that an ACCEPTED quote produces a correctly-shaped
invoice payload, and that wrong-state quotes (DRAFT, SENT, already
converted) raise the right errors.

Approach: stub-Session pattern, same as test_lead_service.py.
"""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.db.models.quote import QuoteStatus
from app.services.quote_service import QuoteError, QuoteService


# ─── Fixtures ──────────────────────────────────────────────────────────────


def _line(description="Service A", qty="1", price="1000",
          disc="0", tax="18", hsn=None):
    return SimpleNamespace(
        description  = description,
        quantity     = Decimal(qty),
        unit_price   = Decimal(price),
        discount_pct = Decimal(disc),
        tax_pct      = Decimal(tax),
        hsn_sac_code = hsn,
        line_total   = Decimal("1180.00"),
    )


def _quote(status=QuoteStatus.ACCEPTED, *, patient_id=None, lead_id=None,
           converted_invoice_id=None, items=None, doctor_id=None,
           treatment_plan_id=None, terms=None):
    return SimpleNamespace(
        id                   = uuid4(),
        branch_id            = uuid4(),
        patient_id           = patient_id,
        lead_id              = lead_id,
        doctor_id            = doctor_id,
        treatment_plan_id    = treatment_plan_id,
        status               = status,
        terms                = terms,
        quote_number         = "QT-TEST-202605-00001",
        converted_invoice_id = converted_invoice_id,
        items                = items or [_line()],
        # S8 — defaults so attribute access doesn't fail. Override per-test.
        total                = Decimal("1180.00"),
        deposit_pct          = None,
        deposit_amount       = None,
        deposit_collected_at = None,
        paid_at              = None,
        allow_emi            = False,
    )


def _svc_with_quote(quote):
    """Build a QuoteService with a stub DB whose _get_with_items always
    returns the given quote."""
    svc = QuoteService(MagicMock())
    async def _get(qid):
        return quote
    svc._get_with_items = _get  # type: ignore[assignment]
    return svc


# ─── Happy path ────────────────────────────────────────────────────────────


class TestPayloadShape:
    @pytest.mark.asyncio
    async def test_accepted_quote_with_patient_produces_payload(self):
        patient_id = uuid4()
        q = _quote(patient_id=patient_id)
        svc = _svc_with_quote(q)

        payload = await svc.convert_to_invoice_payload(q.id)

        assert payload["branch_id"]  == str(q.branch_id)
        assert payload["patient_id"] == str(patient_id)
        assert payload["doctor_id"]  is None
        assert payload["treatment_plan_id"] is None
        assert payload["notes"]      == f"Auto-created from quote {q.quote_number}"
        assert payload["terms_conditions"] == "Payment due on receipt"  # default
        assert len(payload["items"]) == 1

    @pytest.mark.asyncio
    async def test_payload_preserves_doctor_and_plan(self):
        doctor_id = uuid4()
        plan_id   = uuid4()
        q = _quote(patient_id=uuid4(), doctor_id=doctor_id,
                   treatment_plan_id=plan_id)
        svc = _svc_with_quote(q)

        payload = await svc.convert_to_invoice_payload(q.id)

        assert payload["doctor_id"]         == str(doctor_id)
        assert payload["treatment_plan_id"] == str(plan_id)

    @pytest.mark.asyncio
    async def test_payload_uses_custom_terms_when_set(self):
        q = _quote(patient_id=uuid4(), terms="50% on signing, 50% on first session")
        svc = _svc_with_quote(q)

        payload = await svc.convert_to_invoice_payload(q.id)

        assert payload["terms_conditions"] == "50% on signing, 50% on first session"

    @pytest.mark.asyncio
    async def test_payload_items_shape_matches_billing_schema(self):
        """The InvoiceService expects camelCase keys: unitPrice, discountPct,
        gstPct, hsnSac. We need to produce exactly those."""
        q = _quote(patient_id=uuid4(),
                   items=[_line(description="Laser session", qty="2",
                                price="2500", disc="10", tax="18",
                                hsn="9993")])
        svc = _svc_with_quote(q)

        payload = await svc.convert_to_invoice_payload(q.id)

        item = payload["items"][0]
        assert item["description"]  == "Laser session"
        assert item["quantity"]     == 2.0
        assert item["unitPrice"]    == 2500.0
        assert item["discountPct"]  == 10.0
        assert item["gstPct"]       == 18.0
        assert item["hsnSac"]       == "9993"


# ─── Refusal paths ─────────────────────────────────────────────────────────


class TestRefusal:
    @pytest.mark.asyncio
    async def test_draft_quote_refused(self):
        q = _quote(status=QuoteStatus.DRAFT, patient_id=uuid4())
        svc = _svc_with_quote(q)
        with pytest.raises(QuoteError) as exc_info:
            await svc.convert_to_invoice_payload(q.id)
        assert exc_info.value.code == "not_accepted"

    @pytest.mark.asyncio
    async def test_sent_quote_refused(self):
        q = _quote(status=QuoteStatus.SENT, patient_id=uuid4())
        svc = _svc_with_quote(q)
        with pytest.raises(QuoteError) as exc_info:
            await svc.convert_to_invoice_payload(q.id)
        assert exc_info.value.code == "not_accepted"

    @pytest.mark.asyncio
    async def test_already_converted_refused(self):
        """Idempotency — can't double-convert a quote."""
        existing_invoice = uuid4()
        q = _quote(patient_id=uuid4(), converted_invoice_id=existing_invoice)
        svc = _svc_with_quote(q)
        with pytest.raises(QuoteError) as exc_info:
            await svc.convert_to_invoice_payload(q.id)
        assert exc_info.value.code == "already_converted"

    @pytest.mark.asyncio
    async def test_lead_only_quote_refused(self):
        """A quote with only a lead_id needs the lead converted first.
        We refuse rather than silently inventing a Patient."""
        q = _quote(patient_id=None, lead_id=uuid4())
        svc = _svc_with_quote(q)
        with pytest.raises(QuoteError) as exc_info:
            await svc.convert_to_invoice_payload(q.id)
        assert exc_info.value.code == "patient_required"
        # Error message should be actionable.
        assert "convert" in exc_info.value.message.lower()


# ─── S8: Payment policy ────────────────────────────────────────────────────


class TestSetPaymentPolicy:
    """Tests for QuoteService.set_payment_policy."""

    @pytest.mark.asyncio
    async def test_set_policy_on_draft_succeeds(self):
        q = _quote(status=QuoteStatus.DRAFT, patient_id=uuid4())
        # Make Quote.total a real Decimal so derivation works.
        q.total = Decimal("10000.00")
        q.deposit_pct = None
        q.deposit_amount = None
        q.allow_emi = False
        svc = _svc_with_quote(q)
        # Stub the commit / refresh + event recording — we only care
        # about the field mutations here.
        svc.db.commit  = AsyncMock()
        svc.db.refresh = AsyncMock()
        svc.db.add     = MagicMock()

        await svc.set_payment_policy(
            q.id, deposit_pct=Decimal("25"), allow_emi=True,
        )

        assert q.deposit_pct == Decimal("25")
        assert q.deposit_amount == Decimal("2500.00")    # 10000 × 0.25
        assert q.allow_emi is True

    @pytest.mark.asyncio
    async def test_set_policy_on_sent_succeeds(self):
        q = _quote(status=QuoteStatus.SENT, patient_id=uuid4())
        q.total = Decimal("20000.00")
        q.deposit_pct = None
        q.deposit_amount = None
        q.allow_emi = False
        svc = _svc_with_quote(q)
        svc.db.commit  = AsyncMock()
        svc.db.refresh = AsyncMock()
        svc.db.add     = MagicMock()

        await svc.set_payment_policy(
            q.id, deposit_pct=Decimal("50"), allow_emi=False,
        )
        assert q.deposit_amount == Decimal("10000.00")

    @pytest.mark.asyncio
    async def test_set_policy_on_viewed_refused(self):
        """Policy is locked once the customer has viewed the quote."""
        q = _quote(status=QuoteStatus.VIEWED, patient_id=uuid4())
        svc = _svc_with_quote(q)
        with pytest.raises(QuoteError) as exc_info:
            await svc.set_payment_policy(
                q.id, deposit_pct=Decimal("25"), allow_emi=True,
            )
        assert exc_info.value.code == "policy_locked"

    @pytest.mark.asyncio
    async def test_set_policy_on_accepted_refused(self):
        q = _quote(status=QuoteStatus.ACCEPTED, patient_id=uuid4())
        svc = _svc_with_quote(q)
        with pytest.raises(QuoteError) as exc_info:
            await svc.set_payment_policy(
                q.id, deposit_pct=Decimal("25"), allow_emi=True,
            )
        assert exc_info.value.code == "policy_locked"

    @pytest.mark.asyncio
    async def test_set_policy_with_invalid_pct_refused(self):
        q = _quote(status=QuoteStatus.DRAFT, patient_id=uuid4())
        q.total = Decimal("10000")
        svc = _svc_with_quote(q)
        for bad in (Decimal("-1"), Decimal("101")):
            with pytest.raises(QuoteError) as exc_info:
                await svc.set_payment_policy(
                    q.id, deposit_pct=bad, allow_emi=False,
                )
            assert exc_info.value.code == "invalid_deposit_pct"

    @pytest.mark.asyncio
    async def test_set_policy_clears_deposit_when_pct_none(self):
        q = _quote(status=QuoteStatus.DRAFT, patient_id=uuid4())
        q.total = Decimal("10000")
        q.deposit_pct = Decimal("25")
        q.deposit_amount = Decimal("2500")
        q.allow_emi = True
        svc = _svc_with_quote(q)
        svc.db.commit  = AsyncMock()
        svc.db.refresh = AsyncMock()
        svc.db.add     = MagicMock()

        await svc.set_payment_policy(
            q.id, deposit_pct=None, allow_emi=False,
        )
        assert q.deposit_pct is None
        assert q.deposit_amount is None
        assert q.allow_emi is False


# ─── S8: mark_payment_captured ─────────────────────────────────────────────


class TestMarkPaymentCaptured:
    @pytest.mark.asyncio
    async def test_quote_deposit_sets_deposit_collected_at(self):
        q = _quote(status=QuoteStatus.ACCEPTED, patient_id=uuid4())
        q.deposit_collected_at = None
        q.paid_at = None
        svc = _svc_with_quote(q)
        svc.db.commit  = AsyncMock()
        svc.db.refresh = AsyncMock()
        svc.db.add     = MagicMock()

        await svc.mark_payment_captured(
            q.id, purpose_value="QUOTE_DEPOSIT",
        )
        assert q.deposit_collected_at is not None
        assert q.paid_at is None    # full not yet paid

    @pytest.mark.asyncio
    async def test_quote_deposit_is_idempotent(self):
        """Replaying the same webhook event must not overwrite the
        original captured timestamp."""
        original_ts = "anchor"   # sentinel — anything truthy
        q = _quote(status=QuoteStatus.ACCEPTED, patient_id=uuid4())
        q.deposit_collected_at = original_ts
        q.paid_at = None
        svc = _svc_with_quote(q)
        svc.db.commit  = AsyncMock()
        svc.db.refresh = AsyncMock()
        svc.db.add     = MagicMock()

        await svc.mark_payment_captured(
            q.id, purpose_value="QUOTE_DEPOSIT",
        )
        # Sentinel preserved — second call is a no-op for this field.
        assert q.deposit_collected_at == original_ts

    @pytest.mark.asyncio
    async def test_quote_full_sets_paid_at_and_deposit_if_missing(self):
        """Customer skips deposit, pays full — both timestamps land."""
        q = _quote(status=QuoteStatus.ACCEPTED, patient_id=uuid4())
        q.deposit_collected_at = None
        q.paid_at = None
        svc = _svc_with_quote(q)
        svc.db.commit  = AsyncMock()
        svc.db.refresh = AsyncMock()
        svc.db.add     = MagicMock()

        await svc.mark_payment_captured(
            q.id, purpose_value="QUOTE_FULL",
        )
        assert q.paid_at is not None
        # Full implies deposit collected too.
        assert q.deposit_collected_at is not None

    @pytest.mark.asyncio
    async def test_quote_full_after_deposit_preserves_deposit_ts(self):
        """Customer paid deposit earlier, then balance later — deposit
        timestamp is not overwritten."""
        original_ts = "anchor"
        q = _quote(status=QuoteStatus.ACCEPTED, patient_id=uuid4())
        q.deposit_collected_at = original_ts
        q.paid_at = None
        svc = _svc_with_quote(q)
        svc.db.commit  = AsyncMock()
        svc.db.refresh = AsyncMock()
        svc.db.add     = MagicMock()

        await svc.mark_payment_captured(
            q.id, purpose_value="QUOTE_FULL",
        )
        assert q.paid_at is not None
        assert q.deposit_collected_at == original_ts

    @pytest.mark.asyncio
    async def test_unknown_purpose_is_no_op(self):
        """Webhook may carry unfamiliar purposes (forward-compat). We
        log an event but don't break."""
        q = _quote(status=QuoteStatus.ACCEPTED, patient_id=uuid4())
        q.deposit_collected_at = None
        q.paid_at = None
        svc = _svc_with_quote(q)
        svc.db.commit  = AsyncMock()
        svc.db.refresh = AsyncMock()
        svc.db.add     = MagicMock()

        await svc.mark_payment_captured(
            q.id, purpose_value="SOMETHING_NEW",
        )
        assert q.deposit_collected_at is None
        assert q.paid_at is None
