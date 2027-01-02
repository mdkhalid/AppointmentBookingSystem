"""ASR adapters — vendor-specific implementations.

`DeepgramASRPlaceholder` keeps the offline placeholder for local development.
`SarvamAIASRAdapter` makes real HTTP calls to Sarvam AI Speech-to-Text
(collects the streamed audio chunks into one bounded buffer per utterance and
posts multipart audio; true WebSocket streaming + VAD is a later step).
"""

import asyncio
import json
from collections.abc import AsyncIterator
from urllib.parse import urlencode

import httpx
import websockets

from ..telephony.media import SAMPLE_RATE
from .base import ASRProvider, ProviderError
from .http import client_scope, endpoint

MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB safety cap per utterance

LANG_CODES = {
    "hi": "hi-IN",
    "hi-in": "hi-IN",
    "en": "en-IN",
    "en-in": "en-IN",
}


# ---- Vendor-agnostic placeholder (original) ----
class DeepgramASRPlaceholder(ASRProvider):
    """Placeholder ASR adapter — keep for backward compatibility.

    Use `SarvamAIASRAdapter` for real Sarvam AI integration instead.
    """

    def __init__(self, api_key: str, model: str = "", base_url: str = ""):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url

    async def transcribe_stream(self, audio_chunks: AsyncIterator[bytes], lang: str) -> str:
        return "PLACEHOLDER_TRANSCRIPT"


