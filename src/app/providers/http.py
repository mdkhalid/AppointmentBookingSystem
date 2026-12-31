"""Shared HTTP helpers for real provider adapters (httpx-based, async)."""

from contextlib import asynccontextmanager

import httpx


@asynccontextmanager
async def client_scope(client: httpx.AsyncClient | None, timeout_s: float = 20.0):
    """Reuse an injected client (tests/sharing) or create a short-lived one."""
    if client is not None:
        yield client
        return
    async with httpx.AsyncClient(timeout=timeout_s) as owned:
        yield owned


def endpoint(base_url: str, default: str, path: str) -> str:
    """Resolve an endpoint from a base URL (root or full endpoint), with default."""
    base = (base_url or "").strip().rstrip("/")
    if not base:
        return default
    if base.endswith(path):
        return base
    return f"{base}{path}"
