"""FastAPI entrypoint — placeholder webhook + WebSocket media stream.

Run locally:  uvicorn src.app.main:app --reload
Expose /ws/call/{call_id} over HTTPS (ngrok / tunnel) for Twilio/Exotel media.
"""
from fastapi import FastAPI, WebSocket, Request
from fastapi.responses import JSONResponse

from .api.routes import router as api_router
from .config import settings
from .core.errors import DomainError
from .core.session import SessionState
from .core.state_machine import State, detect_language, is_emergency, is_handoff_request
from .core.slot_parser import extract_slots
from .providers.factory import get_asr, get_llm, get_messaging, get_telephony, get_tts
from .providers.llm import SYSTEM_PROMPT_PLACEHOLDER

app = FastAPI(title="ClinicAI Voice Agent (scaffold — vendor-agnostic placeholders)")
app.include_router(api_router)


@app.exception_handler(DomainError)
async def domain_error_handler(request: Request, exc: DomainError):
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


# Instantiate whichever providers are selected in .env — no vendor hardcoded here.
telephony = get_telephony()
asr = get_asr()
llm = get_llm()
tts = get_tts()
messaging = get_messaging()


@app.get("/health")
async def health():
    return {"status": "ok", "unset_secrets": settings.missing()}  # names only, never values


@app.post("/webhook/incoming")
async def incoming_call(request: Request):
    """PLACEHOLDER: validate provider signature, map 'to' -> tenant, save call record."""
    form = await request.form()
    call_sid = form.get("CallSid", "placeholder_sid")
    caller_phone = form.get("From", "")
    await telephony.answer(call_sid)
    return {"call_sid": call_sid, "caller_phone": caller_phone, "next": "open_ws_stream"}


@app.websocket("/ws/call/{call_id}")
async def call_stream(websocket: WebSocket, call_id: str):
    """PLACEHOLDER: audio in -> VAD -> ASR -> state machine -> LLM (if needed) -> TTS -> audio out."""
    await websocket.accept()
    session = SessionState(call_id=call_id, tenant_id="t_demo")
    try:
        while True:
            audio = await websocket.receive_bytes()
            # PLACEHOLDER: feed `audio` to VAD/ASR; on end-of-speech get `transcript`
            transcript = "PLACEHOLDER_TRANSCRIPT"  # replace with: await asr.transcribe_stream(...)
            session.turn += 1
            if session.state == State.IDLE:
                session.lang = detect_language(transcript)
                session.state = State.GREETING
            if is_emergency(transcript) or is_handoff_request(transcript):
                session.state = State.HANDOFF
            session.slots.update({k: v for k, v in extract_slots(transcript).items() if v})
            session.add_turn("u", transcript)
            # PLACEHOLDER: Redis persistence via SessionStore
            result = await llm.extract_turn(
                SYSTEM_PROMPT_PLACEHOLDER.replace("{agent_name}", "Sahayika")
                .replace("{clinic_name}", "Clinic").replace("{lang}", session.lang),
                session.compact_context(), transcript,
            )
            session.add_turn("a", result["reply"])
            await websocket.send_json({"reply": result["reply"], "lang": session.lang,
                                       "state": session.state.value})
    except Exception:
        await websocket.close()
