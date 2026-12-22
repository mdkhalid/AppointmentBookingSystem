"""Compact call session state & store (LLD §5.2).

Token optimization: only the last 2 turns + slot object are ever sent to the LLM.
PLACEHOLDER store — replace with Redis (Cluster) for multi-worker deployments.
"""
import time
from dataclasses import dataclass, field
from typing import Optional, Protocol

from .state_machine import State

MAX_HISTORY_TURNS = 2
DEFAULT_TOKEN_BUDGET = 2500


@dataclass
class SessionState:
    call_id: str
    tenant_id: str
    lang: str = "hi"
    state: State = State.IDLE
    turn: int = 0
    tokens_used: int = 0
    token_budget: int = DEFAULT_TOKEN_BUDGET
    slots: dict = field(default_factory=dict)
    offered_slots: list[str] = field(default_factory=list)
    selected_slot: Optional[str] = None
    confirmed: bool = False
    history: list[dict] = field(default_factory=list)  # {"r": "u"|"a", "t": "..."}

    def add_turn(self, role: str, text: str) -> None:
        self.history.append({"r": role, "t": text})
        self.history = self.history[-(MAX_HISTORY_TURNS * 2):]

    def compact_context(self) -> dict:
        """State sent to the LLM — never the full transcript."""
        return {
            "call_id": self.call_id,
            "lang": self.lang,
            "state": self.state.value,
            "slots": {k: v for k, v in self.slots.items() if v},
            "history": self.history,
        }

    def over_budget(self) -> bool:
        return self.tokens_used >= self.token_budget


class SessionStore(Protocol):
    def get(self, tenant_id: str, call_id: str) -> Optional[SessionState]: ...
    def save(self, session: SessionState, ttl_s: int = 900) -> None: ...
    def delete(self, tenant_id: str, call_id: str) -> None: ...


class InMemorySessionStore:
    """PLACEHOLDER — single-process only; swap for Redis in production."""

    def __init__(self):
        self._data: dict[tuple[str, str], tuple[SessionState, float]] = {}

    def get(self, tenant_id: str, call_id: str) -> Optional[SessionState]:
        item = self._data.get((tenant_id, call_id))
        if not item:
            return None
        state, expires = item
        if expires < time.time():
            self.delete(tenant_id, call_id)
            return None
        return state

    def save(self, session: SessionState, ttl_s: int = 900) -> None:
        self._data[(session.tenant_id, session.call_id)] = (session, time.time() + ttl_s)

    def delete(self, tenant_id: str, call_id: str) -> None:
        self._data.pop((tenant_id, call_id), None)
