"""
Tests for ReferralService (S9-11).

Covers:
  - ensure_code()                   mints unique code, idempotent
  - apply_referrer_code()           validates code, blocks self-referral
                                    creates PENDING event
  - credit_on_appointment_completed flips PENDING → CREDITED, mints
                                    ledger credit, no-op on replay
  - redeem_at_pos()                 decrements wallet, blocks insufficient
  - ensure_wallet()                 creates wallet idempotently
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.db.models.referral import (
    PatientWallet,
    ReferralEvent,
    ReferralStatus,
    WalletLedger,
    WalletLedgerKind,
)
from app.services.referral_service import (
    InsufficientWalletBalance,
    InvalidReferral,
    ReferralNotFound,
    ReferralService,
    _generate_code,
)


# ── Helpers ─────────────────────────────────────────────────────────────────


def _mock_session():
    s = MagicMock()
    s.added = []

    def _add(obj):
        s.added.append(obj)
        if getattr(obj, "id", None) is None:
            try:
                obj.id = uuid4()
            except (AttributeError, TypeError):
                pass

    s.add = MagicMock(side_effect=_add)
    s.flush = AsyncMock(return_value=None)
    s.commit = AsyncMock(return_value=None)
    s.rollback = AsyncMock(return_value=None)
    return s


def _patient(referral_code=None, referred_by_code=None):
    return SimpleNamespace(
        id=uuid4(),
        referral_code=referral_code,
        referred_by_code=referred_by_code,
        first_name="Test",
        last_name="Patient",
    )


# ── Code generation ─────────────────────────────────────────────────────────


class TestCodeGeneration:
    def test_code_is_six_chars(self):
        for _ in range(20):
            code = _generate_code()
            assert len(code) == 6

    def test_code_uses_safe_alphabet(self):
        """No ambiguous letters: 0, O, 1, I, L."""
        for _ in range(100):
            code = _generate_code()
            for forbidden in "01OIL":
                assert forbidden not in code, f"Got code {code!r} containing {forbidden}"


# ── ensure_code() ───────────────────────────────────────────────────────────


class TestEnsureCode:

    @pytest.mark.asyncio
    async def test_returns_existing_code_unchanged(self):
        svc = MembershipFreeRefSvc()
        patient = _patient(referral_code="ABCD23")
        session = _mock_session()
        session.get = AsyncMock(return_value=patient)

        code = await svc.ensure_code(session, patient.id)
        assert code == "ABCD23"
        # Flush not called because nothing changed
        session.flush.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_mints_new_code_when_missing(self):
        svc = MembershipFreeRefSvc()
        patient = _patient(referral_code=None)
        session = _mock_session()
        session.get = AsyncMock(return_value=patient)

        code = await svc.ensure_code(session, patient.id)
        assert len(code) == 6
        assert patient.referral_code == code
        session.flush.assert_awaited()

    @pytest.mark.asyncio
    async def test_raises_when_patient_missing(self):
        svc = MembershipFreeRefSvc()
        session = _mock_session()
        session.get = AsyncMock(return_value=None)

        with pytest.raises(ReferralNotFound):
            await svc.ensure_code(session, uuid4())


# ── apply_referrer_code() ───────────────────────────────────────────────────


class TestApplyReferrerCode:

    @pytest.mark.asyncio
    async def test_creates_pending_event_for_valid_code(self):
        svc = MembershipFreeRefSvc()
        referrer = _patient(referral_code="WXYZ34")
        referee_id = uuid4()
        session = _mock_session()
        # Lookup returns referrer for the code
        exec_result = MagicMock()
        exec_result.scalar_one_or_none.return_value = referrer
        session.execute = AsyncMock(return_value=exec_result)
        # session.get for the referee
        referee = _patient()
        referee.id = referee_id
        session.get = AsyncMock(return_value=referee)

        event = await svc.apply_referrer_code(
            session, referee_id=referee_id, code="WXYZ34",
        )
        assert event.referrer_id == referrer.id
        assert event.referee_id  == referee_id
        assert event.status      == ReferralStatus.PENDING
        assert event.credit_amount > 0
        assert referee.referred_by_code == "WXYZ34"

    @pytest.mark.asyncio
    async def test_unknown_code_raises(self):
        svc = MembershipFreeRefSvc()
        session = _mock_session()
        exec_result = MagicMock()
        exec_result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=exec_result)

        with pytest.raises(InvalidReferral, match="Unknown"):
            await svc.apply_referrer_code(
                session, referee_id=uuid4(), code="FAKE99",
            )

    @pytest.mark.asyncio
    async def test_self_referral_blocked(self):
        svc = MembershipFreeRefSvc()
        patient = _patient(referral_code="SELF99")
        session = _mock_session()
        exec_result = MagicMock()
        exec_result.scalar_one_or_none.return_value = patient
        session.execute = AsyncMock(return_value=exec_result)

        with pytest.raises(InvalidReferral, match="Self-referral"):
            await svc.apply_referrer_code(
                session, referee_id=patient.id, code="SELF99",
            )

    @pytest.mark.asyncio
    async def test_short_code_rejected(self):
        svc = MembershipFreeRefSvc()
        session = _mock_session()
        with pytest.raises(InvalidReferral, match="exactly 6"):
            await svc.apply_referrer_code(
                session, referee_id=uuid4(), code="ABC",
            )


# ── credit_on_appointment_completed() ───────────────────────────────────────


class TestCreditOnCompletion:

    def _session_returning_event(self, event, wallet=None):
        session = _mock_session()
        # First select() returns the ReferralEvent
        event_result = MagicMock()
        event_result.scalar_one_or_none.return_value = event
        # Second select() returns the wallet (or None)
        wallet_result = MagicMock()
        wallet_result.scalar_one_or_none.return_value = wallet

        # execute() called twice; return event then wallet
        call_counter = {"n": 0}
        async def _exec(*args, **kwargs):
            call_counter["n"] += 1
            return event_result if call_counter["n"] == 1 else wallet_result
        session.execute = AsyncMock(side_effect=_exec)
        return session

    @pytest.mark.asyncio
    async def test_no_referral_event_for_patient_returns_none(self):
        svc = MembershipFreeRefSvc()
        session = self._session_returning_event(None)
        result = await svc.credit_on_appointment_completed(
            session, appointment_id=uuid4(), patient_id=uuid4(),
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_pending_event_gets_credited(self):
        svc = MembershipFreeRefSvc()
        event = SimpleNamespace(
            id            = uuid4(),
            referrer_id   = uuid4(),
            referee_id    = uuid4(),
            status        = ReferralStatus.PENDING,
            credit_amount = Decimal("500"),
            credited_at   = None,
            wallet_ledger_id      = None,
            trigger_appointment_id = None,
        )
        wallet = SimpleNamespace(
            id              = uuid4(),
            balance         = Decimal("0"),
            lifetime_credit = Decimal("0"),
        )
        session = self._session_returning_event(event, wallet=wallet)

        result = await svc.credit_on_appointment_completed(
            session,
            appointment_id = uuid4(),
            patient_id     = event.referee_id,
        )

        assert result.status == ReferralStatus.CREDITED
        assert result.credited_at is not None
        assert wallet.balance == Decimal("500.00")
        assert wallet.lifetime_credit == Decimal("500.00")
        # Ledger row added to session
        ledger_rows = [
            o for o in session.added if isinstance(o, WalletLedger)
        ]
        assert len(ledger_rows) == 1
        assert ledger_rows[0].amount == Decimal("500")
        assert ledger_rows[0].balance_after == Decimal("500.00")
        assert ledger_rows[0].kind == WalletLedgerKind.CREDIT_REFERRAL

    @pytest.mark.asyncio
    async def test_already_credited_event_is_noop(self):
        """Re-delivery of completion event for an already-credited
        referral must not double-credit."""
        svc = MembershipFreeRefSvc()
        event = SimpleNamespace(
            id            = uuid4(),
            referrer_id   = uuid4(),
            referee_id    = uuid4(),
            status        = ReferralStatus.CREDITED,
            credit_amount = Decimal("500"),
        )
        session = self._session_returning_event(event)

        result = await svc.credit_on_appointment_completed(
            session,
            appointment_id = uuid4(),
            patient_id     = event.referee_id,
        )

        assert result.status == ReferralStatus.CREDITED
        # No new ledger entries
        ledger_rows = [
            o for o in session.added if isinstance(o, WalletLedger)
        ]
        assert ledger_rows == []

    @pytest.mark.asyncio
    async def test_voided_event_is_noop(self):
        svc = MembershipFreeRefSvc()
        event = SimpleNamespace(
            id            = uuid4(),
            referrer_id   = uuid4(),
            referee_id    = uuid4(),
            status        = ReferralStatus.VOID,
            credit_amount = Decimal("500"),
        )
        session = self._session_returning_event(event)
        result = await svc.credit_on_appointment_completed(
            session,
            appointment_id = uuid4(),
            patient_id     = event.referee_id,
        )
        assert result.status == ReferralStatus.VOID


# ── redeem_at_pos() ────────────────────────────────────────────────────────


class TestRedeemAtPos:

    def _session_with_wallet(self, wallet):
        session = _mock_session()
        exec_result = MagicMock()
        exec_result.scalar_one_or_none.return_value = wallet
        session.execute = AsyncMock(return_value=exec_result)
        return session

    @pytest.mark.asyncio
    async def test_redeem_debits_wallet(self):
        svc = MembershipFreeRefSvc()
        wallet = SimpleNamespace(
            id=uuid4(),
            balance=Decimal("500"),
            lifetime_credit=Decimal("500"),
        )
        session = self._session_with_wallet(wallet)

        ledger = await svc.redeem_at_pos(
            session,
            patient_id=uuid4(),
            amount=Decimal("200"),
        )
        assert wallet.balance == Decimal("300.00")
        assert ledger.amount == Decimal("200")
        assert ledger.kind == WalletLedgerKind.DEBIT_REDEEM
        assert ledger.balance_after == Decimal("300.00")

    @pytest.mark.asyncio
    async def test_redeem_zero_amount_raises(self):
        svc = MembershipFreeRefSvc()
        wallet = SimpleNamespace(id=uuid4(), balance=Decimal("500"))
        session = self._session_with_wallet(wallet)
        with pytest.raises(InvalidReferral):
            await svc.redeem_at_pos(
                session, patient_id=uuid4(), amount=Decimal("0"),
            )

    @pytest.mark.asyncio
    async def test_redeem_insufficient_balance_raises(self):
        svc = MembershipFreeRefSvc()
        wallet = SimpleNamespace(id=uuid4(), balance=Decimal("100"))
        session = self._session_with_wallet(wallet)
        with pytest.raises(InsufficientWalletBalance):
            await svc.redeem_at_pos(
                session, patient_id=uuid4(), amount=Decimal("200"),
            )
        # Balance untouched
        assert wallet.balance == Decimal("100")

    @pytest.mark.asyncio
    async def test_redeem_missing_wallet_raises(self):
        svc = MembershipFreeRefSvc()
        session = self._session_with_wallet(None)
        with pytest.raises(ReferralNotFound):
            await svc.redeem_at_pos(
                session, patient_id=uuid4(), amount=Decimal("100"),
            )


# ── ensure_wallet() ────────────────────────────────────────────────────────


class TestEnsureWallet:

    @pytest.mark.asyncio
    async def test_returns_existing_wallet(self):
        svc = MembershipFreeRefSvc()
        wallet = SimpleNamespace(
            id=uuid4(), patient_id=uuid4(),
            balance=Decimal("100"), lifetime_credit=Decimal("100"),
        )
        session = _mock_session()
        exec_result = MagicMock()
        exec_result.scalar_one_or_none.return_value = wallet
        session.execute = AsyncMock(return_value=exec_result)

        result = await svc.ensure_wallet(session, wallet.patient_id)
        assert result is wallet
        # No new wallet added
        assert not any(isinstance(o, PatientWallet) for o in session.added)

    @pytest.mark.asyncio
    async def test_creates_wallet_when_absent(self):
        svc = MembershipFreeRefSvc()
        session = _mock_session()
        exec_result = MagicMock()
        exec_result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=exec_result)

        result = await svc.ensure_wallet(session, uuid4())
        assert isinstance(result, PatientWallet)
        assert result.balance == Decimal("0")
        assert result.lifetime_credit == Decimal("0")


# ── ReferralService alias ──────────────────────────────────────────────────


def MembershipFreeRefSvc():
    """Alias kept for clarity — these tests don't touch memberships."""
    return ReferralService()
