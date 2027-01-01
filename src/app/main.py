"""FastAPI entrypoint — placeholder webhook + WebSocket media stream.

Run locally:  uvicorn src.app.main:app --reload
Expose /ws/call/{call_id} over HTTPS (ngrok / tunnel) for Twilio/Exotel media.
"""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse, Response
from starlette.websockets import WebSocketDisconnect

from .api.auth import authenticate_ws_token
from .api.deps import get_orchestrator_for, get_repo
from .api.portal import router as portal_router
from .api.routes import router as api_router
from .config import settings
from .core.errors import DomainError, NotFoundError
from .core.models import CallRecord
from .core.security import create_access_token, verify_hmac_signature
from .providers.base import ProviderError
from .providers.factory import get_asr, get_telephony, get_tts
from .scheduler import reminder_scheduler_loop

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task: asyncio.Task | None = None
    if settings.reminder_scheduler_enabled:
        task = asyncio.create_task(reminder_scheduler_loop(settings.reminder_interval_minutes * 60))
        logger.info("Reminder scheduler started (every %s min)", settings.reminder_interval_minutes)
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(
    title="ClinicAI Voice Agent",
    lifespan=lifespan,
)
app.include_router(api_router)
app.include_router(portal_router)


@app.exception_handler(DomainError)
async def domain_error_handler(request: Request, exc: DomainError):
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


repo = get_repo()

# Instantiate whichever providers are selected in .env — no vendor hardcoded here.
telephony = get_telephony()


def _ws_base_url() -> str:
    base = settings.public_base_url.rstrip("/")
    if base.startswith("https://"):
        return "wss://" + base[len("https://") :]
    if base.startswith("http://"):
        return "ws://" + base[len("http://") :]
    return base


def _stream_url(call_id: str, tenant_id: str) -> str:
    """Build the media WebSocket URL; append a short-lived token when JWT auth is on."""
    url = f"{_ws_base_url()}/ws/call/{call_id}"
    if settings.jwt_secret:
        token = create_access_token(
            subject=f"telephony:{call_id}",
            tenant_id=tenant_id,
            role="agent",
            secret=settings.jwt_secret,
            ttl_s=900,
        )
        url = f"{url}?token={token}"
    return url


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "auth_required": settings.auth_required,
        "unset_secrets": settings.missing(),  # names only, never values
    }


@app.post("/webhook/incoming")
async def incoming_call(request: Request):
    """Verify HMAC signature, map 'To' -> tenant, create call record, answer."""
    raw = await request.body()
    signature = request.headers.get("X-Signature") or request.headers.get("X-Twilio-Signature", "")
    verified = False
    if settings.webhook_signing_secret:
        if not verify_hmac_signature(raw, signature, settings.webhook_signing_secret):
            raise HTTPException(401, "Invalid webhook signature")
        verified = True

    form = await request.form()
    call_sid = form.get("CallSid") or f"ca_{datetime.now(UTC).timestamp():.0f}"
    caller_phone = form.get("From", "")
    to_number = form.get("To", "")
    tenant = repo.get_tenant_by_number(to_number) if to_number else None
    if not tenant:
        raise HTTPException(404, "Unknown clinic number")

    patient = repo.get_or_create_patient(tenant.id, caller_phone) if caller_phone else None
    repo.add_call(
        CallRecord(
            id=call_sid,
            tenant_id=tenant.id,
            direction="inbound",
            from_number=caller_phone,
            patient_id=patient.id if patient else None,
            language="hi",
        )
    )
    ws_url = _stream_url(call_sid, tenant.id)
    answer = await telephony.answer(call_sid, ws_url)
    if answer.get("content_type") == "application/xml":
        return Response(content=answer["body"], media_type="application/xml")
    return {
        "call_sid": call_sid,
        "tenant_id": tenant.id,
        "caller_phone": caller_phone,
        "signature_verified": verified,
        "ws_url": ws_url,
    }


async def _single_chunk(data: bytes):
    yield data


@app.websocket("/ws/call/{call_id}")
async def call_stream(websocket: WebSocket, call_id: str):
    """Audio in -> ASR -> orchestrator (booking/state/LLM if needed) -> TTS.

    Vendor-agnostic: swap ASR/TTS adapters via .env; the rest of the pipeline
    (orchestrator, session store, HMAC webhook) requires no code changes.
    When auth is enabled, pass the bearer token as `?token=<jwt>`.
    """
    principal = authenticate_ws_token(websocket.query_params.get("token"))
    if principal is None:
        await websocket.close(code=1008)
        return
    call = repo.get_call(call_id)
    if call and not principal.cross_tenant and call.tenant_id != principal.tenant_id:
        await websocket.close(code=1008)
        return
    tenant_id = call.tenant_id if call else (principal.tenant_id or "t_demo")
    try:
        orchestrator = get_orchestrator_for(tenant_id)
    except NotFoundError:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    asr = get_asr()
    tts = get_tts()
    tenant = orchestrator.tenant
    from_number = call.from_number if call else ""
    lang = call.language if call else "hi"
    try:
        while True:
            audio = await websocket.receive_bytes()

            # Utterance audio -> ASR transcript.
            try:
                transcript = await asr.transcribe_stream(_single_chunk(audio), lang)
            except ProviderError:
                logger.exception("ASR failed for call %s", call_id)
                await websocket.send_json(
                    {"reply": "", "lang": lang, "state": "FALLBACK", "error": "asr_failed"}
                )
                continue

            result = await orchestrator.handle(call_id, transcript, from_number)
            lang = result.lang

            # Keep the call record in sync with the conversation outcome.
            if call is not None:
                call.turns = (call.turns or 0) + 1
                call.language = lang
                if result.booking:
                    call.outcome = "booked"
                elif result.handoff:
                    call.outcome = "handoff"
                call.intent = call.intent or result.record.get("intent", "")
                repo.add_call(call)

            if result.handoff and tenant.fallback_number:
                try:
                    await telephony.transfer_to_human(call_id, tenant.fallback_number, result.reply)
                except ProviderError:
                    logger.warning("Telephony handoff failed for call %s", call_id)

            # Synthesize the reply; a TTS failure must not drop the text reply.
            audio_bytes = b""
            if result.reply:
                try:
                    audio_bytes = await tts.synthesize(result.reply, lang)
                except ProviderError:
                    logger.warning("TTS failed for call %s", call_id)

            await websocket.send_json(
                {
                    "reply": result.reply,
                    "lang": lang,
                    "state": result.state.value,
                    "llm_called": result.llm_called,
                    "tokens_used": result.tokens_used,
                    "handoff": result.handoff,
                    "booking": result.booking,
                    "tts_chunks": len(audio_bytes),
                }
            )
    except WebSocketDisconnect:
        if call is not None and not call.outcome:
            call.outcome = "completed"
            repo.add_call(call)
    except Exception:
        logger.exception("WebSocket call stream failed for %s", call_id)
        await websocket.close()
