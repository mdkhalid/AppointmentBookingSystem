"""PLACEHOLDER TTS adapter (Sarvam AI / ElevenLabs / Google TTS)."""
from .base import TTSProvider


class SarvamTTSPlaceholder(TTSProvider):
    def __init__(self, api_key: str):
        self.api_key = api_key   # PLACEHOLDER: settings.sarvam_api_key

    async def synthesize(self, text: str, lang: str) -> bytes:
        # PLACEHOLDER: stream first audio chunk immediately to reduce perceived latency.
        # Choose a native Hindi voice for lang='hi', English voice for lang='en'.
        return b""
