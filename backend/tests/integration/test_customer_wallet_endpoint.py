"""Integration test: ``GET /api/v1/customer/wallet`` (P5-07).

Scenarios pinned
----------------
1. **No linked patients** — empty wallet response, no 404.
2. **Single-branch customer** — packages/gift_cards from one branch
   surfaced cleanly.
3. **Multi-branch customer** — packages and gift_cards from two
   branches merged; total_gift_balance summed.
4. **Multiple active memberships** — only one returned (the
   latest-ending one).
5. **Sorting** — merged packages ordered by expiry_date asc;
   merged gift_cards by expiry asc with NULLs last.

Why we exercise the *aggregation* logic, not the underlying
WalletService
-------------------------------------------------------------
``WalletService.get_patient_wallet`` is exercised by the existing
staff test suite. P5-07's only new behaviour is the loop-and-merge
across (branch, patient) pairs. The tests below mock the service
and verify the merge is correct — the underlying queries don't need
to be re-tested.

The test uses simple SQLite mirror tables for the data the endpoint
itself reads (CustomerPatient + Patient join), then mocks
WalletService at the service boundary.
"""
from __future__ import annotations

import datetime
import uuid
from contextlib import asynccontextmanager
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import Column, ForeignKey, String
from sqlalchemy.ext.asyncio import (
    AsyncSession, async_sessionmaker, create_async_engine,
)
from sqlalchemy.orm import declarative_base


TestBase = declarative_base()


# ── Mirror tables ──────────────────────────────────────────────────────────

class _Customer(TestBase):
    __tablename__ = "customers"
    id   = Column(String, primary_key=True)
    name = Column(String, default="Test Customer")


class _Patient(TestBase):
    __tablename__ = "patients"
    id        = Column(String, primary_key=True)
    branch_id = Column(String, nullable=False)


class _CustomerPatient(TestBase):
    __tablename__ = "customer_patient"
    id          = Column(String, primary_key=True)
    customer_id = Column(String, ForeignKey("customers.id"), nullable=False)
    patient_id  = Column(String, ForeignKey("patients.id"),  nullable=False)


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
async def session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(TestBase.metadata.create_all)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    @asynccontextmanager
    async def factory():
        async with SessionLocal() as s:
            yield s
    yield factory
    await engine.dispose()


@pytest.fixture
def patched_endpoint(monkeypatch):
    """Swap the endpoint's model imports for the SQLite mirrors."""
    import app.api.v1.customer.wallet as wallet_mod

    monkeypatch.setattr(wallet_mod, "Patient",         _Patient)
    monkeypatch.setattr(wallet_mod, "CustomerPatient", _CustomerPatient)


# ── Helpers ─────────────────────────────────────────────────────────────────

def _wallet_package(name: str, expiry_offset_days: int) -> dict:
    """Stub WalletPackageItem-shaped dict; the service mock returns these."""
    from app.packages.wallet_schemas import WalletPackageItem
    return WalletPackageItem(
        patient_package_id  = uuid.uuid4(),
        package_name        = name,
        category            = "LASER",
        sessions_remaining  = 3,
        sessions_total      = 6,
        expiry_date         = datetime.date.today() + datetime.timedelta(
            days=expiry_offset_days,
        ),
        status              = "ACTIVE",
    )


def _gift_card(code: str, balance: str, expiry_offset_days: int | None) -> dict:
    from app.packages.wallet_schemas import WalletGiftCardItem
    return WalletGiftCardItem(
        gift_card_id = uuid.uuid4(),
        code         = code,
        balance      = Decimal(balance),
        expiry_date  = (
            datetime.date.today() + datetime.timedelta(days=expiry_offset_days)
            if expiry_offset_days is not None else None
        ),
    )


