"""Turn orchestrator — deterministic-first conversation engine (LLD §5.1, doc 06).

Only INTENT / SLOT_FILL ambiguity calls the LLM. Greetings, safety, slot parsing,
confirmations, history lookup and FAQ templates cost 0 LLM tokens.
"""

import logging
from dataclasses import dataclass, field
from datetime import date, datetime

from .availability import clinic_tz, get_slots
from .booking import BookingService
from .models import Tenant
from .repository import Repository
from .session import SessionState, SessionStore
from .slot_parser import extract_slots
from .state_machine import (
    State,
    detect_language,
    is_emergency,
    is_handoff_request,
    needs_llm,
    next_state,
)

logger = logging.getLogger(__name__)

TEMPLATES = {
    "hi": {
        "greeting": "नमस्ते, मैं {agent} हूँ। आप किस विषय में मदद चाहेंगे?",
        "emergency": "अभी किसी व्यक्ति को जोड़ रहा हूँ, कृपया प्रतीक्षा करें।",
        "handoff": "मैं आपको किसी व्यक्ति से जोड़ता हूँ।",
        "budget": "माफ़ कीजिए, मैं आपको किसी व्यक्ति से जोड़ रहा हूँ।",
        "offer": "उपलब्ध समय: {slots}। कौन सा ठीक है?",
        "confirm": "{doctor} के साथ {when} बुक कर दूँ? हाँ कहें।",
        "booked": "धन्यवाद, आपका अपॉइंटमेंट कन्फर्म है। कोड {code}।",
        "ask_name": "आपका नाम क्या है?",
        "ask_phone": "आपका फ़ोन नंबर क्या है?",
        "repeat": "कृपया दोबारा कहें।",
        "hours": "क्लिनिक सुबह 9 से शाम 6 बजे तक खुला है।",
        "history": "आपकी पिछली अपॉइंटमेंट: {items}",
        "history_empty": "आपकी कोई पिछली अपॉइंटमेंट नहीं मिली।",
        "fallback": "माफ़ कीजिए, समझ नहीं पाई। किसी व्यक्ति से जोड़ दूँ?",
    },
    "en": {
        "greeting": "Hello, I'm {agent}. How can I help you today?",
        "emergency": "Connecting you to a person right away, please hold.",
        "handoff": "Let me connect you to a person.",
        "budget": "Sorry, I'll connect you to a person now.",
        "offer": "Available times: {slots}. Which one works?",
        "confirm": "Shall I book {doctor} at {when}? Please say yes.",
        "booked": "Thank you, your appointment is confirmed. Code {code}.",
        "ask_name": "May I have your name?",
        "ask_phone": "What is your phone number?",
        "repeat": "Please say that again.",
        "hours": "The clinic is open from 9 AM to 6 PM.",
        "history": "Your previous appointments: {items}",
        "history_empty": "I couldn't find any previous appointments.",
        "fallback": "Sorry, I didn't catch that. Shall I connect you to a person?",
    },
}

YES_WORDS = {"हाँ", "हां", "हा", "yes", "yeah", "ok", "okay", "ठीक है", "confirm", "करें"}
NO_WORDS = {"नहीं", "नही", "no", "cancel", "change", "बदलें"}
FIRST_WORDS = {"पहला", "पहली", "first", "1", "एक"}
HOURS_WORDS = {"hours", "timing", "open", "समय", "कब खुलता", "क्लिनिक का समय"}
HISTORY_WORDS = {"history", "previous", "last appointment", "पिछली", "पिछले", "इतिहास"}


@dataclass
class TurnResult:
    reply: str
    state: State
    lang: str
    llm_called: bool = False
    tokens_used: int = 0
    handoff: bool = False
    booking: dict | None = None
    record: dict = field(default_factory=dict)


