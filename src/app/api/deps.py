"""Dependency wiring — PLACEHOLDER in-memory singletons for local dev.

Swap `InMemoryRepository` for a Postgres Repository and `InMemorySessionStore`
for Redis without changing the API routes.
"""
from ..core.booking import BookingService
from ..core.memory_repository import InMemoryRepository, seed_demo_clinic
from ..core.session import InMemorySessionStore

_repo = InMemoryRepository()
seed_demo_clinic(_repo)
_booking = BookingService(_repo)
_sessions = InMemorySessionStore()


def get_repo() -> InMemoryRepository:
    return _repo


def get_booking() -> BookingService:
    return _booking


def get_sessions() -> InMemorySessionStore:
    return _sessions
