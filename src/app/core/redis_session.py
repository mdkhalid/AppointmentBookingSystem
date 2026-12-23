"""Redis SessionStore implementation (LLD §5.2).

Set SESSION_BACKEND=redis in .env. Accepts an injectable client for tests.
Key: sess:{tenant_id}:{call_id}, TTL refreshed every turn.
"""

import json

from .session import SessionState


class RedisSessionStore:
    def __init__(self, redis_url: str = "redis://localhost:6379/0", client=None):
        if client is not None:
            self.client = client
        else:
            try:
                import redis
            except ImportError as exc:
                raise RuntimeError("Redis backend requires: pip install redis") from exc
            self.client = redis.Redis.from_url(redis_url, decode_responses=True)

    @staticmethod
    def _key(tenant_id: str, call_id: str) -> str:
        return f"sess:{tenant_id}:{call_id}"

    @staticmethod
    def _serialize(s: SessionState) -> str:
        return json.dumps(
            {
                "call_id": s.call_id,
                "tenant_id": s.tenant_id,
                "lang": s.lang,
                "state": s.state.value,
                "turn": s.turn,
                "tokens_used": s.tokens_used,
                "token_budget": s.token_budget,
                "slots": s.slots,
                "offered_slots": s.offered_slots,
                "selected_slot": s.selected_slot,
                "confirmed": s.confirmed,
                "history": s.history,
            }
        )

    @staticmethod
    def _deserialize(raw: str) -> SessionState:
        from .state_machine import State

        d = json.loads(raw)
        return SessionState(
            call_id=d["call_id"],
            tenant_id=d["tenant_id"],
            lang=d["lang"],
            state=State(d["state"]),
            turn=d["turn"],
            tokens_used=d["tokens_used"],
            token_budget=d["token_budget"],
            slots=d["slots"],
            offered_slots=d["offered_slots"],
            selected_slot=d["selected_slot"],
            confirmed=d["confirmed"],
            history=d["history"],
        )

    def get(self, tenant_id: str, call_id: str) -> SessionState | None:
        raw = self.client.get(self._key(tenant_id, call_id))
        return self._deserialize(raw) if raw else None

    def save(self, session: SessionState, ttl_s: int = 900) -> None:
        self.client.setex(
            self._key(session.tenant_id, session.call_id), ttl_s, self._serialize(session)
        )

    def delete(self, tenant_id: str, call_id: str) -> None:
        self.client.delete(self._key(tenant_id, call_id))