def _membership(end_offset_days: int) -> dict:
    from app.packages.wallet_schemas import WalletMembershipItem
    return WalletMembershipItem(
        patient_membership_id = uuid.uuid4(),
        tier_name             = "Gold",
        billing_cycle         = "monthly",
        discount_pct          = Decimal("10"),
        free_consultations    = 2,
        consultations_used    = 0,
        end_date              = datetime.date.today() + datetime.timedelta(
            days=end_offset_days,
        ),
        status                = "ACTIVE",
    )


def _wallet_response(*, packages=None, gift_cards=None, membership=None, total_gift="0"):
    from app.packages.wallet_schemas import PatientWalletResponse
    return PatientWalletResponse(
        patient_id          = uuid.uuid4(),
        patient_name        = "Test",
        packages            = packages or [],
        active_membership   = membership,
        gift_cards          = gift_cards or [],
        total_gift_balance  = Decimal(total_gift),
    )


async def _seed(factory, *, customer_id: str, patient_branches: list[tuple[str, str]]):
    """Seed Customer + N Patient rows + their CustomerPatient links.

    patient_branches is a list of (patient_id, branch_id) tuples.
    """
    async with factory() as s:
        s.add(_Customer(id=customer_id))
        for pid, bid in patient_branches:
            s.add(_Patient(id=pid, branch_id=bid))
            s.add(_CustomerPatient(
                id          = str(uuid.uuid4()),
                customer_id = customer_id,
                patient_id  = pid,
            ))
        await s.commit()


# ── 1. No linked patients ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_no_linked_patients_returns_empty_wallet(
    session_factory, patched_endpoint,
):
    customer_id = str(uuid.uuid4())
    await _seed(session_factory, customer_id=customer_id, patient_branches=[])

    from app.api.v1.customer.wallet import get_my_wallet
    from types import SimpleNamespace

    customer = SimpleNamespace(id=customer_id)
    async with session_factory() as session:
        result = await get_my_wallet(db=session, customer=customer)

    assert result.customer_id        == customer_id
    assert result.branches_searched  == 0
    assert result.packages           == []
    assert result.active_membership is None
    assert result.gift_cards         == []
    assert result.total_gift_balance == Decimal("0")


# ── 2. Single branch ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_single_branch_customer_passes_through(
    session_factory, patched_endpoint,
):
    customer_id, patient_id, branch_id = (
        str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4()),
    )
    await _seed(
        session_factory, customer_id=customer_id,
        patient_branches=[(patient_id, branch_id)],
    )

    fake_response = _wallet_response(
        packages   = [_wallet_package("Laser 6", 60)],
        gift_cards = [_gift_card("GC-123", "500.00", 90)],
        total_gift = "500.00",
    )

    with patch(
        "app.api.v1.customer.wallet.WalletService"
    ) as MockService:
        instance = MockService.return_value
        instance.get_patient_wallet = AsyncMock(return_value=fake_response)

        from app.api.v1.customer.wallet import get_my_wallet
        from types import SimpleNamespace

        async with session_factory() as session:
            result = await get_my_wallet(
                db=session, customer=SimpleNamespace(id=customer_id),
            )

    assert result.branches_searched == 1
    assert len(result.packages)     == 1
    assert result.packages[0].package_name == "Laser 6"
    assert len(result.gift_cards)   == 1
    assert result.total_gift_balance == Decimal("500.00")


