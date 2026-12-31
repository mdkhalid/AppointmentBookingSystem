"""Dependency wiring — backend chosen by .env (default: in-memory for local dev).

REPOSITORY_BACKEND=memory|postgres   (Postgres uses src/app/db/schema.sql)
SESSION_BACKEND=memory|redis
"""

from ..config import settings
from ..core.booking import BookingService
from ..core.errors import NotFoundError
from ..core.memory_repository import InMemoryRepository, seed_demo_clinic
from ..core.orchestrator import TurnOrchestrator
from ..core.repository import Repository
from ..core.session import InMemorySessionStore, SessionStore
from ..providers.base import MessagingProvider
from ..providers.factory import get_llm
from ..providers.factory import get_messaging as get_messaging_provider


def _build_repo() -> Repository:
    if settings.repository_backend == "postgres":
        from ..core.postgres_repository import PostgresRepository

        return PostgresRepository(settings.database_url)
    if settings.repository_backend != "memory":
        raise RuntimeError(f"Unknown REPOSITORY_BACKEND='{settings.repository_backend}'")
    repo = InMemoryRepository()
    seed_demo_clinic(repo)
    return repo


def _build_sessions() -> SessionStore:
    if settings.session_backend == "redis":
        from ..core.redis_session import RedisSessionStore

        return RedisSessionStore(settings.redis_url)
    if settings.session_backend != "memory":
        raise RuntimeError(f"Unknown SESSION_BACKEND='{settings.session_backend}'")
    return InMemorySessionStore()


_repo: Repository = _build_repo()
_booking = BookingService(_repo)
_sessions: SessionStore = _build_sessions()
_tenant = _repo.get_tenant("t_demo") or (_repo.list_tenants() or [None])[0]
_orchestrators: dict[str, TurnOrchestrator] = {}


def get_repo() -> Repository:
    return _repo


def get_booking() -> BookingService:
    return _booking


def get_sessions() -> SessionStore:
    return _sessions


def get_messaging() -> MessagingProvider:
    return get_messaging_provider()


def get_orchestrator_for(tenant_id: str) -> TurnOrchestrator:
    """Return the orchestrator for a tenant, creating it lazily per tenant."""
    tenant = _repo.get_tenant(tenant_id)
    if not tenant:
        raise NotFoundError("Tenant not found")
    orchestrator = _orchestrators.get(tenant_id)
    if orchestrator is None:
        orchestrator = TurnOrchestrator(get_llm(), _booking, _repo, _sessions, tenant)
        _orchestrators[tenant_id] = orchestrator
    else:
        # Keep tenant config (agent name, prompts) fresh after admin updates.
        orchestrator.tenant = tenant
    return orchestrator


def get_orchestrator() -> TurnOrchestrator:
    """Default-tenant orchestrator kept for backwards compatibility."""
    if _tenant is None:
        raise RuntimeError("No tenant configured")
    return get_orchestrator_for(_tenant.id)
