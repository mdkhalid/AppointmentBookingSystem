"""PLACEHOLDER ASR adapter (Deepgram / Google / Exotel STT)."""
from typing import AsyncIterator
from .base import ASRProvider


class DeepgramASRPlaceholder(ASRProvider):
    def __init__(self, api_key: str):
        self.api_key = api_key   # PLACEHOLDER: settings.deepgram_api_key

    async def transcribe_stream(self, audio_chunks: AsyncIterator[bytes], lang: str) -> str:
        # PLACEHOLDER: open streaming connection with language='hi-IN' or 'en-IN'
        # plus grammar hints (doctor names, kal/aaj/baje, times)
        return "PLACEHOLDER_TRANSCRIPT"
