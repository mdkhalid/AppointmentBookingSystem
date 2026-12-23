"""ASR adapters — vendor-specific implementations.

Placeholders (DeepgramASRPlaceholder) remain for backward compatibility.
Vendor-specific adapters (SarvamAIASRAdapter) are the new implementations.
"""

import asyncio
from collections.abc import AsyncIterator

from .base import ASRProvider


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


# ---- Vendor-specific Sarvam AI adapter ----
class SarvamAIASRAdapter(ASRProvider):
    """Sarvam AI streaming STT adapter.

    Features:
    - Native Hindi (Devanagari) + Hinglish support
    - Low-latency streaming with first-chunk priority
    - Cost-effective for Indian market
    - Grammar hints for doctor names, timestamps, common slots

    PLACEHOLDER: `transcribe_stream` does not call the network yet.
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

    async def transcribe_stream(self, audio_chunks: AsyncIterator[bytes], lang: str) -> str:
        """Transcribe streaming audio chunks using Sarvam AI."""
        await asyncio.sleep(0)
        return "PLACEHOLDER_SARVAM_TRANSCRIPT"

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
