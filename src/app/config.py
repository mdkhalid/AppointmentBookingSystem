"""Runtime configuration.

PLACEHOLDER VALUES ONLY — copy .env.example to .env locally and fill in real keys.
`.env` is gitignored; never hardcode tokens or vendor choices here.
"""

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

# Load `.env` from the working directory without overriding real environment vars.
load_dotenv()


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    return int(raw) if raw else default


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    # ---- Provider selection (swap any vendor via .env, no code changes) ----
    telephony_provider: str = field(
        default_factory=lambda: _env("TELEPHONY_PROVIDER", "placeholder_twilio")
    )
    asr_provider: str = field(default_factory=lambda: _env("ASR_PROVIDER", "placeholder_deepgram"))
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "placeholder_generic"))
    tts_provider: str = field(default_factory=lambda: _env("TTS_PROVIDER", "placeholder_sarvam"))
    messaging_provider: str = field(
        default_factory=lambda: _env("MESSAGING_PROVIDER", "placeholder_twilio")
    )

    # ---- Generic LLM (works for any vendor you choose) ----
    llm_api_format: str = field(default_factory=lambda: _env("LLM_API_FORMAT", "openai_compatible"))
    llm_base_url: str = field(default_factory=lambda: _env("LLM_BASE_URL"))
    llm_api_key: str = field(default_factory=lambda: _env("LLM_API_KEY"))
    llm_model: str = field(default_factory=lambda: _env("LLM_MODEL"))
    llm_fallback_model: str = field(default_factory=lambda: _env("LLM_FALLBACK_MODEL"))
    llm_max_output_tokens: int = field(
        default_factory=lambda: _int_env("LLM_MAX_OUTPUT_TOKENS", 160)
    )

    # ---- Telephony (vendor-specific placeholders) ----
    twilio_account_sid: str = field(default_factory=lambda: _env("TWILIO_ACCOUNT_SID"))
    twilio_auth_token: str = field(default_factory=lambda: _env("TWILIO_AUTH_TOKEN"))
    twilio_phone_number: str = field(default_factory=lambda: _env("TWILIO_PHONE_NUMBER"))
    twilio_whatsapp_number: str = field(default_factory=lambda: _env("TWILIO_WHATSAPP_NUMBER"))
    twilio_base_url: str = field(default_factory=lambda: _env("TWILIO_BASE_URL"))
    exotel_api_key: str = field(default_factory=lambda: _env("EXOTEL_API_KEY"))
    exotel_api_token: str = field(default_factory=lambda: _env("EXOTEL_API_TOKEN"))
    exotel_sip_account_id: str = field(default_factory=lambda: _env("EXOTEL_SIP_ACCOUNT_ID"))

    # ---- Speech-to-Text ----
    asr_api_format: str = field(
        default_factory=lambda: _env("ASR_API_FORMAT", "placeholder_deepgram")
    )
    asr_base_url: str = field(default_factory=lambda: _env("ASR_BASE_URL"))
    asr_model: str = field(default_factory=lambda: _env("ASR_MODEL"))
    asr_api_key: str = field(default_factory=lambda: _env("ASR_API_KEY"))
    deepgram_api_key: str = field(default_factory=lambda: _env("DEEPGRAM_API_KEY"))
    google_stt_api_key: str = field(default_factory=lambda: _env("GOOGLE_STT_API_KEY"))

    # ---- Text-to-Speech ----
    tts_api_format: str = field(
        default_factory=lambda: _env("TTS_API_FORMAT", "placeholder_sarvam")
    )
    tts_base_url: str = field(default_factory=lambda: _env("TTS_BASE_URL"))
    tts_model: str = field(default_factory=lambda: _env("TTS_MODEL", "bulbul:v2"))
    tts_speaker: str = field(default_factory=lambda: _env("TTS_SPEAKER", "anushka"))
    tts_api_key: str = field(default_factory=lambda: _env("TTS_API_KEY"))
    sarvam_api_key: str = field(default_factory=lambda: _env("SARVAM_API_KEY"))
    elevenlabs_api_key: str = field(default_factory=lambda: _env("ELEVENLABS_API_KEY"))
    google_tts_api_key: str = field(default_factory=lambda: _env("GOOGLE_TTS_API_KEY"))
    azure_speech_key: str = field(default_factory=lambda: _env("AZURE_SPEECH_KEY"))
    azure_speech_region: str = field(default_factory=lambda: _env("AZURE_SPEECH_REGION"))

    # ---- Messaging ----
    sms_auth_token: str = field(default_factory=lambda: _env("SMS_AUTH_TOKEN"))
    sms_provider_base_url: str = field(default_factory=lambda: _env("SMS_PROVIDER_BASE_URL"))
    whatsapp_access_token: str = field(default_factory=lambda: _env("WHATSAPP_ACCESS_TOKEN"))
    whatsapp_phone_number_id: str = field(default_factory=lambda: _env("WHATSAPP_PHONE_NUMBER_ID"))
    twilio_whatsapp_business_account_sid: str = field(
        default_factory=lambda: _env("TWILIO_WHATSAPP_BUSINESS_ACCOUNT_SID")
    )
    twilio_whatsapp_messaging_service_sid: str = field(
        default_factory=lambda: _env("TWILIO_WHATSAPP_MESSAGING_SERVICE_SID")
    )

    # ---- Data ----
    repository_backend: str = field(
        default_factory=lambda: _env("REPOSITORY_BACKEND", "memory")
    )  # memory | postgres
    session_backend: str = field(
        default_factory=lambda: _env("SESSION_BACKEND", "memory")
    )  # memory | redis
    database_url: str = field(
        default_factory=lambda: _env(
            "DATABASE_URL", "postgres://user:password@localhost:5432/clinica"
        )
    )
    redis_url: str = field(default_factory=lambda: _env("REDIS_URL", "redis://localhost:6379/0"))

    # ---- Reminder scheduler (in-process; optional cron alternative) ----
    reminder_scheduler_enabled: bool = field(
        default_factory=lambda: _bool_env("REMINDER_SCHEDULER_ENABLED", False)
    )
    reminder_interval_minutes: int = field(
        default_factory=lambda: _int_env("REMINDER_INTERVAL_MINUTES", 5)
    )

    # ---- Webhook / security / public URL ----
    app_env: str = field(default_factory=lambda: _env("APP_ENV", "development"))
    webhook_signing_secret: str = field(default_factory=lambda: _env("WEBHOOK_SIGNING_SECRET"))
    public_base_url: str = field(
        default_factory=lambda: _env("PUBLIC_BASE_URL", "https://example.invalid")
    )
    admin_api_token: str = field(default_factory=lambda: _env("ADMIN_API_TOKEN"))
    jwt_secret: str = field(default_factory=lambda: _env("JWT_SECRET"))
    portal_base_url: str = field(
        default_factory=lambda: (
            _env("PORTAL_BASE_URL") or _env("PUBLIC_BASE_URL", "https://example.invalid")
        )
    )
    portal_link_ttl_minutes: int = field(
        default_factory=lambda: _int_env("PORTAL_LINK_TTL_MINUTES", 15)
    )

    # ---- Media Streams / VAD / streaming playback / recordings ----
    media_encoding: str = field(default_factory=lambda: _env("MEDIA_ENCODING", "mulaw"))
    vad_silence_ms: int = field(default_factory=lambda: _int_env("VAD_SILENCE_MS", 600))
    vad_min_utterance_ms: int = field(default_factory=lambda: _int_env("VAD_MIN_UTTERANCE_MS", 250))
    vad_max_utterance_ms: int = field(
        default_factory=lambda: _int_env("VAD_MAX_UTTERANCE_MS", 15000)
    )
    vad_rms_threshold: int = field(default_factory=lambda: _int_env("VAD_RMS_THRESHOLD", 250))
    tts_stream_chunk_ms: int = field(default_factory=lambda: _int_env("TTS_STREAM_CHUNK_MS", 100))
    call_recording_enabled: bool = field(
        default_factory=lambda: _bool_env("CALL_RECORDING_ENABLED", False)
    )
    exotel_base_url: str = field(default_factory=lambda: _env("EXOTEL_BASE_URL"))
    asr_ws_base_url: str = field(default_factory=lambda: _env("ASR_WS_BASE_URL"))
    tts_stream_chunk_bytes: int = field(
        default_factory=lambda: _int_env("TTS_STREAM_CHUNK_BYTES", 3200)
    )
    barge_in_enabled: bool = field(default_factory=lambda: _bool_env("BARGE_IN_ENABLED", True))

    @property
    def portal_signing_secret(self) -> str:
        """Portal links reuse the configured JWT or webhook secret (never a hardcoded key)."""
        return self.jwt_secret or self.webhook_signing_secret

    @property
    def auth_configured(self) -> bool:
        return bool(self.admin_api_token or self.jwt_secret)

    @property
    def production(self) -> bool:
        return self.app_env.strip().lower() in {"prod", "production"}

    @property
    def auth_required(self) -> bool:
        """Production always requires auth; local dev enforces it once configured."""
        return self.production or self.auth_configured

    def missing(self) -> list[str]:
        """Return unset secret FIELD NAMES (never values) for startup checks."""
        sensitive = [
            "llm_api_key",
            "twilio_auth_token",
            "exotel_api_token",
            "asr_api_key",
            "deepgram_api_key",
            "tts_api_key",
            "sarvam_api_key",
            "elevenlabs_api_key",
            "google_tts_api_key",
            "azure_speech_key",
            "sms_auth_token",
            "whatsapp_access_token",
            "webhook_signing_secret",
            "admin_api_token",
            "jwt_secret",
        ]
        return [k for k in sensitive if not getattr(self, k)]


settings = Settings()
