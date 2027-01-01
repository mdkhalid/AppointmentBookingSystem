"""Turn orchestrator tests — use a fake LLM to verify deterministic token savings."""

import asyncio
from datetime import UTC, date, datetime, timedelta

from src.app.core.availability import clinic_tz
from src.app.core.booking import BookingService
from src.app.core.memory_repository import InMemoryRepository, seed_demo_clinic
from src.app.core.models import Appointment
from src.app.core.orchestrator import TurnOrchestrator
from src.app.core.session import InMemorySessionStore, SessionState
from src.app.core.state_machine import State

PHONE = "+919876543210"


class FakeLLM:
    def __init__(self, intent="book"):
        self.intent = intent
        self.calls = []

    async def extract_turn(self, system_prompt, compact_state, transcript):
        self.calls.append(transcript)
        return {"intent": self.intent, "slots": {}, "reply": "ठीक है, आगे बताएँ।", "need": "none"}


def _setup(llm=None, budget=2500):
    repo = InMemoryRepository()
    tenant = seed_demo_clinic(repo)
    sessions = InMemorySessionStore()
    svc = BookingService(repo)
    orch = TurnOrchestrator(llm or FakeLLM(), svc, repo, sessions, tenant)
    sessions.save(
        SessionState(
            call_id="ca_t1", tenant_id=tenant.id, state=State.GREETING, token_budget=budget
        )
    )
    return orch, repo, tenant, sessions


def run(coro):
    return asyncio.run(coro)


def test_greeting_faq_and_safety_use_zero_llm_tokens():
    llm = FakeLLM()
    orch, *_ = _setup(llm)
    r = run(orch.handle("ca_t1", ""))
    assert r.llm_called is False and "नमस्ते" in r.reply

    r = run(orch.handle("ca_t1", "क्लिनिक का समय क्या है?"))
    assert r.llm_called is False and "9" in r.reply

    r = run(orch.handle("ca_t1", "chest pain"))
    assert r.llm_called is False and r.handoff is True and r.state == State.HANDOFF


def test_full_hindi_booking_flow():
    llm = FakeLLM("book")
    orch, repo, tenant, sessions = _setup(llm)
    # Use next weekday explicitly so the test is deterministic on a Saturday "today".
    # Make sure "tomorrow" from the tenant's local today is a weekday too.
    # For reliability, pass an explicit weekday date in the message.
    day = _next_weekday(1)
    msg = f"Dr Sharma se {day.isoformat()} ko shaam 4 baje appointment chahiye"
    r1 = run(orch.handle("ca_t1", msg, "+919876543210"))
    assert r1.llm_called is True
    assert "नाम" in r1.reply

    r2 = run(orch.handle("ca_t1", "राम"))
    assert "4" in r2.reply or "बजे" in r2.reply
    s = sessions.get(tenant.id, "ca_t1")
    assert s.state == State.CONFIRM

    r3 = run(orch.handle("ca_t1", "हाँ"))
    assert r3.llm_called is False
    assert r3.booking is not None and r3.booking["confirmation"].startswith("CLN-")
    assert "कन्फर्म" in r3.reply
    assert len(repo.list_appointments(tenant.id)) == 1


def test_token_budget_forces_handoff_without_llm():
    llm = FakeLLM()
    orch, *_ = _setup(llm, budget=1)
    r = run(orch.handle("ca_t1", "अपॉइंटमेंट चाहिए"))
    assert r.handoff is True and r.llm_called is False
    assert len(llm.calls) == 0


def test_history_intent_uses_llm_once_then_templates():
    llm = FakeLLM("history")
    orch, *_ = _setup(llm, budget=2500)
    r1 = run(orch.handle("ca_t1", "मेरी पिछली अपॉइंटमेंट दिखाओ", "+919876543210"))
    assert r1.state == State.HISTORY
    assert "पिछली अपॉइंटमेंट नहीं" in r1.reply or "पिछली अपॉइंटमेंट:" in r1.reply
    r2 = run(orch.handle("ca_t1", "और बताओ"))
    assert r2.llm_called is False


