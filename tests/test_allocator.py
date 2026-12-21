"""Unit tests for the allocation engine, against a fresh in-memory store."""

import threading
import time

import pytest

from src.models import TokenSource, TokenStatus
from src.services.token_allocator import AllocationError


def book(allocator, slot, source=TokenSource.WALK_IN, name="Patient", **kw):
    token, position = allocator.allocate_token(name, "9876543210", slot.id, source, **kw)
    return token, position


# --- Priority and ordering -------------------------------------------------

def test_queue_orders_by_priority_then_arrival(allocator, make_slot):
    slot = make_slot(capacity=10)
    walk1, _ = book(allocator, slot, TokenSource.WALK_IN, "walk1")
    online, _ = book(allocator, slot, TokenSource.ONLINE, "online")
    walk2, _ = book(allocator, slot, TokenSource.WALK_IN, "walk2")
    paid, _ = book(allocator, slot, TokenSource.PAID_PRIORITY, "paid")
    follow, _ = book(allocator, slot, TokenSource.FOLLOW_UP, "follow")

    queue = [t.patient_name for t in allocator.get_slot_status(slot.id).active_queue]
    assert queue == ["paid", "follow", "online", "walk1", "walk2"]


def test_queue_position_reflects_priority(allocator, make_slot):
    slot = make_slot(capacity=10)
    book(allocator, slot, TokenSource.WALK_IN)
    _, position = book(allocator, slot, TokenSource.PAID_PRIORITY)
    assert position == 1


def test_call_next_follows_queue_order(allocator, make_slot):
    slot = make_slot(capacity=10)
    book(allocator, slot, TokenSource.WALK_IN, "walk")
    book(allocator, slot, TokenSource.FOLLOW_UP, "follow")

    assert allocator.call_next_token(slot.id).patient_name == "follow"
    assert allocator.call_next_token(slot.id).patient_name == "walk"
    assert allocator.call_next_token(slot.id) is None


def test_call_next_unknown_slot_raises(allocator):
    with pytest.raises(AllocationError) as e:
        allocator.call_next_token("NOPE")
    assert e.value.code == "SLOT_NOT_FOUND"


# --- Capacity ---------------------------------------------------------------

def test_full_slot_rejects_non_emergency(allocator, make_slot):
    slot = make_slot(capacity=2)
    book(allocator, slot)
    book(allocator, slot)
    with pytest.raises(AllocationError) as e:
        book(allocator, slot)
    assert e.value.code == "SLOT_FULL"


def test_completed_patients_still_count_against_capacity(allocator, make_slot):
    slot = make_slot(capacity=2)
    first, _ = book(allocator, slot)
    book(allocator, slot)
    allocator.call_next_token(slot.id)
    allocator.complete_token(first.id)

    with pytest.raises(AllocationError) as e:
        book(allocator, slot)
    assert e.value.code == "SLOT_FULL"
    assert allocator.get_slot_status(slot.id).booked_count == 2


def test_cancellation_frees_a_seat(allocator, make_slot):
    slot = make_slot(capacity=1)
    token, _ = book(allocator, slot)
    allocator.cancel_token(token.id)
    book(allocator, slot)  # does not raise


def test_concurrent_bookings_never_overfill(allocator, make_slot, store, monkeypatch):
    slot = make_slot(capacity=5)

    # Slow the capacity check (as a DB round-trip would) so that, without the
    # lock around check-then-create, threads reliably interleave and overfill.
    original = type(store).get_slot_statistics

    def slow_stats(self, slot_id):
        result = original(self, slot_id)
        time.sleep(0.001)
        return result

    monkeypatch.setattr(type(store), "get_slot_statistics", slow_stats)
    errors, barrier = [], threading.Barrier(20)

    def worker():
        barrier.wait()
        try:
            book(allocator, slot)
        except AllocationError as e:
            errors.append(e.code)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert allocator.get_slot_status(slot.id).booked_count == 5
    assert errors == ["SLOT_FULL"] * 15


# --- Waitlist ---------------------------------------------------------------

def test_full_slot_can_waitlist(allocator, make_slot):
    slot = make_slot(capacity=1)
    book(allocator, slot)
    token, position = book(allocator, slot, waitlist_if_full=True)

    assert token.status == TokenStatus.WAITLISTED
    assert position == 1
    status = allocator.get_slot_status(slot.id)
    assert status.waitlisted_count == 1
    assert [t.id for t in status.waitlist] == [token.id]
    assert token.id not in [t.id for t in status.active_queue]


def test_waitlisted_token_is_never_called(allocator, make_slot):
    slot = make_slot(capacity=1)
    first, _ = book(allocator, slot)
    book(allocator, slot, waitlist_if_full=True)

    assert allocator.call_next_token(slot.id).id == first.id
    assert allocator.call_next_token(slot.id) is None


def test_cancel_promotes_highest_priority_waitlisted(allocator, make_slot, store):
    slot = make_slot(capacity=1)
    booked, _ = book(allocator, slot)
    walk, _ = book(allocator, slot, TokenSource.WALK_IN, "walk", waitlist_if_full=True)
    follow, _ = book(allocator, slot, TokenSource.FOLLOW_UP, "follow", waitlist_if_full=True)

    _, promoted = allocator.cancel_token(booked.id)

    assert [t.id for t in promoted] == [follow.id]
    assert store.get_token(follow.id).status == TokenStatus.WAITING
    assert store.get_token(walk.id).status == TokenStatus.WAITLISTED
    log = store.get_reallocations(slot_id=slot.id)
    assert [e["type"] for e in log] == ["waitlist_promotion"]


