"""Core domain tests — no external providers required."""

from datetime import UTC, date, datetime, timedelta

import pytest

from src.app.core.availability import clinic_tz, get_slots
from src.app.core.booking import BookingService
from src.app.core.errors import InvalidSlotError, SlotTakenError
from src.app.core.memory_repository import InMemoryRepository, seed_demo_clinic
from src.app.core.session import InMemorySessionStore, SessionState
from src.app.core.slot_parser import extract_slots, parse_date, parse_phone, parse_time
from src.app.core.state_machine import (
    State,
    detect_language,
    is_emergency,
    is_handoff_request,
    needs_llm,
    next_state,
)


def _next_slot(repo, tenant, doctor_id="d_sharma"):
    tz = clinic_tz(tenant.timezone)
    base = datetime.now(tz) + timedelta(days=1)
    while base.weekday() >= 5:
        base += timedelta(days=1)
    base = base.replace(hour=10, minute=0, second=0, microsecond=0)
    return base.astimezone(UTC)


# ---- Slot parsing ----
def test_parse_date_hindi_and_english():
    today = date(2026, 12, 22)
    assert parse_date("कल शाम 4 बजे", today) == "2026-12-23"
    assert parse_date("tomorrow evening", today) == "2026-12-23"
    assert parse_date("आज", today) == "2026-12-22"
    assert parse_date("23/12/2026", today) == "2026-12-23"


def test_parse_time_hindi_and_english():
    assert parse_time("शाम 4 बजे") == "16:00"
    assert parse_time("4 baje sham") == "16:00"
    assert parse_time("10:30 am") == "10:30"
    assert parse_time("16:00") == "16:00"
    # Numeric dates must not be mistaken for a time (day component).
    assert parse_time("01-01-2027 10 बजे") == "10:00"
    assert parse_time("01/01/2027") is None


def test_parse_phone():
    assert parse_phone("मेरा नंबर 9876543210 है") == "+919876543210"
    assert parse_phone("call +91 98765 43210") == "+919876543210"


def test_extract_slots_only_fills_recognized():
    slots = extract_slots("डॉक्टर शर्मा से कल शाम 4 बजे अपॉइंटमेंट")
    assert slots["date"]
    assert slots["time"] == "16:00"
    assert slots["phone"] is None


# ---- State machine ----
def test_language_detection():
    assert detect_language("मुझे अपॉइंटमेंट चाहिए") == "hi"
    assert detect_language("I need an appointment") == "en"


def test_safety_and_deterministic_routing():
    assert is_emergency("chest pain")
    assert is_emergency("साँस नहीं आ रही")
    assert is_handoff_request("let me talk to a person")
    assert is_handoff_request("साहब से बात करनी है")
    assert needs_llm(State.INTENT) and needs_llm(State.SLOT_FILL)
    assert not needs_llm(State.GREETING) and not needs_llm(State.CONFIRM)
    assert next_state(State.INTENT, "emergency", {}) == State.HANDOFF
    assert next_state(State.INTENT, "history", {}) == State.HISTORY
    assert (
        next_state(
            State.SLOT_FILL,
            "book",
            {"doctor": "d", "date": "x", "time": "y", "patient_name": "n", "phone": "p"},
        )
        == State.AVAILABILITY
    )


# ---- Availability ----
def test_availability_ranks_and_formats_bilingual():
    repo = InMemoryRepository()
    tenant = seed_demo_clinic(repo)
    day = date.today() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    slots = get_slots(
        repo,
        tenant,
        day,
        doctor_id="d_sharma",
        preferred_time="16:00",
        lang="hi",
        limit=3,
    )
    assert len(slots) == 3
    assert "बजे" in slots[0].label_hi
    assert "PM" in slots[0].label_en or "AM" in slots[0].label_en
    assert slots[0].starts_at.astimezone(clinic_tz(tenant.timezone)).hour == 16


def test_availability_excludes_booked_slots():
    repo = InMemoryRepository()
    tenant = seed_demo_clinic(repo)
    svc = BookingService(repo)
    start = _next_slot(repo, tenant)
    svc.book(tenant.id, "d_sharma", start, "राम", "+919876543210")
    slots = get_slots(
        repo,
        tenant,
        start.astimezone(clinic_tz(tenant.timezone)).date(),
        doctor_id="d_sharma",
        limit=50,
    )
    assert all(s.starts_at != start for s in slots)


# ---- Booking & history ----
def test_booking_writes_event_and_prevents_double_booking():
    repo = InMemoryRepository()
    tenant = seed_demo_clinic(repo)
    svc = BookingService(repo)
    start = _next_slot(repo, tenant)
    res = svc.book(
        tenant.id,
        "d_sharma",
        start,
        "राम",
        "+919876543210",
        call_id="ca_1",
        idempotency_key="book_ca_1_3",
    )
    assert res["confirmation"].startswith("CLN-")
    assert (
        svc.book(
            tenant.id, "d_sharma", start, "राम", "+919876543210", idempotency_key="book_ca_1_3"
        )
        == res
    )
    with pytest.raises(SlotTakenError):
        svc.book(tenant.id, "d_sharma", start, "सीता", "+919999999999")
    events = repo.list_events(tenant.id, appointment_id=res["appointment_id"])
    assert len(events) == 1 and events[0].event_type == "created"


def test_reschedule_and_cancel_keep_full_trail():
    repo = InMemoryRepository()
    tenant = seed_demo_clinic(repo)
    svc = BookingService(repo)
    start = _next_slot(repo, tenant)
    appt = svc.book(tenant.id, "d_sharma", start, "राम", "+919876543210")
    new_start = start + timedelta(minutes=30)
    svc.reschedule(tenant.id, appt["appointment_id"], new_start)
    svc.cancel(tenant.id, appt["appointment_id"])
    events = repo.list_events(tenant.id, appointment_id=appt["appointment_id"])
    assert [e.event_type for e in reversed(events)] == ["created", "rescheduled", "cancelled"]
    assert events[0].old_starts_at == new_start


def test_booking_rejects_outside_hours():
    repo = InMemoryRepository()
    tenant = seed_demo_clinic(repo)
    svc = BookingService(repo)
    bad = _next_slot(repo, tenant).astimezone(clinic_tz(tenant.timezone)).replace(hour=22, minute=0)
    with pytest.raises(InvalidSlotError):
        svc.book(tenant.id, "d_sharma", bad.astimezone(UTC), "राम", "+919876543210")


def test_combined_patient_history():
    repo = InMemoryRepository()
    tenant = seed_demo_clinic(repo)
    svc = BookingService(repo)
    start = _next_slot(repo, tenant)
    svc.book(tenant.id, "d_sharma", start, "राम", "+919876543210")
    history = svc.history(tenant.id, "+919876543210")
    assert len(history["appointments"]) == 1
    assert len(history["events"]) == 1
    assert history["patient"]["phone"] == "+919876543210"


# ---- Session ----
def test_session_caps_history_and_compact_context():
    s = SessionState(call_id="ca_1", tenant_id="t_demo")
    for i in range(6):
        s.add_turn("u", f"msg{i}")
    assert len(s.history) == 4
    compact = s.compact_context()
    assert "compact_context" not in compact and set(compact) >= {"slots", "history", "lang"}
    assert s.over_budget() is False
    s.tokens_used = 2500
    assert s.over_budget() is True


def test_session_store_expiry():
    store = InMemorySessionStore()
    s = SessionState(call_id="ca_1", tenant_id="t_demo")
    store.save(s, ttl_s=-1)
    assert store.get("t_demo", "ca_1") is None