def _next_weekday(offset_days: int = 1) -> date:
    day = date.today() + timedelta(days=offset_days)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def _seed_appointment(repo, tenant, appointment_id: str, starts_at: datetime) -> Appointment:
    appt = Appointment(
        id=appointment_id,
        tenant_id=tenant.id,
        doctor_id="d_sharma",
        patient_name="राम",
        patient_phone=PHONE,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=15),
        language="hi",
        confirmation_code="CLN-VOICE",
    )
    return repo.save_appointment(appt)


def test_voice_cancel_flow_detects_intent_and_confirms():
    llm = FakeLLM()
    orch, repo, tenant, sessions = _setup(llm)
    starts = datetime.now(UTC) + timedelta(days=1)
    appt = _seed_appointment(repo, tenant, "ap_voice_cancel", starts)

    r1 = run(orch.handle("ca_t1", "मेरा अपॉइंटमेंट रद्द करना है", PHONE))
    assert r1.llm_called is False
    assert "रद्द कर दूँ" in r1.reply
    s = sessions.get(tenant.id, "ca_t1")
    assert s.state == State.CONFIRM and s.slots.get("pending_action") == "cancel"

    r2 = run(orch.handle("ca_t1", "हाँ"))
    assert r2.llm_called is False
    assert r2.booking is not None and r2.booking["status"] == "cancelled"
    assert repo.get_appointment(tenant.id, appt.id).status == "cancelled"
    assert "रद्द कर दिया" in r2.reply


def test_voice_reschedule_flow_offers_and_books_new_slot():
    llm = FakeLLM()
    orch, repo, tenant, sessions = _setup(llm)
    target_day = _next_weekday(1)
    old_start = datetime(
        target_day.year,
        target_day.month,
        target_day.day,
        15,
        0,
        tzinfo=clinic_tz("Asia/Kolkata"),
    )
    # Existing appointment in the afternoon; caller asks for 10:00 on the same local day.
    appt = _seed_appointment(repo, tenant, "ap_voice_resched", old_start)

    r1 = run(
        orch.handle("ca_t1", f"मेरा अपॉइंटमेंट बदलना है {target_day.strftime('%d-%m-%Y')} 10 बजे", PHONE)
    )
    assert r1.llm_called is False
    assert "बदल दूँ" in r1.reply
    s = sessions.get(tenant.id, "ca_t1")
    assert s.state == State.CONFIRM and s.slots.get("pending_action") == "reschedule"
    assert s.slots.get("new_starts_at")

    r2 = run(orch.handle("ca_t1", "हाँ"))
    assert r2.llm_called is False
    assert r2.booking is not None and r2.booking["status"] == "confirmed"
    updated = repo.get_appointment(tenant.id, appt.id)
    local = updated.starts_at.astimezone(clinic_tz("Asia/Kolkata"))
    assert local.date() == target_day and local.hour == 10
    assert "बदल दिया" in r2.reply
    events = repo.list_events(tenant.id, appointment_id=appt.id)
    assert any(e.event_type == "rescheduled" for e in events)


def test_voice_cancel_via_llm_intent_and_no_upcoming_appointment():
    llm = FakeLLM("cancel")
    orch, repo, tenant, sessions = _setup(llm)
    starts = datetime.now(UTC) + timedelta(days=1)
    appt = _seed_appointment(repo, tenant, "ap_voice_llm", starts)

    r1 = run(orch.handle("ca_t1", "please drop it", PHONE))
    assert r1.llm_called is True
    s = sessions.get(tenant.id, "ca_t1")
    assert s.slots.get("intent") == "cancel" and s.state == State.CONFIRM
    r2 = run(orch.handle("ca_t1", "yes"))
    assert repo.get_appointment(tenant.id, appt.id).status == "cancelled"
    assert r2.booking["status"] == "cancelled"

    orch2, *_ = _setup(FakeLLM())
    r = run(orch2.handle("ca_t2", "cancel my appointment", "+919999999999"))
    assert "couldn't find any upcoming" in r.reply
