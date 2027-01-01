"""TTS adapters — vendor-specific implementations.

`SarvamTTSPlaceholder` keeps the offline placeholder for local development.
`SarvamaiTTSAdapter` makes real HTTP calls to Sarvam AI Text-to-Speech
(`bulbul` models, base64-encoded WAV audio in the response).
"""

import base64
import binascii
from collections.abc import AsyncIterator

import httpx

from .base import ProviderError, TTSProvider
from .http import client_scope, endpoint

LANG_CODES = {
    "hi": "hi-IN",
    "hi-in": "hi-IN",
    "en": "en-IN",
    "en-in": "en-IN",
}


# ---- Vendor-agnostic placeholder (original) ----
class SarvamTTSPlaceholder(TTSProvider):
    """Placeholder TTS adapter — keep for backward compatibility.

    Use `SarvamaiTTSAdapter` for real Sarvam AI integration instead.
    """

    def __init__(
        self,
        api_key: str,
        model: str = "",
        base_url: str = "",
        speaker: str = "anushka",
        sample_rate: int = 16000,
        language_code: str = "hi-IN",
    ):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
        self.speaker = speaker
        self.sample_rate = sample_rate
        self.language_code = language_code

    async def synthesize(self, text: str, lang: str) -> bytes:
        # PLACEHOLDER: In production, this would call Sarvam AI TTS API
        # with the appropriate voice model for Hindi/English/Hinglish.
        return b""

    async def synthesize_stream(self, text: str, lang: str) -> AsyncIterator[bytes]:
        if False:  # pragma: no cover - makes this an async generator
            yield b""


# ---- Vendor-specific Sarvam AI adapter (real HTTP) ----
class SarvamaiTTSAdapter(TTSProvider):
    """Sarvam AI Text-to-Speech adapter (Bulbul).

    - Native Hindi (Devanagari) voices with natural prosody
    - Hinglish preprocessing support
    - Returns decoded WAV bytes (base64 `audios[0]` from Sarvam's response)
    - Cost-effective for Indian market (₹0.01/character approx)

    .env config:
        TTS_PROVIDER=sarvam_ai
        TTS_BASE_URL=https://api.sarvam.ai/text-to-speech
        TTS_MODEL=bulbul:v2
        TTS_SPEAKER=anushka
        TTS_API_KEY=your_sarvam_key (from .env only)
    """

    DEFAULT_BASE_URL = "https://api.sarvam.ai/text-to-speech"
    DEFAULT_MODEL = "bulbul:v2"

    def __init__(
        self,
        api_key: str,
        model: str = "",
        base_url: str = "",
        speaker: str = "anushka",
        sample_rate: int = 16000,
        language_code: str = "hi-IN",
        timeout_s: float = 30.0,
        client: httpx.AsyncClient | None = None,
    ):
        self.api_key = api_key
        self.model = model or self.DEFAULT_MODEL
        self.base_url = base_url
        self.speaker = speaker or "anushka"
        self.sample_rate = sample_rate
        self.language_code = language_code
        self.timeout_s = timeout_s
        self._client = client

    @property
    def endpoint(self) -> str:
        return endpoint(self.base_url, self.DEFAULT_BASE_URL, "/text-to-speech")

    def _language_code(self, lang: str | None) -> str:
        return LANG_CODES.get((lang or "").strip().lower(), self.language_code)

    async def synthesize(self, text: str, lang: str) -> bytes:
        """Synthesize text to speech via Sarvam AI TTS and return audio bytes."""
        if not text.strip():
            return b""
        if not self.api_key:
            raise ProviderError("SARVAM_API_KEY / TTS_API_KEY is not configured")
        payload = {
            "inputs": [text],
            "target_language_code": self._language_code(lang),
            "speaker": self.speaker,
            "model": self.model,
            "speech_sample_rate": self.sample_rate,
            "enable_preprocessing": True,
        }
        headers = {
            "api-subscription-key": self.api_key,
            "Content-Type": "application/json",
        }
        try:
            async with client_scope(self._client, self.timeout_s) as client:
                response = await client.post(self.endpoint, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Sarvam TTS request failed ({type(exc).__name__})") from None
        if response.status_code >= 400:
            raise ProviderError(f"Sarvam TTS failed: HTTP {response.status_code}")
        content_type = response.headers.get("content-type", "")
        if content_type.startswith("audio/"):
            return response.content
        try:
            data = response.json()
        except ValueError:
            raise ProviderError("Sarvam TTS returned a non-JSON response") from None
        audios = data.get("audios") if isinstance(data, dict) else None
        if not isinstance(audios, list) or not audios or not isinstance(audios[0], str):
            raise ProviderError("Sarvam TTS response is missing audios[0]")
        try:
            return base64.b64decode(audios[0])
        except (ValueError, binascii.Error):
            raise ProviderError("Sarvam TTS returned invalid base64 audio") from None

    async def synthesize_stream(self, text: str, lang: str) -> AsyncIterator[bytes]:
        """Yield synthesis output as it arrives (one chunk for the buffered endpoint)."""
        audio = await self.synthesize(text, lang)
        if audio:
            yield audio

    @staticmethod
    def _hindi_voices() -> dict:
        """Sarvam AI Hindi voice options."""
        return {
            "female": "anushka",
            "male": "abhilash",
        }

    @staticmethod
    def _english_voices() -> dict:
        """Sarvam AI English voice options."""
        return {
            "female": "anushka",
            "male": "abhilash",
        }


# ---- Chunked HTTP streaming TTS (low time-to-first-byte) ----
class SarvamStreamingTTSAdapter(SarvamaiTTSAdapter):
    """Sarvam Bulbul TTS that streams audio bytes as the HTTP response arrives.

    Uses httpx response streaming (iter_bytes) instead of buffering the
    whole WAV before playback, so Twilio Media Streams can play the first audio
    frames while the rest is still being synthesized.
    """

    def __init__(self, chunk_bytes: int = 3200, **kwargs):
        super().__init__(**kwargs)
        self.chunk_bytes = max(320, int(chunk_bytes))

    async def synthesize_stream(self, text: str, lang: str) -> AsyncIterator[bytes]:
        if not text.strip():
            return
        if not self.api_key:
            raise ProviderError("SARVAM_API_KEY / TTS_API_KEY is not configured")
        payload = {
            "inputs": [text],
            "target_language_code": self._language_code(lang),
            "speaker": self.speaker,
            "model": self.model,
            "speech_sample_rate": self.sample_rate,
            "enable_preprocessing": True,
        }
        headers = {"api-subscription-key": self.api_key, "Content-Type": "application/json"}
        try:
            async with client_scope(self._client, self.timeout_s) as client:
                async with client.stream(
                    "POST", self.endpoint, headers=headers, json=payload
                ) as response:
                    if response.status_code >= 400:
                        raise ProviderError(f"Sarvam TTS failed: HTTP {response.status_code}")
                    async for chunk in response.aiter_bytes(self.chunk_bytes):
                        if chunk:
                            yield chunk
        except httpx.HTTPError as exc:
            raise ProviderError(f"Sarvam TTS request failed ({type(exc).__name__})") from None
