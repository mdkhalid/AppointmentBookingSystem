"""Turn orchestrator tests — use a fake LLM to verify deterministic token savings."""
import asyncio
from datetime import date, timedelta

from src.app.core.booking import BookingService
from src.app.core.memory_repository import InMemoryRepository, seed_demo_clinic
from src.app.core.orchestrator import TurnOrchestrator
from src.app.core.session import InMemorySessionStore, SessionState
from src.app.core.state_machine import State


class FakeLLM:
    def __init__(self, intent="book"):
        self.intent = intent
        self.calls = []

    async def extract_turn(self, system_prompt, compact_state, transcript):
        self.calls.append(transcript)
        return {"intent": self.intent, "slots": {},
                "reply": "ठीक है, आगे बताएँ।", "need": "none"}


def _setup(llm=None, budget=2500):
    repo = InMemoryRepository()
    tenant = seed_demo_clinic(repo)
    sessions = InMemorySessionStore()
    svc = BookingService(repo)
    orch = TurnOrchestrator(llm or FakeLLM(), svc, repo, sessions, tenant)
    sessions.save(SessionState(call_id="ca_t1", tenant_id=tenant.id,
                               state=State.GREETING, token_budget=budget))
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
    tomorrow = (date.today() + timedelta(days=1)).strftime("%d %B")

    r1 = run(orch.handle("ca_t1", "डॉक्टर शर्मा से कल शाम 4 बजे अपॉइंटमेंट चाहिए", "+919876543210"))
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