class TurnOrchestrator:
    def __init__(
        self, llm, booking: BookingService, repo: Repository, sessions: SessionStore, tenant: Tenant
    ):
        self.llm = llm
        self.booking = booking
        self.repo = repo
        self.sessions = sessions
        self.tenant = tenant

    def _t(self, session: SessionState, key: str, **kwargs) -> str:
        return TEMPLATES[session.lang][key].format(agent=self.tenant.agent_name, **kwargs)

    async def handle(self, call_id: str, transcript: str, from_number: str = "") -> TurnResult:
        s = self.sessions.get(self.tenant.id, call_id) or SessionState(
            call_id=call_id,
            tenant_id=self.tenant.id,
            lang=detect_language(transcript),
            state=State.GREETING,
            slots={"phone": from_number} if from_number else {},
        )
        s.turn += 1
        raw = transcript.strip()
        low = raw.lower()
        if s.state == State.GREETING and raw:
            s.state = State.INTENT
        llm_called = False
        booking_result = None
        handoff = False
        reply = ""

        # 1. Safety first — 0 tokens
        if is_emergency(raw):
            s.state = State.HANDOFF
            reply = self._t(s, "emergency")
            handoff = True
        elif is_handoff_request(raw):
            s.state = State.HANDOFF
            reply = self._t(s, "handoff")
            handoff = True
        elif s.over_budget():
            s.state = State.HANDOFF
            reply = self._t(s, "budget")
            handoff = True

        # 2. Greeting — 0 tokens
        elif s.state == State.GREETING and not raw:
            reply = self._t(s, "greeting")

        # 3. Deterministic FAQ & history — 0 tokens
        elif any(w in low for w in HOURS_WORDS) and not s.slots.get("intent"):
            reply = self._t(s, "hours")
        elif any(w in low for w in HISTORY_WORDS) or s.state == State.HISTORY:
            phone = s.slots.get("phone") or from_number
            if phone:
                hist = self.booking.history(self.tenant.id, phone)
                items = [f"{a['starts_at'][:16]} ({a['status']})" for a in hist["appointments"][:3]]
                reply = (
                    self._t(s, "history", items=", ".join(items))
                    if items
                    else self._t(s, "history_empty")
                )
            else:
                reply = self._t(s, "ask_phone")
            s.state = State.HISTORY

        # 4. Deterministic slot parsing (rules before LLM)
        else:
            parsed = extract_slots(raw)
            s.slots.update({k: v for k, v in parsed.items() if v})
            if not s.slots.get("phone") and from_number:
                s.slots["phone"] = from_number

            # Confirmation state — deterministic yes/no, 0 tokens
            if s.state == State.CONFIRM:
                if any(w in low for w in YES_WORDS) and s.selected_slot:
                    doctor_id, starts_at = s.selected_slot
                    booking_result = self.booking.book(
                        self.tenant.id,
                        doctor_id,
                        datetime.fromisoformat(starts_at),
                        s.slots.get("patient_name") or "Patient",
                        s.slots.get("phone") or from_number,
                        s.lang,
                        call_id,
                        idempotency_key=f"book_{call_id}_{s.turn}",
                    )
                    s.state = State.NOTIFY
                    reply = self._t(s, "booked", code=booking_result["confirmation"])
                elif any(w in low for w in NO_WORDS):
                    s.state = State.SLOT_FILL
                    s.selected_slot = None
                    reply = self._t(s, "offer", slots=", ".join(s.offered_slots))
                else:
                    reply = self._t(s, "repeat")
            else:
                # Deterministic name capture after intent is known — 0 tokens
                if (
                    s.slots.get("intent") == "book"
                    and not s.slots.get("patient_name")
                    and not any(parsed.values())
                    and 1 <= len(raw.split()) <= 3
                ):
                    s.slots["patient_name"] = raw
                    reply = self._t(s, "ask_phone") if not s.slots.get("phone") else ""

                # Intent classification / slot filling — only place the LLM is called
                need_llm = needs_llm(s.state) and (
                    not s.slots.get("intent")
                    or not all(s.slots.get(k) for k in ("date", "time", "patient_name", "phone"))
                )
                projected_tokens = s.tokens_used + 300 + self._estimate_tokens(raw, {})
                if need_llm and projected_tokens >= s.token_budget:
                    s.state = State.HANDOFF
                    reply = self._t(s, "budget")
                    handoff = True
                    need_llm = False
                elif need_llm:
                    try:
                        result = await self.llm.extract_turn(
                            self._system_prompt(), s.compact_context(), raw
                        )
                    except Exception:
                        # Never leak provider details to the caller; route to a human.
                        logger.exception("LLM provider failed; routing call to handoff")
                        s.state = State.HANDOFF
                        reply = self._t(s, "handoff")
                        handoff = True
                        result = None
                    if result is not None:
                        llm_called = True
                        s.tokens_used += self._estimate_tokens(raw, result)
                        intent = result.get("intent", "chitchat")
                        if intent in (
                            "book",
                            "reschedule",
                            "cancel",
                            "history",
                            "faq",
                            "handoff",
                            "emergency",
                        ):
                            s.slots["intent"] = intent
                        for k, v in (result.get("slots") or {}).items():
                            if v and not s.slots.get(k):
                                s.slots[k] = v
                        if intent in ("emergency", "handoff"):
                            s.state = State.HANDOFF
                            reply = self._t(s, intent)
                            handoff = True
                        elif intent == "history":
                            s.state = State.HISTORY
                            reply = self._t(s, "ask_phone") if not s.slots.get("phone") else "..."
                        else:
                            reply = result.get("reply") or self._t(s, "repeat")
                            s.state = next_state(s.state, intent, s.slots)

                # Missing patient details — ask one at a time (0 tokens)
                if s.state in (State.SLOT_FILL, State.AVAILABILITY) and not handoff:
                    if not s.slots.get("patient_name"):
                        reply = self._t(s, "ask_name")
                    elif not s.slots.get("phone"):
                        reply = self._t(s, "ask_phone")
                    elif s.slots.get("intent") == "book":
                        day = (
                            date.fromisoformat(s.slots["date"])
                            if s.slots.get("date")
                            and len(s.slots["date"]) == 10
                            and s.slots["date"][4] == "-"
                            else date.today()
                        )
                        slots = get_slots(
                            self.repo,
                            self.tenant,
                            day,
                            doctor_id=s.slots.get("doctor"),
                            preferred_time=s.slots.get("time"),
                            lang=s.lang,
                            limit=3,
                        )
                        if slots:
                            s.offered_slots = [
                                sl.label_hi if s.lang == "hi" else sl.label_en for sl in slots
                            ]
                            chosen = self._pick_slot(slots, s.slots.get("time"), low)
                            s.selected_slot = (chosen.doctor_id, chosen.starts_at.isoformat())
                            s.slots["doctor"] = chosen.doctor_id
                            s.slots["starts_at"] = chosen.starts_at.isoformat()
                            s.state = State.CONFIRM
                            reply = (
                                self._t(s, "offer", slots=", ".join(s.offered_slots))
                                + " "
                                + self._t(
                                    s, "confirm", doctor=chosen.doctor_name, when=s.offered_slots[0]
                                )
                            )
                        else:
                            reply = self._t(s, "repeat")

        s.add_turn("u", raw)
        s.add_turn("a", reply)
        self.sessions.save(s)
        return TurnResult(
            reply=reply,
            state=s.state,
            lang=s.lang,
            llm_called=llm_called,
            tokens_used=s.tokens_used,
            handoff=handoff,
            booking=booking_result,
            record={"turn": s.turn, "intent": s.slots.get("intent", "")},
        )

    def _system_prompt(self) -> str:
        from ..providers.llm import SYSTEM_PROMPT_PLACEHOLDER

        # replace() rather than format() because the prompt contains JSON braces
        return (
            SYSTEM_PROMPT_PLACEHOLDER.replace("{agent_name}", self.tenant.agent_name)
            .replace("{clinic_name}", self.tenant.name)
            .replace("{lang}", "Hindi or English (mirror caller)")
        )

    @staticmethod
    def _estimate_tokens(transcript: str, result: dict) -> int:
        """Use provider-reported usage when available, else a rough character estimate."""
        tokens_in = result.get("tokens_in")
        tokens_out = result.get("tokens_out")
        if isinstance(tokens_in, int) and isinstance(tokens_out, int):
            return tokens_in + tokens_out
        return max(1, (len(transcript) + len(str(result))) // 4)

    @staticmethod
    def _pick_slot(slots, preferred_time, low):
        for word in FIRST_WORDS:
            if word in low:
                return slots[0]
        if preferred_time:
            for sl in slots:
                local = sl.starts_at.astimezone(clinic_tz("Asia/Kolkata"))
                if f"{local.hour:02d}:{local.minute:02d}" == preferred_time:
                    return sl
        return slots[0]
