"""
Unit tests for MembershipService (S9-07).

What we test:
  - subscribe()                  → PENDING subscription + PaymentIntent minted
  - activate_on_payment_captured → PENDING → ACTIVE + entitlements minted
  - activate is idempotent on replay (ACTIVE → ACTIVE no-op)
  - activate from CANCELLED raises (anomaly path)
  - redeem()                     → entitlement decrements + ledger entry
  - redeem on insufficient units raises
  - redeem on non-ACTIVE sub raises
  - cancel()                     → CANCELLED + cancelled_at set
  - expire_due()                 → only ACTIVE rows past end_date flip to EXPIRED

These are pure unit tests with mocked sessions — they verify the
service's decision logic, not SQL semantics.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.db.models.membership import (
    MembershipEntitlement,
    MembershipPlan,
    MembershipStatus,
    MembershipSubscription,
    PlanEntitlement,
)
from app.services.membership_service import (
    InsufficientEntitlement,
    MembershipNotFound,
    MembershipService,
    MembershipStateError,
    PlanEntitlementInput,
)


# ── Helpers ─────────────────────────────────────────────────────────────────


def _mock_session():
    """
    AsyncSession stub. Each .add() captures objects AND seeds DB defaults
    (id, created_at, updated_at) the way a real flush would — Pydantic
    is strict about UUID fields not being None.

    .flush() / .commit() are no-ops. .execute() / .get() must be
    configured per-test via assignment.
    """
    s = MagicMock()
    s.added = []

    def _add(obj):
        s.added.append(obj)
        # Seed DB-side defaults that flush() would normally provide.
        # SQLAlchemy ORM machinery is bypassed here; the service code
        # references obj.id after flush, so we set it now.
        if getattr(obj, "id", None) is None:
            try:
                obj.id = uuid4()
            except (AttributeError, TypeError):
                pass    # read-only — model uses property; tests should override

    s.add = MagicMock(side_effect=_add)
    s.flush = AsyncMock(return_value=None)
    s.commit = AsyncMock(return_value=None)
    return s


def _plan(price="6000", tenure=12, entitlements=None):
    """
    Build a MembershipPlan-shaped object suitable for the service.
    SimpleNamespace works because the service only touches attributes,
    never SQLAlchemy machinery.
    """
    return SimpleNamespace(
        id            = uuid4(),
        branch_id     = uuid4(),
        name          = "Glow Annual",
        description   = None,
        price         = Decimal(price),
        billing_cycle = "ANNUAL",
        tenure_months = tenure,
        is_active     = True,
        entitlements  = entitlements or [],
    )


def _plan_ent(units=12, unlimited=False):
    return SimpleNamespace(
        id              = uuid4(),
        service_id      = uuid4(),
        units_per_cycle = units,
        unlimited       = unlimited,
    )


# ── subscribe() ─────────────────────────────────────────────────────────────


class TestSubscribe:

    @pytest.mark.asyncio
    async def test_subscribe_mints_pending_sub_and_payment_intent(self):
        svc = MembershipService()
        session = _mock_session()
        plan = _plan(price="6000", tenure=12)
        branch_id  = uuid4()
        patient_id = uuid4()

        # get_plan() — return the prepared plan
        with patch.object(svc, "get_plan", new=AsyncMock(return_value=plan)):
            # Stub the PaymentIntentService so we don't hit the gateway
            fake_intent = SimpleNamespace(
                id=uuid4(),
                gateway_order_id="order_test_123",
                amount=Decimal("6000"),
            )
            mock_pi_service = MagicMock()
            mock_pi_service.create_for_membership = AsyncMock(return_value=fake_intent)
            with patch(
                "app.services.membership_service.PaymentIntentService",
                return_value=mock_pi_service,
            ):
                sub, intent = await svc.subscribe(
                    session,
                    branch_id  = branch_id,
                    patient_id = patient_id,
                    plan_id    = plan.id,
                )

        # PENDING subscription added to session
        assert isinstance(sub, MembershipSubscription)
        assert sub.status == MembershipStatus.PENDING
        assert sub.patient_id == patient_id
        assert sub.plan_id    == plan.id
        assert sub.branch_id  == branch_id
        assert sub.tenure_months == 12
        assert sub.start_date is None
        assert sub.end_date   is None

        # PaymentIntent returned (the link is set after flush)
        assert sub.payment_intent_id == fake_intent.id
        assert intent.gateway_order_id == "order_test_123"

        # PaymentIntentService was called with the right args
        mock_pi_service.create_for_membership.assert_awaited_once()
        call_kwargs = mock_pi_service.create_for_membership.await_args.kwargs
        assert call_kwargs["amount"]     == Decimal("6000")
        assert call_kwargs["patient_id"] == patient_id

    @pytest.mark.asyncio
    async def test_subscribe_to_inactive_plan_raises(self):
        svc = MembershipService()
        session = _mock_session()
        plan = _plan()
        plan.is_active = False

        with patch.object(svc, "get_plan", new=AsyncMock(return_value=plan)):
            with pytest.raises(MembershipStateError, match="inactive"):
                await svc.subscribe(
                    session,
                    branch_id  = uuid4(),
                    patient_id = uuid4(),
                    plan_id    = plan.id,
                )


# ── activate_on_payment_captured() ──────────────────────────────────────────


class TestActivate:

    def _session_returning_sub(self, sub):
        session = _mock_session()
        scalar_result = MagicMock()
        scalar_result.scalar_one_or_none.return_value = sub
        session.execute = AsyncMock(return_value=scalar_result)
        return session

    @pytest.mark.asyncio
    async def test_activates_pending_subscription(self):
        svc = MembershipService()
        plan_ent_facial = _plan_ent(units=12)
        plan_ent_consult = _plan_ent(units=2, unlimited=False)
        plan = _plan(entitlements=[plan_ent_facial, plan_ent_consult])

        sub = SimpleNamespace(
            id            = uuid4(),
            patient_id    = uuid4(),
            plan_id       = plan.id,
            status        = MembershipStatus.PENDING,
            start_date    = None,
            end_date      = None,
            price_paid    = None,
            tenure_months = 12,
            plan          = plan,
        )
        session = self._session_returning_sub(sub)

        result = await svc.activate_on_payment_captured(session, sub.id)

        assert result.status == MembershipStatus.ACTIVE
        assert result.start_date == date.today()
        # 12 months ≈ 360 days from start
        assert result.end_date == date.today() + timedelta(days=12 * 30)
        assert result.price_paid == Decimal("6000")
        # 2 MembershipEntitlement rows added to session
        ent_rows = [
            o for o in session.added
            if isinstance(o, MembershipEntitlement)
        ]
        assert len(ent_rows) == 2
        units_granted = sorted(e.units_granted for e in ent_rows)
        assert units_granted == [2, 12]
        # units_remaining == units_granted at activation
        for e in ent_rows:
            assert e.units_remaining == e.units_granted

    @pytest.mark.asyncio
    async def test_replay_on_already_active_is_noop(self):
        """Webhook may deliver the same event twice — must not double-mint."""
        svc = MembershipService()
        sub = SimpleNamespace(
            id           = uuid4(),
            status       = MembershipStatus.ACTIVE,
            plan         = _plan(),
        )
        session = self._session_returning_sub(sub)

        result = await svc.activate_on_payment_captured(session, sub.id)

        assert result.status == MembershipStatus.ACTIVE
        # Nothing new added
        ent_rows = [
            o for o in session.added
            if isinstance(o, MembershipEntitlement)
        ]
        assert ent_rows == []

    @pytest.mark.asyncio
    async def test_activate_from_cancelled_raises(self):
        """If a CANCELLED sub gets a capture webhook, that's a bug
        upstream — refuse to activate, force human investigation."""
        svc = MembershipService()
        sub = SimpleNamespace(
            id     = uuid4(),
            status = MembershipStatus.CANCELLED,
            plan   = _plan(),
        )
        session = self._session_returning_sub(sub)

        with pytest.raises(MembershipStateError):
            await svc.activate_on_payment_captured(session, sub.id)

    @pytest.mark.asyncio
    async def test_activate_unknown_subscription_raises(self):
        svc = MembershipService()
        session = self._session_returning_sub(None)
        with pytest.raises(MembershipNotFound):
            await svc.activate_on_payment_captured(session, uuid4())


# ── redeem() ────────────────────────────────────────────────────────────────


class TestRedeem:

    def _session_with(self, entitlement, subscription):
        session = _mock_session()
        exec_result = MagicMock()
        exec_result.scalar_one_or_none.return_value = entitlement
        session.execute = AsyncMock(return_value=exec_result)
        session.get = AsyncMock(return_value=subscription)
        return session

    @pytest.mark.asyncio
    async def test_redeem_decrements_and_logs(self):
        svc = MembershipService()
        ent = SimpleNamespace(
            id              = uuid4(),
            units_remaining = 5,
            unlimited       = False,
        )
        sub = SimpleNamespace(
            id     = uuid4(),
            status = MembershipStatus.ACTIVE,
        )
        session = self._session_with(ent, sub)

        red = await svc.redeem(
            session,
            subscription_id = sub.id,
            service_id      = uuid4(),
            units           = 1,
        )

        assert ent.units_remaining == 4
        assert red.units_remaining_after == 4
        assert red.units_redeemed == 1

    @pytest.mark.asyncio
    async def test_unlimited_entitlement_doesnt_decrement(self):
        svc = MembershipService()
        ent = SimpleNamespace(
            id              = uuid4(),
            units_remaining = 1,    # not actually consulted for unlimited
            unlimited       = True,
        )
        sub = SimpleNamespace(id=uuid4(), status=MembershipStatus.ACTIVE)
        session = self._session_with(ent, sub)

        red = await svc.redeem(
            session,
            subscription_id = sub.id,
            service_id      = uuid4(),
        )
        # Counter untouched for unlimited
        assert ent.units_remaining == 1
        assert red.units_remaining_after == 1

    @pytest.mark.asyncio
    async def test_redeem_insufficient_units_raises(self):
        svc = MembershipService()
        ent = SimpleNamespace(
            id              = uuid4(),
            units_remaining = 1,
            unlimited       = False,
        )
        sub = SimpleNamespace(id=uuid4(), status=MembershipStatus.ACTIVE)
        session = self._session_with(ent, sub)

        with pytest.raises(InsufficientEntitlement):
            await svc.redeem(
                session,
                subscription_id = sub.id,
                service_id      = uuid4(),
                units           = 5,
            )
        # Counter NOT touched on failure
        assert ent.units_remaining == 1

    @pytest.mark.asyncio
    async def test_redeem_on_expired_sub_raises(self):
        svc = MembershipService()
        ent = SimpleNamespace(
            id              = uuid4(),
            units_remaining = 10,
            unlimited       = False,
        )
        sub = SimpleNamespace(id=uuid4(), status=MembershipStatus.EXPIRED)
        session = self._session_with(ent, sub)

        with pytest.raises(MembershipStateError):
            await svc.redeem(
                session,
                subscription_id = sub.id,
                service_id      = uuid4(),
            )

    @pytest.mark.asyncio
    async def test_redeem_missing_entitlement_raises(self):
        svc = MembershipService()
        session = self._session_with(entitlement=None, subscription=None)
        with pytest.raises(MembershipNotFound):
            await svc.redeem(
                session,
                subscription_id = uuid4(),
                service_id      = uuid4(),
            )


# ── cancel() ────────────────────────────────────────────────────────────────


class TestCancel:

    @pytest.mark.asyncio
    async def test_cancel_active_subscription(self):
        svc = MembershipService()
        sub = SimpleNamespace(
            id                  = uuid4(),
            status              = MembershipStatus.ACTIVE,
            cancelled_at        = None,
            cancellation_reason = None,
        )
        session = _mock_session()
        session.get = AsyncMock(return_value=sub)

        result = await svc.cancel(
            session, subscription_id=sub.id, reason="changed mind",
        )

        assert result.status == MembershipStatus.CANCELLED
        assert result.cancelled_at is not None
        assert result.cancellation_reason == "changed mind"

    @pytest.mark.asyncio
    async def test_cancel_pending_subscription_allowed(self):
        """A customer who never paid can be cancelled too — useful for
        cleaning up abandoned subscribes."""
        svc = MembershipService()
        sub = SimpleNamespace(
            id     = uuid4(),
            status = MembershipStatus.PENDING,
            cancelled_at = None,
            cancellation_reason = None,
        )
        session = _mock_session()
        session.get = AsyncMock(return_value=sub)

        result = await svc.cancel(session, subscription_id=sub.id)
        assert result.status == MembershipStatus.CANCELLED

    @pytest.mark.asyncio
    async def test_cancel_already_expired_raises(self):
        svc = MembershipService()
        sub = SimpleNamespace(id=uuid4(), status=MembershipStatus.EXPIRED)
        session = _mock_session()
        session.get = AsyncMock(return_value=sub)
        with pytest.raises(MembershipStateError):
            await svc.cancel(session, subscription_id=sub.id)


# ── expire_due() ────────────────────────────────────────────────────────────


class TestExpireDue:

    @pytest.mark.asyncio
    async def test_flips_due_subs_to_expired(self):
        svc = MembershipService()
        # Three active subs, two past end_date, one future
        subs = [
            SimpleNamespace(
                status   = MembershipStatus.ACTIVE,
                end_date = date.today() - timedelta(days=1),
            ),
            SimpleNamespace(
                status   = MembershipStatus.ACTIVE,
                end_date = date.today() - timedelta(days=10),
            ),
        ]
        session = _mock_session()
        scalars = MagicMock()
        scalars.all.return_value = subs
        result = MagicMock()
        result.scalars.return_value = scalars
        session.execute = AsyncMock(return_value=result)

        count = await svc.expire_due(session)
        assert count == 2
        for s in subs:
            assert s.status == MembershipStatus.EXPIRED

    @pytest.mark.asyncio
    async def test_no_due_subs_returns_zero(self):
        svc = MembershipService()
        session = _mock_session()
        scalars = MagicMock()
        scalars.all.return_value = []
        result = MagicMock()
        result.scalars.return_value = scalars
        session.execute = AsyncMock(return_value=result)

        count = await svc.expire_due(session)
        assert count == 0
