"""FastAPI entrypoint — placeholder webhook + WebSocket media stream.

Run locally:  uvicorn src.app.main:app --reload
Expose /ws/call/{call_id} over HTTPS (ngrok / tunnel) for Twilio/Exotel media.
"""

import logging
from datetime import UTC, datetime

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse

from .api.auth import authenticate_ws_token
from .api.deps import get_repo
from .api.routes import router as api_router
from .config import settings
from .core.errors import DomainError
from .core.models import CallRecord
from .core.security import verify_hmac_signature
from .core.session import SessionState
from .core.slot_parser import extract_slots
from .core.state_machine import State, detect_language, is_emergency, is_handoff_request
from .providers.factory import get_asr, get_llm, get_messaging, get_telephony, get_tts
from .providers.llm import SYSTEM_PROMPT_PLACEHOLDER

logger = logging.getLogger(__name__)

app = FastAPI(title="ClinicAI Voice Agent (scaffold — vendor-agnostic placeholders)")
app.include_router(api_router)


@app.exception_handler(DomainError)
async def domain_error_handler(request: Request, exc: DomainError):
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


repo = get_repo()

# Instantiate whichever providers are selected in .env — no vendor hardcoded here.
telephony = get_telephony()
asr = get_asr()
llm = get_llm()
tts = get_tts()
messaging = get_messaging()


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
    await telephony.answer(call_sid)
    return {
        "call_sid": call_sid,
        "tenant_id": tenant.id,
        "caller_phone": caller_phone,
        "signature_verified": verified,
        "ws_url": f"{settings.public_base_url}/ws/call/{call_sid}",
    }


async def _single_chunk(data: bytes):
    yield data


@app.websocket("/ws/call/{call_id}")
async def call_stream(websocket: WebSocket, call_id: str):
    """Audio in -> VAD -> ASR -> state machine -> LLM (if needed) -> TTS -> audio out.

    Vendor-agnostic: swap ASR/TTS adapters via .env; the rest of the pipeline
    (orchestrator, session store, HMAC webhook) requires no code changes.
    When auth is enabled, pass the bearer token as `?token=<jwt>`.
    """
    principal = authenticate_ws_token(websocket.query_params.get("token"))
    if principal is None:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    session = SessionState(call_id=call_id, tenant_id=principal.tenant_id or "t_demo")
    asr = get_asr()
    tts = get_tts()
    try:
        while True:
            audio = await websocket.receive_bytes()

            # Feed audio chunks to the vendor-agnostic ASR adapter.
            # The placeholder adapter returns PLACEHOLDER_TRANSCRIPT;
            # a real adapter (Sarvam AI, Deepgram, etc.) would stream the chunks
            # and return the final recognized transcript.
            transcript = await asr.transcribe_stream(_single_chunk(audio), session.lang)
            session.turn += 1
            if session.state == State.IDLE:
                session.lang = detect_language(transcript)
                session.state = State.GREETING
            if is_emergency(transcript) or is_handoff_request(transcript):
                session.state = State.HANDOFF
            session.slots.update({k: v for k, v in extract_slots(transcript).items() if v})
            session.add_turn("u", transcript)
            # Persist session via Redis/memory store
            result = await llm.extract_turn(
                SYSTEM_PROMPT_PLACEHOLDER.replace("{agent_name}", "Sahayika")
                .replace("{clinic_name}", "Clinic")
                .replace("{lang}", session.lang),
                session.compact_context(),
                transcript,
            )
            session.add_turn("a", result["reply"])
            # Synthesize TTS response if the reply is not empty
            if result.get("reply"):
                audio_bytes = await tts.synthesize(result["reply"], session.lang)
            else:
                audio_bytes = b""
            await websocket.send_json(
                {
                    "reply": result["reply"],
                    "lang": session.lang,
                    "state": session.state.value,
                    "tts_chunks": len(audio_bytes),
                }
            )
    except Exception:
        logger.exception("WebSocket call stream failed for %s", call_id)
        await websocket.close()
