"""Turn orchestrator — deterministic-first conversation engine (LLD §5.1, doc 06).

Only INTENT / SLOT_FILL ambiguity calls the LLM. Greetings, safety, slot parsing,
confirmations, history lookup and FAQ templates cost 0 LLM tokens.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from .availability import clinic_tz, get_slots, now_local
from .booking import BookingService
from .errors import DomainError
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
        "no_upcoming": "आपका कोई आगामी अपॉइंटमेंट नहीं मिला।",
        "ask_reschedule_time": "आपका वर्तमान अपॉइंटमेंट {when} ({doctor}) है। नया समय बताइए।",
        "reschedule_confirm": "{doctor} के साथ {when} पर बदल दूँ? हाँ कहें।",
        "rescheduled": "आपका अपॉइंटमेंट {when} पर {doctor} के साथ बदल दिया गया है। कोड {code}।",
        "cancel_confirm": "आपका अपॉइंटमेंट {when} ({doctor}) है। इसे रद्द कर दूँ? हाँ कहें।",
        "cancelled": "आपका अपॉइंटमेंट रद्द कर दिया गया है।",
        "keep": "ठीक है, अपॉइंटमेंट वैसा ही रहेगा।",
        "no_slots": "उस समय कोई स्लॉट उपलब्ध नहीं है। कृपया दूसरा समय बताइए।",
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
        "no_upcoming": "I couldn't find any upcoming appointment for your number.",
        "ask_reschedule_time": "Your current appointment is {when} with {doctor}. What new time works?",
        "reschedule_confirm": "Shall I reschedule to {when} with {doctor}? Please say yes.",
        "rescheduled": "Your appointment is rescheduled to {when} with {doctor}. Code {code}.",
        "cancel_confirm": "Your appointment is {when} with {doctor}. Shall I cancel it? Please say yes.",
        "cancelled": "Your appointment has been cancelled.",
        "keep": "Okay, I'll keep your appointment as it is.",
        "no_slots": "No slots are available at that time. Please suggest another time.",
    },
}

YES_WORDS = {"हाँ", "हां", "हा", "yes", "yeah", "ok", "okay", "ठीक है", "confirm", "करें"}
NO_WORDS = {"नहीं", "नही", "no", "cancel", "change", "बदलें"}
FIRST_WORDS = {"पहला", "पहली", "first", "1", "एक"}
HOURS_WORDS = {"hours", "timing", "open", "समय", "कब खुलता", "क्लिनिक का समय"}
HISTORY_WORDS = {"history", "previous", "last appointment", "पिछली", "पिछले", "इतिहास"}
RESCHEDULE_WORDS = {
    "reschedule",
    "change appointment",
    "change my appointment",
    "अपॉइंटमेंट बदल",
    "समय बदल",
    "बदलना चाहता",
    "बदलना चाहती",
}
CANCEL_APPT_WORDS = {
    "cancel appointment",
    "cancel my appointment",
    "appointment cancel",
    "रद्द",
    "कैंसिल",
    "कैंसल",
}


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

    @staticmethod
    def _clear_action(session: SessionState) -> None:
        for key in (
            "pending_action",
            "target_appointment_id",
            "target_starts_at",
            "target_doctor_id",
            "new_starts_at",
            "new_doctor_id",
        ):
            session.slots.pop(key, None)

    def _doctor_name(self, doctor_id: str) -> str:
        doctor = self.repo.get_doctor(self.tenant.id, doctor_id) if doctor_id else None
        return doctor.name if doctor else (doctor_id or "")

    def _format_when(self, starts_at: str) -> str:
        if not starts_at:
            return ""
        try:
            dt = datetime.fromisoformat(starts_at)
        except ValueError:
            return starts_at
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(clinic_tz(self.tenant.timezone)).strftime("%d %b %I:%M %p")

    def _upcoming_appointment(self, phone: str) -> dict | None:
        now = datetime.now(UTC)
        history = self.booking.history(self.tenant.id, phone)
        for appt in history["appointments"]:
            if appt["status"] != "confirmed":
                continue
            try:
                starts_at = datetime.fromisoformat(appt["starts_at"])
            except ValueError:
                continue
            if starts_at > now:
                return appt
        return None

    def _handle_change_request(
        self, s: SessionState, low: str, from_number: str
    ) -> tuple[str, dict | None]:
        """Reschedule/cancel voice flow: locate the appointment, then confirm."""
        intent = s.slots.get("intent")
        phone = s.slots.get("phone") or from_number
        if phone:
            s.slots["phone"] = phone
        if not phone:
            s.state = State.SLOT_FILL
            return self._t(s, "ask_phone"), None

        target_id = s.slots.get("target_appointment_id")
        if target_id:
            appt = self.repo.get_appointment(self.tenant.id, target_id)
            found = (
                {
                    "appointment_id": appt.id,
                    "doctor_id": appt.doctor_id,
                    "starts_at": appt.starts_at.isoformat(),
                    "status": appt.status,
                }
                if appt and appt.status == "confirmed"
                else None
            )
        else:
            found = None
        if found is None:
            found = self._upcoming_appointment(phone)
        if found is None:
            reply = self._t(s, "no_upcoming")
            s.state = State.INTENT
            s.slots.pop("intent", None)
            self._clear_action(s)
            return reply, None

        s.slots["target_appointment_id"] = found["appointment_id"]
        s.slots["target_starts_at"] = found["starts_at"]
        s.slots["target_doctor_id"] = found["doctor_id"]
        when = self._format_when(found["starts_at"])
        doctor = self._doctor_name(found["doctor_id"])

        if intent == "cancel":
            s.slots["pending_action"] = "cancel"
            s.state = State.CONFIRM
            return self._t(s, "cancel_confirm", when=when, doctor=doctor), None

        # Reschedule: need a desired date/time before offering slots.
        if not s.slots.get("date") and not s.slots.get("time"):
            s.state = State.SLOT_FILL
            return self._t(s, "ask_reschedule_time", when=when, doctor=doctor), None

        raw_date = s.slots.get("date", "")
        day = (
            date.fromisoformat(raw_date)
            if len(raw_date) == 10 and raw_date[4] == "-"
            else now_local(self.tenant).date()
        )
        slots = get_slots(
            self.repo,
            self.tenant,
            day,
            doctor_id=found["doctor_id"],
            preferred_time=s.slots.get("time"),
            lang=s.lang,
            limit=3,
        )
        if not slots:
            s.state = State.SLOT_FILL
            s.slots.pop("date", None)
            s.slots.pop("time", None)
            return self._t(s, "no_slots"), None

        s.offered_slots = [sl.label_hi if s.lang == "hi" else sl.label_en for sl in slots]
        chosen = self._pick_slot(slots, s.slots.get("time"), low)
        s.slots["new_doctor_id"] = chosen.doctor_id
        s.slots["new_starts_at"] = chosen.starts_at.isoformat()
        s.slots["pending_action"] = "reschedule"
        s.state = State.CONFIRM
        doctor = self._doctor_name(chosen.doctor_id)
        return self._t(s, "reschedule_confirm", when=s.offered_slots[0], doctor=doctor), None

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
        if s.state in (State.NOTIFY, State.END) and raw:
            # Allow a new request after a completed booking/cancel/reschedule.
            s.state = State.INTENT
            s.slots.pop("intent", None)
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
                action = s.slots.get("pending_action")
                if action == "cancel":
                    if any(w in low for w in YES_WORDS):
                        target = s.slots.get("target_appointment_id", "")
                        booking_result = self.booking.cancel(self.tenant.id, target, call_id)
                        reply = self._t(s, "cancelled")
                        s.state = State.END
                        self._clear_action(s)
                    elif any(w in low for w in NO_WORDS):
                        reply = self._t(s, "keep")
                        s.state = State.END
                        self._clear_action(s)
                    else:
                        reply = self._t(s, "repeat")
                elif action == "reschedule" and s.slots.get("new_starts_at"):
                    if any(w in low for w in YES_WORDS):
                        starts_at = datetime.fromisoformat(s.slots["new_starts_at"])
                        try:
                            booking_result = self.booking.reschedule(
                                self.tenant.id,
                                s.slots.get("target_appointment_id", ""),
                                starts_at,
                                call_id,
                            )
                        except DomainError:
                            s.state = State.SLOT_FILL
                            s.slots.pop("pending_action", None)
                            s.slots.pop("new_starts_at", None)
                            s.slots.pop("new_doctor_id", None)
                            reply = self._t(s, "no_slots")
                        else:
                            when = (
                                s.offered_slots[0]
                                if s.offered_slots
                                else self._format_when(booking_result["starts_at"])
                            )
                            doctor = self._doctor_name(
                                s.slots.get("new_doctor_id") or booking_result["doctor_id"]
                            )
                            reply = self._t(
                                s,
                                "rescheduled",
                                when=when,
                                doctor=doctor,
                                code=booking_result["confirmation"],
                            )
                            s.state = State.NOTIFY
                            self._clear_action(s)
                    elif any(w in low for w in NO_WORDS):
                        s.state = State.SLOT_FILL
                        s.slots.pop("pending_action", None)
                        s.slots.pop("new_starts_at", None)
                        s.slots.pop("new_doctor_id", None)
                        s.slots.pop("date", None)
                        s.slots.pop("time", None)
                        when = self._format_when(s.slots.get("target_starts_at", ""))
                        doctor = self._doctor_name(s.slots.get("target_doctor_id", ""))
                        reply = self._t(s, "ask_reschedule_time", when=when, doctor=doctor)
                    else:
                        reply = self._t(s, "repeat")
                elif any(w in low for w in YES_WORDS) and s.selected_slot:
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
                # Deterministic reschedule/cancel intent detection — 0 tokens
                if not s.slots.get("intent"):
                    if any(w in low for w in RESCHEDULE_WORDS):
                        s.slots["intent"] = "reschedule"
                    elif any(w in low for w in CANCEL_APPT_WORDS):
                        s.slots["intent"] = "cancel"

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
                change_intent = s.slots.get("intent") in ("reschedule", "cancel")
                need_llm = (
                    not change_intent
                    and needs_llm(s.state)
                    and (
                        not s.slots.get("intent")
                        or not all(
                            s.slots.get(k) for k in ("date", "time", "patient_name", "phone")
                        )
                    )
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

                # Voice reschedule / cancel — find the appointment and confirm
                if (
                    s.slots.get("intent") in ("reschedule", "cancel")
                    and s.state not in (State.NOTIFY, State.END)
                    and not handoff
                ):
                    reply, booking_result = self._handle_change_request(s, low, from_number)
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
