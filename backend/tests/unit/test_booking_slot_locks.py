"""Unit tests for booking slot locks — P1-10."""
from __future__ import annotations

import datetime
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from app.appointments.repository import AppointmentRepository


@pytest.fixture
def repo() -> AppointmentRepository:
    return AppointmentRepository(session=AsyncMock(), redis=AsyncMock())


def test_slot_key_shape_with_doctor(repo):
    branch_id = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
    doctor_id = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
    key = repo._slot_key(
        branch_id=branch_id,
        date=datetime.date(2026, 5, 10),
        start_time=datetime.time(14, 30),
        doctor_id=doctor_id,
    )
    assert key == (
        "slot:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa:2026-05-10:"
        "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb:14:30"
    )


def test_slot_key_uses_any_when_no_doctor(repo):
    key = repo._slot_key(
        branch_id=uuid4(),
        date=datetime.date(2026, 5, 10),
        start_time=datetime.time(9, 0),
        doctor_id=None,
    )
    assert ":any:09:00" in key


@pytest.mark.asyncio
async def test_acquire_slot_lock_succeeds_on_empty_slot(repo):
    repo._redis.set.return_value = True
    got = await repo.acquire_slot_lock(
        branch_id=uuid4(),
        date=datetime.date(2026, 5, 10),
        start_time=datetime.time(14, 30),
        appointment_id=uuid4(),
        doctor_id=uuid4(),
    )
    assert got is True
    call = repo._redis.set.await_args
    assert call.kwargs["nx"] is True
    assert call.kwargs["ex"] == AppointmentRepository.SLOT_LOCK_TTL == 90


@pytest.mark.asyncio
async def test_acquire_slot_lock_fails_on_taken_slot(repo):
    repo._redis.set.return_value = None
    got = await repo.acquire_slot_lock(
        branch_id=uuid4(),
        date=datetime.date(2026, 5, 10),
        start_time=datetime.time(14, 30),
        appointment_id=uuid4(),
        doctor_id=uuid4(),
    )
    assert got is False


def test_different_doctors_same_slot_produce_different_keys(repo):
    branch_id = uuid4()
    date = datetime.date(2026, 5, 10)
    time_ = datetime.time(14, 0)
    key_a = repo._slot_key(branch_id, date, time_, doctor_id=uuid4())
    key_b = repo._slot_key(branch_id, date, time_, doctor_id=uuid4())
    assert key_a != key_b


@pytest.mark.asyncio
async def test_release_deletes_matching_key(repo):
    branch_id = uuid4()
    doctor_id = uuid4()
    date = datetime.date(2026, 5, 10)
    time_ = datetime.time(14, 30)

    expected_key = repo._slot_key(branch_id, date, time_, doctor_id)
    await repo.release_slot_lock(branch_id, date, time_, doctor_id)
    repo._redis.delete.assert_awaited_once_with(expected_key)


@pytest.mark.asyncio
async def test_is_slot_locked_reflects_redis_exists(repo):
    repo._redis.exists.return_value = 1
    assert await repo.is_slot_locked(
        uuid4(), datetime.date(2026, 5, 10), datetime.time(14, 30)
    ) is True

    repo._redis.exists.return_value = 0
    assert await repo.is_slot_locked(
        uuid4(), datetime.date(2026, 5, 10), datetime.time(14, 30)
    ) is False
