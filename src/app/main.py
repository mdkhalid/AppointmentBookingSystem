"""FastAPI entrypoint — placeholder webhook + WebSocket media stream.

Run locally:  uvicorn src.app.main:app --reload
Expose /ws/call/{call_id} over HTTPS (ngrok / tunnel) for Twilio/Exotel media.
"""

import asyncio
import inspect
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
from .telephony.media import (
    SAMPLE_RATE,
    StreamingAudioEncoder,
    TwilioMediaStream,
    UtteranceSegmenter,
    VADConfig,
    chunk_audio,
)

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


async def _audio_chunks(data: bytes, chunk_bytes: int = 320):
    """Yield 20 ms PCM16 frames to streaming-capable ASR adapters."""
    for i in range(0, len(data), chunk_bytes):
        chunk = data[i : i + chunk_bytes]
        if chunk:
            yield chunk


@app.websocket("/ws/call/{call_id}")
async def call_stream(websocket: WebSocket, call_id: str):
    """Audio in -> ASR -> orchestrator -> TTS (Twilio Media Streams or raw bytes).

    Twilio sends JSON control/media frames with base64 G.711 ?-law; those are
    decoded to PCM16 and segmented by energy-based VAD into utterances. Replies
    are synthesized and streamed back as chunked ?-law media frames followed
    by a mark. Raw binary frames (custom telephony adapters) keep the simpler
    one-frame-per-turn JSON reply protocol.
    When auth is enabled, pass the bearer token as ?token=<jwt>.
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
    stream = TwilioMediaStream(settings.media_encoding)
    segmenter = UtteranceSegmenter(
        VADConfig(
            silence_ms=settings.vad_silence_ms,
            min_utterance_ms=settings.vad_min_utterance_ms,
            max_utterance_ms=settings.vad_max_utterance_ms,
            rms_threshold=settings.vad_rms_threshold,
        )
    )
    stream_sid = ""
    active_call_sid = call_id
    playback_task: asyncio.Task | None = None

    async def _tts_chunks(reply: str, language: str):
        stream_fn = getattr(tts, "synthesize_stream", None)
        # A plain coroutine function is a legacy/protocol stub, not an async generator.
        if stream_fn is not None and not inspect.iscoroutinefunction(stream_fn):
            try:
                async for chunk in stream_fn(reply, language):
                    yield chunk
            except ProviderError:
                logger.warning("Streaming TTS failed for call %s", active_call_sid)
        else:
            try:
                audio = await tts.synthesize(reply, language)
                if audio:
                    yield audio
            except ProviderError:
                logger.warning("TTS failed for call %s", active_call_sid)

    async def _play_reply(reply: str, language: str) -> int:
        encoder = StreamingAudioEncoder(SAMPLE_RATE)
        chunk_size = max(160, settings.tts_stream_chunk_ms * SAMPLE_RATE // 1000)
        total = 0
        async for chunk in _tts_chunks(reply, language):
            total += len(chunk)
            if not stream_sid:
                continue
            mulaw = encoder.feed(chunk)
            for frame in chunk_audio(mulaw, chunk_size):
                await websocket.send_text(TwilioMediaStream.media_message(frame, stream_sid))
        if stream_sid:
            tail = encoder.finish()
            for frame in chunk_audio(tail, chunk_size):
                await websocket.send_text(TwilioMediaStream.media_message(frame, stream_sid))
            await websocket.send_text(TwilioMediaStream.mark_message(stream_sid, "tts_done"))
        return total

    async def process_turn(transcript: str, pcm: bytes | None = None):
        nonlocal lang, playback_task
        if pcm is not None:
            try:
                transcript = await asr.transcribe_stream(_audio_chunks(pcm), lang)
            except ProviderError:
                logger.exception("ASR failed for call %s", active_call_sid)
                await websocket.send_json(
                    {"reply": "", "lang": lang, "state": "FALLBACK", "error": "asr_failed"}
                )
                return
        if not transcript.strip():
            return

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
                await telephony.transfer_to_human(
                    active_call_sid, tenant.fallback_number, result.reply
                )
            except ProviderError:
                logger.warning("Telephony handoff failed for call %s", active_call_sid)
            if stream_sid:
                await websocket.send_text(TwilioMediaStream.clear_message(stream_sid))

        # Stream synthesized audio; a TTS failure must not drop the text reply.
        audio_bytes = 0
        if result.reply:
            playback_task = asyncio.create_task(_play_reply(result.reply, lang))
            try:
                audio_bytes = await playback_task
            except asyncio.CancelledError:
                pass
            finally:
                playback_task = None

        await websocket.send_json(
            {
                "reply": result.reply,
                "lang": lang,
                "state": result.state.value,
                "llm_called": result.llm_called,
                "tokens_used": result.tokens_used,
                "handoff": result.handoff,
                "booking": result.booking,
                "tts_chunks": audio_bytes,
            }
        )

    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                raise WebSocketDisconnect()
            if message.get("bytes") is not None:
                # Raw binary audio: one chunk per turn (custom telephony adapters).
                await process_turn("", message["bytes"])
                continue
            raw_text = message.get("text")
            if not raw_text:
                continue
            event = stream.parse(raw_text)
            kind = event["event"]
            if kind == "start":
                stream_sid = event["stream_sid"]
                active_call_sid = event["call_sid"] or active_call_sid
                from_number = from_number or event.get("from_number", "")
                if (
                    settings.call_recording_enabled
                    and call is not None
                    and call.consent_at is not None
                    and active_call_sid
                ):
                    try:
                        url = await telephony.start_recording(active_call_sid)
                        if url:
                            call.recording_url = url
                            repo.add_call(call)
                    except ProviderError:
                        logger.warning("Recording start failed for call %s", active_call_sid)
            elif kind == "media" and event.get("track", "inbound") == "inbound":
                utterances = segmenter.feed(event.get("pcm", b""))
                if (
                    settings.barge_in_enabled
                    and playback_task is not None
                    and not playback_task.done()
                    and segmenter.voiced
                ):
                    playback_task.cancel()
                    with suppress(asyncio.CancelledError):
                        await playback_task
                    playback_task = None
                    if stream_sid:
                        await websocket.send_text(TwilioMediaStream.clear_message(stream_sid))
                for utterance in utterances:
                    await process_turn("", utterance)
            elif kind == "dtmf" and event.get("digit"):
                await process_turn(event["digit"])
            elif kind == "stop":
                break
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("WebSocket call stream failed for %s", call_id)
        await websocket.close()
    finally:
        pending = segmenter.flush()
        if pending and stream_sid:
            with suppress(Exception):
                await process_turn("", pending)
        if call is not None and not call.outcome:
            call.outcome = "completed"
            repo.add_call(call)
        with suppress(Exception):
            await websocket.close()