def test_no_show_promotes_from_waitlist(allocator, make_slot, store):
    slot = make_slot(capacity=1)
    booked, _ = book(allocator, slot)
    waiting, _ = book(allocator, slot, waitlist_if_full=True)
    allocator.call_next_token(slot.id)

    _, promoted = allocator.mark_no_show(booked.id)
    assert [t.id for t in promoted] == [waiting.id]


def test_cancelling_waitlisted_token_promotes_nobody(allocator, make_slot):
    slot = make_slot(capacity=1)
    book(allocator, slot)
    waiting, _ = book(allocator, slot, waitlist_if_full=True)

    token, promoted = allocator.cancel_token(waiting.id)
    assert token.status == TokenStatus.CANCELLED
    assert promoted == []


def test_waitlisted_token_cannot_be_no_show(allocator, make_slot):
    slot = make_slot(capacity=1)
    book(allocator, slot)
    waiting, _ = book(allocator, slot, waitlist_if_full=True)
    with pytest.raises(AllocationError) as e:
        allocator.mark_no_show(waiting.id)
    assert e.value.code == "INVALID_STATUS"


# --- Status rules -----------------------------------------------------------

def test_complete_requires_called(allocator, make_slot):
    slot = make_slot()
    token, _ = book(allocator, slot)
    with pytest.raises(AllocationError) as e:
        allocator.complete_token(token.id)
    assert e.value.code == "INVALID_STATUS"


def test_cannot_cancel_completed(allocator, make_slot):
    slot = make_slot()
    token, _ = book(allocator, slot)
    allocator.call_next_token(slot.id)
    allocator.complete_token(token.id)
    with pytest.raises(AllocationError) as e:
        allocator.cancel_token(token.id)
    assert e.value.code == "INVALID_STATUS"


# --- Emergencies ------------------------------------------------------------

def test_emergency_jumps_queue_and_bumps_lowest_priority(allocator, make_slot, store):
    slot = make_slot("09:00", "10:00", capacity=2)
    later = make_slot("10:00", "11:00", capacity=2)
    online, _ = book(allocator, slot, TokenSource.ONLINE, "online")
    walk, _ = book(allocator, slot, TokenSource.WALK_IN, "walk")

    emergency, position, bumped = allocator.insert_emergency("em", "9876543210", slot.id)

    assert position == 1
    assert bumped.id == walk.id
    assert store.get_token(walk.id).slot_id == later.id
    assert store.get_token(online.id).slot_id == slot.id
    assert [e["type"] for e in store.get_reallocations()] == ["emergency_bump"]


def test_emergency_allowed_over_capacity_when_no_later_slot(allocator, make_slot):
    slot = make_slot(capacity=1)
    book(allocator, slot)
    emergency, position, bumped = allocator.insert_emergency("em", "9876543210", slot.id)

    assert bumped is None
    assert position == 1
    assert allocator.get_slot_status(slot.id).booked_count == 2


def test_emergency_never_bumps_another_emergency(allocator, make_slot, store):
    slot = make_slot(capacity=1)
    make_slot("10:00", "11:00", capacity=5)
    first, _, _ = allocator.insert_emergency("em1", "9876543210", slot.id)
    _, _, bumped = allocator.insert_emergency("em2", "9876543210", slot.id)

    assert bumped is None
    assert store.get_token(first.id).slot_id == slot.id


# --- Delays -----------------------------------------------------------------

def test_long_delay_moves_two_lowest_priority(allocator, make_slot, store):
    slot = make_slot("09:00", "10:00", capacity=5)
    later = make_slot("10:00", "11:00", capacity=5)
    paid, _ = book(allocator, slot, TokenSource.PAID_PRIORITY, "paid")
    online, _ = book(allocator, slot, TokenSource.ONLINE, "online")
    walk1, _ = book(allocator, slot, TokenSource.WALK_IN, "walk1")
    walk2, _ = book(allocator, slot, TokenSource.WALK_IN, "walk2")

    _, moved = allocator.handle_delay(slot.id, 45, auto_reallocate=True)

    assert {t.id for t in moved} == {walk1.id, walk2.id}
    assert store.get_token(walk1.id).slot_id == later.id
    assert store.get_token(paid.id).slot_id == slot.id
    assert len(store.get_reallocations(doctor_id=slot.doctor_id)) == 2


def test_short_delay_moves_nobody(allocator, make_slot):
    slot = make_slot("09:00", "10:00", capacity=5)
    make_slot("10:00", "11:00", capacity=5)
    for _ in range(4):
        book(allocator, slot)

    updated, moved = allocator.handle_delay(slot.id, 15, auto_reallocate=True)
    assert moved == []
    assert updated.is_delayed and updated.delay_minutes == 15


def test_reallocation_log_survives_new_allocator(allocator, make_slot, store):
    """The log lives in the store, so per-request allocators share it."""
    from src.services.token_allocator import TokenAllocator

    slot = make_slot("09:00", "10:00", capacity=1)
    make_slot("10:00", "11:00", capacity=5)
    book(allocator, slot)
    allocator.insert_emergency("em", "9876543210", slot.id)

    assert len(TokenAllocator(store).get_reallocation_log()) == 1
