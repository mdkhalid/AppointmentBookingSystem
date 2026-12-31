"""In-process reminder scheduler.

When `REMINDER_SCHEDULER_ENABLED=true`, the FastAPI lifespan starts an asyncio
loop that sweeps every active tenant every `REMINDER_INTERVAL_MINUTES` and
sends due appointment reminders (deduped in `reminders.send_appointment_reminder`).

An external cron calling `POST /v1/tenants/{tenant_id}/reminders/run` with an
admin/platform token works too — both paths call the same sweep function.
"""

import asyncio
import logging

from .api.deps import get_repo
from .core.repository import Repository
from .reminders import check_and_send_reminders

logger = logging.getLogger(__name__)


async def run_reminder_sweep(repo: Repository | None = None) -> dict:
    """Send due reminders for every active tenant once."""
    repo = repo or get_repo()
    totals = {"tenants": 0, "reminders_sent": 0, "confirmations_requested": 0, "errors": 0}
    for tenant in repo.list_tenants():
        if not getattr(tenant, "active", True):
            continue
        totals["tenants"] += 1
        try:
            result = await check_and_send_reminders(tenant.id, repo)
        except Exception:
            logger.exception("Reminder sweep failed for tenant %s", tenant.id)
            totals["errors"] += 1
            continue
        totals["reminders_sent"] += int(result.get("reminders_sent", 0))
        totals["confirmations_requested"] += int(result.get("confirmations_requested", 0))
    return totals


async def reminder_scheduler_loop(interval_s: float, repo: Repository | None = None) -> None:
    """Run reminder sweeps forever until cancelled."""
    while True:
        try:
            result = await run_reminder_sweep(repo)
            if result["reminders_sent"]:
                logger.info(
                    "Reminder sweep: sent %s reminder(s) across %s tenant(s)",
                    result["reminders_sent"],
                    result["tenants"],
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Reminder scheduler sweep failed")
        await asyncio.sleep(max(interval_s, 1.0))
