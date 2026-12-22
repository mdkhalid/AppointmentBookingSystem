"""Runtime configuration.

PLACEHOLDER VALUES ONLY — copy .env.example to .env locally and fill in real keys.
.env is gitignored; never hardcode tokens or vendor choices here.
"""
import os
from dataclasses import dataclass


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


@dataclass
class Settings:
    # ---- Provider selection (swap any vendor via .env, no code changes) ----
    telephony_provider: str = _env("TELEPHONY_PROVIDER", "placeholder_twilio")
    asr_provider: str = _env("ASR_PROVIDER", "placeholder_deepgram")
    llm_provider: str = _env("LLM_PROVIDER", "placeholder_generic")
    tts_provider: str = _env("TTS_PROVIDER", "placeholder_sarvam")
    messaging_provider: str = _env("MESSAGING_PROVIDER", "placeholder_twilio")

    # ---- Generic LLM (works for any vendor you choose) ----
    llm_api_format: str = _env("LLM_API_FORMAT", "openai_compatible")
    llm_base_url: str = _env("LLM_BASE_URL")
    llm_api_key: str = _env("LLM_API_KEY")
    llm_model: str = _env("LLM_MODEL")
    llm_fallback_model: str = _env("LLM_FALLBACK_MODEL")
    llm_max_output_tokens: int = int(_env("LLM_MAX_OUTPUT_TOKENS", "160"))

    # ---- Telephony (vendor-specific placeholders) ----
    twilio_account_sid: str = _env("TWILIO_ACCOUNT_SID")
    twilio_auth_token: str = _env("TWILIO_AUTH_TOKEN")
    twilio_phone_number: str = _env("TWILIO_PHONE_NUMBER")
    exotel_api_key: str = _env("EXOTEL_API_KEY")
    exotel_api_token: str = _env("EXOTEL_API_TOKEN")

    # ---- Speech ----
    deepgram_api_key: str = _env("DEEPGRAM_API_KEY")
    google_stt_api_key: str = _env("GOOGLE_STT_API_KEY")
    sarvam_api_key: str = _env("SARVAM_API_KEY")
    elevenlabs_api_key: str = _env("ELEVENLABS_API_KEY")
    google_tts_api_key: str = _env("GOOGLE_TTS_API_KEY")
    azure_speech_key: str = _env("AZURE_SPEECH_KEY")
    azure_speech_region: str = _env("AZURE_SPEECH_REGION")

    # ---- Messaging ----
    sms_auth_token: str = _env("SMS_AUTH_TOKEN")
    sms_provider_base_url: str = _env("SMS_PROVIDER_BASE_URL")
    whatsapp_access_token: str = _env("WHATSAPP_ACCESS_TOKEN")
    whatsapp_phone_number_id: str = _env("WHATSAPP_PHONE_NUMBER_ID")

    # ---- Data ----
    repository_backend: str = _env("REPOSITORY_BACKEND", "memory")  # memory | postgres
    session_backend: str = _env("SESSION_BACKEND", "memory")        # memory | redis
    database_url: str = _env("DATABASE_URL", "postgres://user:password@localhost:5432/clinica")
    redis_url: str = _env("REDIS_URL", "redis://localhost:6379/0")

    # ---- Webhook / public URL ----
    webhook_signing_secret: str = _env("WEBHOOK_SIGNING_SECRET")
    public_base_url: str = _env("PUBLIC_BASE_URL", "https://example.invalid")

    def missing(self) -> list[str]:
        """Return unset secret FIELD NAMES (never values) for startup checks."""
        sensitive = [
            "llm_api_key", "twilio_auth_token", "exotel_api_token",
            "deepgram_api_key", "sarvam_api_key", "elevenlabs_api_key",
            "google_tts_api_key", "azure_speech_key", "sms_auth_token",
            "whatsapp_access_token", "webhook_signing_secret",
        ]
        return [k for k in sensitive if not getattr(self, k)]


settings = Settings()