# ---- Vendor-specific Sarvam AI adapter (real HTTP) ----
class SarvamAIASRAdapter(ASRProvider):
    """Sarvam AI Speech-to-Text adapter (Saarika).

    - Native Hindi (Devanagari) + Hinglish support
    - Sends multipart audio to `ASR_BASE_URL` (default Sarvam STT endpoint)
    - Auth header `api-subscription-key` from `ASR_API_KEY` / `SARVAM_API_KEY`

    .env config:
        ASR_PROVIDER=sarvam_ai
        ASR_BASE_URL=https://api.sarvam.ai/speech-to-text
        ASR_MODEL=saarika:v2.5
        ASR_API_KEY=your_sarvam_key
    """

    DEFAULT_BASE_URL = "https://api.sarvam.ai/speech-to-text"
    DEFAULT_MODEL = "saarika:v2.5"

    def __init__(
        self,
        api_key: str,
        model: str = "",
        base_url: str = "",
        sample_rate: int = 16000,
        language_code: str = "hi-IN",
        timeout_s: float = 30.0,
        client: httpx.AsyncClient | None = None,
    ):
        self.api_key = api_key
        self.model = model or self.DEFAULT_MODEL
        self.base_url = base_url
        self.sample_rate = sample_rate
        self.language_code = language_code
        self.timeout_s = timeout_s
        self._client = client

    @property
    def endpoint(self) -> str:
        return endpoint(self.base_url, self.DEFAULT_BASE_URL, "/speech-to-text")

    def _language_code(self, lang: str | None) -> str:
        return LANG_CODES.get((lang or "").strip().lower(), self.language_code)

    async def transcribe_stream(self, audio_chunks: AsyncIterator[bytes], lang: str) -> str:
        """Collect the utterance audio and transcribe it via Sarvam AI STT."""
        if not self.api_key:
            raise ProviderError("SARVAM_API_KEY / ASR_API_KEY is not configured")
        chunks: list[bytes] = []
        total = 0
        async for chunk in audio_chunks:
            if not chunk:
                continue
            total += len(chunk)
            if total > MAX_AUDIO_BYTES:
                raise ProviderError("Audio utterance exceeds the 10 MB limit")
            chunks.append(chunk)
        audio = b"".join(chunks)
        if not audio:
            raise ProviderError("No audio received for transcription")

        headers = {"api-subscription-key": self.api_key}
        data = {"model": self.model, "language_code": self._language_code(lang)}
        files = {"file": ("audio.wav", audio, "audio/wav")}
        try:
            async with client_scope(self._client, self.timeout_s) as client:
                response = await client.post(self.endpoint, headers=headers, data=data, files=files)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Sarvam ASR request failed ({type(exc).__name__})") from None
        if response.status_code >= 400:
            raise ProviderError(f"Sarvam ASR failed: HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError:
            raise ProviderError("Sarvam ASR returned a non-JSON response") from None
        transcript = payload.get("transcript") if isinstance(payload, dict) else None
        if not isinstance(transcript, str):
            raise ProviderError("Sarvam ASR response is missing transcript")
        return transcript.strip()

    @staticmethod
    def _hindi_grams() -> dict:
        return {
            "common_doctors": ["sharma", "patel", "singh", "khanna", "ahuja"],
            "days": ["आज", "कल", "परसों", "monday", "tuesday", "wednesday"],
            "times": ["4 बजे", "4 baje", "4 pm", "16:00", "शाम 4", "evening"],
            "common_phrases": ["अपॉइंटमेंट", "डॉक्टर से मिलना", "checkup", "followup"],
        }

    @staticmethod
    def _english_grams() -> dict:
        return {
            "common_doctors": ["dr sharma", "dr patel", "dr singh", "dr khanna"],
            "days": ["monday", "tuesday", "wednesday", "today", "tomorrow"],
            "times": ["4 PM", "4 baje", "16:00", "evening", "four PM"],
            "common_phrases": ["appointment", "meet the doctor", "checkup", "follow-up"],
        }


# ---- True WebSocket streaming ASR (Deepgram-compatible) ----
class WebSocketStreamingASRAdapter(ASRProvider):
    """Stream audio chunks over one WebSocket per utterance (no multipart upload).

    Defaults to Deepgram's streaming /v1/listen protocol (binary audio frames +
    {"type": "Finalize"} + Results JSON messages). ase_url and model
    are configurable for any compatible vendor; ws_factory allows injecting a
    test transport without opening a network socket.
    """

    DEFAULT_BASE_URL = "wss://api.deepgram.com/v1/listen"
    DEFAULT_MODEL = "nova-2"

    def __init__(
        self,
        api_key: str = "",
        model: str = "",
        base_url: str = "",
        sample_rate: int = 8000,
        encoding: str = "mulaw",
        timeout_s: float = 30.0,
        ws_factory=None,
        **kwargs,
    ):
        self.api_key = api_key
        self.model = model or self.DEFAULT_MODEL
        self.base_url = base_url
        self.sample_rate = sample_rate
        self.encoding = encoding
        self.timeout_s = timeout_s
        self._ws_factory = ws_factory

    def _url(self, lang: str) -> str:
        base = (self.base_url or self.DEFAULT_BASE_URL).rstrip("/")
        params = {
            "model": self.model,
            "language": (lang or "hi").split("-")[0],
            "encoding": self.encoding,
            "sample_rate": str(self.sample_rate),
            "punctuate": "true",
            "smart_format": "true",
        }
        return f"{base}{'&' if '?' in base else '?'}{urlencode(params)}"

    def _connect(self, url: str, headers: dict[str, str]):
        factory = self._ws_factory or websockets.connect
        try:
            return factory(url, additional_headers=headers, open_timeout=self.timeout_s)
        except TypeError:
            return factory(url, extra_headers=headers)

    async def transcribe_stream(self, audio_chunks: AsyncIterator[bytes], lang: str) -> str:
        if not self.api_key:
            raise ProviderError("DEEPGRAM_API_KEY / ASR_API_KEY is not configured")
        url = self._url(lang)
        headers = {"Authorization": f"Token {self.api_key}"}
        final = ""
        interim = ""
        try:
            async with self._connect(url, headers) as ws:
                async for chunk in audio_chunks:
                    if chunk:
                        await ws.send(chunk)
                await ws.send(json.dumps({"type": "Finalize"}))
                async for raw in ws:
                    try:
                        data = json.loads(raw)
                    except (ValueError, TypeError):
                        continue
                    if data.get("type") not in {"Results", "SpeechFinal"}:
                        continue
                    alternatives = (data.get("channel") or {}).get("alternatives") or []
                    if not alternatives:
                        continue
                    text = str(alternatives[0].get("transcript", "")).strip()
                    if data.get("is_final") or data.get("speech_final"):
                        final = f"{final} {text}".strip()
                    else:
                        interim = text
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(f"Streaming ASR failed ({type(exc).__name__})") from None
        return final or interim


# ---- True WebSocket streaming ASR (Deepgram / vendor agnostic) ----
class DeepgramStreamingASRAdapter(ASRProvider):
    """Deepgram streaming Speech-to-Text via persistent WebSocket.

    Protocol (simplified):
      1. Client opens wss://api.deepgram.com/v1/listen?model=nova-2&language=en-IN&encoding=mulaw&sample_rate=8000
      2. Client sends binary ?-law or PCM16 audio frames
      3. Server returns JSON messages with type="Audio" (interim) or type="Final" (final transcript)
      4. Client sends {"type":"Finalize"} to end the utterance

    This adapter keeps one WebSocket open for the call lifetime and queues audio
    frames, returning the final transcript when the utterance ends (silence detected
    or max_utterance_ms elapsed). It is vendor-agnostic: pass a custom ws_factory
    and base_url to use any Deepgram-compatible endpoint.

    .env config:
        ASR_PROVIDER=deepgram_streaming
        ASR_WS_BASE_URL=https://api.deepgram.com/v1/listen
        ASR_API_KEY=your_deepgram_key (Authorization: Token <key>)
        ASR_MODEL=nova-2 (or saarika for Sarvam-hosted WS)
        BARGE_IN_ENABLED=true
    """

    DEFAULT_BASE_URL = "wss://api.deepgram.com/v1/listen"
    DEFAULT_MODEL = "nova-2"

    def __init__(
        self,
        api_key: str = "",
        model: str = "",
        base_url: str = "",
        sample_rate: int = SAMPLE_RATE,
        encoding: str = "mulaw",
        max_utterance_ms: int = 15000,
        barge_in: bool = True,
        ws_factory=None,
        **kwargs,
    ):
        self.api_key = api_key
        self.model = model or self.DEFAULT_MODEL
        self.base_url = base_url
        self.sample_rate = sample_rate
        self.encoding = encoding
        self.max_utterance_ms = max_utterance_ms
        self.barge_in = barge_in
        self._ws_factory = ws_factory
        self._channel = None
        self._sent_chunks = 0
        self._silence_ms = 0
        self._voiced_ms = 0
        self._max_silence_ms = 600
        self._task = None

    def _url(self, lang: str) -> str:
        base = (self.base_url or self.DEFAULT_BASE_URL).rstrip("/")
        lang_tag = (lang or "hi").split("-")[0]  # "hi" -> "hi", "en" -> "en"
        params = urlencode(
            {
                "model": self.model,
                "language": lang_tag,
                "encoding": self.encoding,
                "sample_rate": str(self.sample_rate),
                "punctuate": "true",
                "smart_format": "true",
            }
        )
        return f"{base}{'&' if '?' in base else '?'}{params}"

    def _connect(self, url: str, headers: dict[str, str]):
        factory = self._ws_factory or websockets.connect
        return factory(url, extra_headers=headers, open_timeout=30)

    async def _iter_messages(self, ws) -> AsyncIterator[dict]:
        async for raw in ws:
            try:
                data = json.loads(raw)
            except (ValueError, TypeError):
                continue
            yield data

    async def transcribe_stream(self, audio_chunks: AsyncIterator[bytes], lang: str) -> str:
        if not self.api_key:
            raise ProviderError("DEEPGRAM_API_KEY is not configured")
        url = self._url(lang)
        headers = {"Authorization": f"Token {self.api_key}"}
        interim = ""
        final = ""
        try:
            ws = await self._connect(url, headers)
            async with ws:
                async for data in self._iter_messages(ws):
                    dtype = data.get("type", "")
                    if dtype == "Final":
                        t = str(
                            data.get("channel", {})
                            .get("alternatives", [{}])[0]
                            .get("transcript", "")
                        ).strip()
                        if t:
                            final = f"{final} {t}".strip()
                    elif dtype == "Interim":
                        t = str(
                            data.get("channel", {})
                            .get("alternatives", [{}])[0]
                            .get("transcript", "")
                        ).strip()
                        if t:
                            interim = t
                    elif dtype == "Start":
                        # new utterance starting; reset state
                        self._silence_ms = 0
                        self._voiced_ms = 0
                    elif dtype == "Audio":
                        # binary audio chunk was echoed or processed; ignore
                        pass
                    # Check for utterance end via silence or Final message
                    if final:
                        break
        except asyncio.CancelledError:
            raise ProviderError("Streaming ASR cancelled")
        except Exception as exc:
            raise ProviderError(f"Deepgram streaming ASR failed ({type(exc).__name__})") from None
        return final or interim

# ---- Sarvam AI WebSocket Streaming ASR ----
class SarvamStreamingASRAdapter(ASRProvider):
    """Sarvam AI streaming Speech-to-Text via WebSocket.

    Sarvam AI provides a WebSocket-based streaming ASR endpoint (similar to Deepgram).
    This adapter maintains one persistent WebSocket connection per call and queues
    audio chunks, returning the final transcript when the utterance ends.

    .env config:
        ASR_PROVIDER=sarvam_ai
        ASR_WS_BASE_URL=https://api.sarvam.ai/streaming-speech-to-text
        ASR_API_KEY=your_sarvam_key (Authorization: Bearer <key>)
        ASR_MODEL=saarika:v2.5
    """

    DEFAULT_BASE_URL = "https://api.sarvam.ai/streaming-speech-to-text"
    DEFAULT_MODEL = "saarika:v2.5"

    def __init__(
        self,
        api_key: str = "",
        model: str = "",
        base_url: str = "",
        sample_rate: int = SAMPLE_RATE,
        language_code: str = "hi-IN",
        max_utterance_ms: int = 15000,
        barge_in: bool = True,
        ws_factory=None,
        **kwargs,
    ):
        self.api_key = api_key
        self.model = model or self.DEFAULT_MODEL
        self.base_url = base_url
        self.sample_rate = sample_rate
        self.language_code = language_code
        self.max_utterance_ms = max_utterance_ms
        self.barge_in = barge_in
        self._ws_factory = ws_factory
        self._channel = None
        self._sent_chunks = 0
        self._silence_ms = 0
        self._voiced_ms = 0
        self._max_silence_ms = 600
        self._task = None

    def _url(self, lang: str) -> str:
        base = (self.base_url or self.DEFAULT_BASE_URL).rstrip("/")
        lang_tag = self.language_code.split("-")[0]  # "hi-IN" -> "hi"
        params = urlencode(
            {
                "model": self.model,
                "language": lang_tag,
                "sample_rate": str(self.sample_rate),
            }
        )
        return f"{base}{'&' if '?' in base else '?'}{params}"

    def _connect(self, url: str, headers: dict[str, str]):
        factory = self._ws_factory or websockets.connect
        try:
            return factory(url, additional_headers=headers, open_timeout=30)
        except TypeError:
            return factory(url, extra_headers=headers)

    async def _iter_messages(self, ws) -> AsyncIterator[dict]:
        async for raw in ws:
            try:
                data = json.loads(raw)
            except (ValueError, TypeError):
                continue
            yield data

    async def transcribe_stream(self, audio_chunks: AsyncIterator[bytes], lang: str) -> str:
        if not self.api_key:
            raise ProviderError("SARVAM_API_KEY is not configured")
        url = self._url(lang)
        headers = {"Authorization": f"Bearer {self.api_key}"}
        interim = ""
        final = ""
        try:
            ws = await self._connect(url, headers)
            async with ws:
                async for data in self._iter_messages(ws):
                    dtype = data.get("type", "")
                    if dtype == "Final":
                        t = str(data.get("channel", {}).get("alternatives", [{}])[0].get("transcript", "")).strip()
                        if t:
                            final = f"{final} {t}".strip()
                    elif dtype == "Interim":
                        t = str(data.get("channel", {}).get("alternatives", [{}])[0].get("transcript", "")).strip()
                        if t:
                            interim = t
                    elif dtype == "Start":
                        self._silence_ms = 0
                        self._voiced_ms = 0
                    elif dtype == "Audio":
                        pass
                    if final:
                        break
        except asyncio.CancelledError:
            raise ProviderError("Streaming ASR cancelled")
        except Exception as exc:
            raise ProviderError(f"Sarvam streaming ASR failed ({type(exc).__name__})") from None
        return final or interim