# ── 3. Multi-branch aggregation ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_multi_branch_customer_merges_lists(
    session_factory, patched_endpoint,
):
    """Customer linked to two patients in two branches. Both patients
    have a package and a gift card. Endpoint sums everything and
    sorts by the documented keys."""
    customer_id = str(uuid.uuid4())
    pid_a, bid_a = str(uuid.uuid4()), str(uuid.uuid4())
    pid_b, bid_b = str(uuid.uuid4()), str(uuid.uuid4())

    await _seed(
        session_factory, customer_id=customer_id,
        patient_branches=[(pid_a, bid_a), (pid_b, bid_b)],
    )

    # Branch A wallet
    branch_a_resp = _wallet_response(
        packages   = [_wallet_package("Laser Pkg", 90)],
        gift_cards = [_gift_card("GC-A", "300.00", 120)],
        total_gift = "300.00",
    )
    # Branch B wallet — package expires sooner so it should sort first
    branch_b_resp = _wallet_response(
        packages   = [_wallet_package("Skin Pkg", 30)],
        gift_cards = [_gift_card("GC-B", "200.00", None)],   # no expiry
        total_gift = "200.00",
    )

    # Returns alternate per call
    fake_get = AsyncMock(side_effect=[branch_a_resp, branch_b_resp])

    with patch("app.api.v1.customer.wallet.WalletService") as MockService:
        MockService.return_value.get_patient_wallet = fake_get

        from app.api.v1.customer.wallet import get_my_wallet
        from types import SimpleNamespace

        async with session_factory() as session:
            result = await get_my_wallet(
                db=session, customer=SimpleNamespace(id=customer_id),
            )

    assert result.branches_searched == 2
    assert len(result.packages)     == 2
    # Sorted by expiry_date asc → Skin Pkg (30 days) before Laser Pkg (90 days).
    assert result.packages[0].package_name == "Skin Pkg"
    assert result.packages[1].package_name == "Laser Pkg"

    assert len(result.gift_cards) == 2
    # Gift cards sorted by expiry asc, NULLs last → GC-A before GC-B.
    assert result.gift_cards[0].code == "GC-A"
    assert result.gift_cards[1].code == "GC-B"

    # Total gift balance summed.
    assert result.total_gift_balance == Decimal("500.00")


# ── 4. Multiple memberships → latest-ending wins ───────────────────────────

@pytest.mark.asyncio
async def test_multiple_memberships_returns_latest_ending(
    session_factory, patched_endpoint,
):
    customer_id = str(uuid.uuid4())
    pid_a, bid_a = str(uuid.uuid4()), str(uuid.uuid4())
    pid_b, bid_b = str(uuid.uuid4()), str(uuid.uuid4())

    await _seed(
        session_factory, customer_id=customer_id,
        patient_branches=[(pid_a, bid_a), (pid_b, bid_b)],
    )

    # Branch A: membership ends in 30 days.
    # Branch B: membership ends in 90 days. Should win.
    fake_get = AsyncMock(side_effect=[
        _wallet_response(membership=_membership(30)),
        _wallet_response(membership=_membership(90)),
    ])

    with patch("app.api.v1.customer.wallet.WalletService") as MockService:
        MockService.return_value.get_patient_wallet = fake_get

        from app.api.v1.customer.wallet import get_my_wallet
        from types import SimpleNamespace

        async with session_factory() as session:
            result = await get_my_wallet(
                db=session, customer=SimpleNamespace(id=customer_id),
            )

    assert result.active_membership is not None
    expected_end = datetime.date.today() + datetime.timedelta(days=90)
    assert result.active_membership.end_date == expected_end


@pytest.mark.asyncio
async def test_one_branch_with_membership_one_without(
    session_factory, patched_endpoint,
):
    """Only one branch has an active membership; that one is returned."""
    customer_id = str(uuid.uuid4())
    pid_a, bid_a = str(uuid.uuid4()), str(uuid.uuid4())
    pid_b, bid_b = str(uuid.uuid4()), str(uuid.uuid4())

    await _seed(
        session_factory, customer_id=customer_id,
        patient_branches=[(pid_a, bid_a), (pid_b, bid_b)],
    )

    fake_get = AsyncMock(side_effect=[
        _wallet_response(membership=_membership(60)),
        _wallet_response(membership=None),
    ])

    with patch("app.api.v1.customer.wallet.WalletService") as MockService:
        MockService.return_value.get_patient_wallet = fake_get

        from app.api.v1.customer.wallet import get_my_wallet
        from types import SimpleNamespace

        async with session_factory() as session:
            result = await get_my_wallet(
                db=session, customer=SimpleNamespace(id=customer_id),
            )

    assert result.active_membership is not None
    assert result.active_membership.tier_name == "Gold"
