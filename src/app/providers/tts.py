"""TTS adapters — vendor-specific implementations.

Placeholders (SarvamTTSPlaceholder) remain for backward compatibility.
Vendor-specific adapters (SarvamaiTTSAdapter) are the new implementations.
"""

import asyncio

from .base import TTSProvider


# ---- Vendor-agnostic placeholder (original) ----
class SarvamTTSPlaceholder(TTSProvider):
    """Placeholder TTS adapter — keep for backward compatibility.

    Use `SarvamaiTTSAdapter` for real Sarvam AI integration instead.
    """

    def __init__(self, api_key: str, model: str = "", base_url: str = ""):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url

    async def synthesize(self, text: str, lang: str) -> bytes:
        # PLACEHOLDER: In production, this would call Sarvam AI TTS API
        # with the appropriate voice model for Hindi/English/Hinglish.
        return b""


# ---- Vendor-specific Sarvam AI adapter ----
class SarvamaiTTSAdapter(TTSProvider):
    """Sarvam AI TTS adapter (placeholder — no network call yet).

    Features:
    - Native Hindi (Devanagari) voices with natural prosody
    - Hinglish transliteration support
    - Low-latency streaming with first-chunk priority
    - Cost-effective for Indian market (₹0.01/character approx)
    - Optimized for clinic voice interactions

    .env config:
        TTS_PROVIDER=sarvam_ai
        TTS_API_FORMAT=sarvam_ai
        TTS_BASE_URL=https://api.sarvam.ai/text-to-speech
        TTS_MODEL=sarvam-hindi
        TTS_API_KEY=your_sarvam_key (from .env only)
    """

    def __init__(
        self,
        api_key: str,
        model: str = "sarvam-hindi",
        base_url: str = "",
        sample_rate: int = 16000,
        language_code: str = "hi-IN",
    ):
        self.api_key = api_key
        self.model = model or "sarvam-hindi"
        self.base_url = base_url
        self.sample_rate = sample_rate
        self.language_code = language_code

    async def synthesize(self, text: str, lang: str) -> bytes:
        """Synthesize text to speech using Sarvam AI.

        PLACEHOLDER: In production, this would:
        1. Call Sarvam AI TTS API with text, model=self.model, language=self.language_code
        2. Return audio bytes (MP3 or WAV format)
        3. Support streaming for reduced perceived latency
        """
        await asyncio.sleep(0)
        return b"PLACEHOLDER_SARVAM_TTS_AUDIO"

    @staticmethod
    def _hindi_voices() -> dict:
        """Sarvam AI Hindi voice options."""
        return {
            "female": "hima1",  # Hindi: "hima" means snow, common female voice
            "male": "vibhu1",  # Hindi: "vibhu" means splendid
        }

    @staticmethod
    def _english_voices() -> dict:
        """Sarvam AI English voice options."""
        return {
            "female": "en_female_1",
            "male": "en_male_1",
        }
