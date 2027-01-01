"""Provider interfaces — swap vendors without touching orchestration code."""

from collections.abc import AsyncIterator
from typing import Protocol


class ProviderError(RuntimeError):
    """Raised when a provider call fails (network, status or invalid response).

    Messages include only status/type information — never API keys, auth
    headers, prompts or transcripts.
    """


class TelephonyProvider(Protocol):
    async def answer(self, call_sid: str, ws_url: str = "") -> dict: ...
    async def start_audio_stream(self, call_sid: str, ws_url: str) -> dict: ...
    async def end_call(self, call_sid: str) -> None: ...
    async def transfer_to_human(self, call_sid: str, target_number: str, summary: str) -> None: ...


class ASRProvider(Protocol):
    async def transcribe_stream(self, audio_chunks: AsyncIterator[bytes], lang: str) -> str: ...


class LLMProvider(Protocol):
    async def extract_turn(
        self, system_prompt: str, compact_state: dict, transcript: str
    ) -> dict: ...
    async def summarize_call(self, compact_state: dict) -> str: ...


class TTSProvider(Protocol):
    async def synthesize(self, text: str, lang: str) -> bytes: ...
    async def synthesize_stream(self, text: str, lang: str) -> AsyncIterator[bytes]: ...


class MessagingProvider(Protocol):
    async def send_sms(self, to: str, text: str, lang: str) -> str: ...
    async def send_whatsapp(self, to: str, text: str, lang: str) -> str: ...
