"""Compact conversation state machine.

Deterministic states never call the LLM (token optimization).
"""

from enum import StrEnum


class State(StrEnum):
    IDLE = "IDLE"
    LANG_SELECT = "LANG_SELECT"
    GREETING = "GREETING"
    INTENT = "INTENT"
    SLOT_FILL = "SLOT_FILL"
    AVAILABILITY = "AVAILABILITY"
    CONFIRM = "CONFIRM"
    BOOK = "BOOK"
    NOTIFY = "NOTIFY"
    HISTORY = "HISTORY"
    HANDOFF = "HANDOFF"
    FALLBACK = "FALLBACK"
    END = "END"


LLM_STATES = {State.INTENT, State.SLOT_FILL}  # only these call the LLM
EMERGENCY_WORDS = {"emergency", "chest pain", "आपातकाल", "साँस", "दिल"}


def needs_llm(state: State) -> bool:
    return state in LLM_STATES


def detect_language(transcript: str) -> str:
    """Script-based detection — 0 LLM tokens."""
    if any("\u0900" <= ch <= "\u097f" for ch in transcript):
        return "hi"
    return "en"


def is_emergency(transcript: str) -> bool:
    lowered = transcript.lower()
    return any(w in lowered for w in EMERGENCY_WORDS)


def is_handoff_request(transcript: str) -> bool:
    words = ("human", "person", "operator", "व्यक्ति", "साहब", "इंसान")
    return any(w in transcript.lower() for w in words)


def next_state(state: State, intent: str, slots: dict, confirmed: bool = False) -> State:
    """Placeholder transition function; expand per LLD §5.1."""
    if is_emergency(intent) or intent == "emergency":
        return State.HANDOFF
    if intent == "handoff":
        return State.HANDOFF
    if intent == "history":
        return State.HISTORY
    if state == State.CONFIRM:
        return State.BOOK if confirmed else State.SLOT_FILL
    if state == State.BOOK:
        return State.NOTIFY
    if intent in ("book", "reschedule", "cancel"):
        required = ("doctor", "date", "time", "patient_name", "phone")
        return State.AVAILABILITY if all(slots.get(k) for k in required) else State.SLOT_FILL
    return State.INTENT
