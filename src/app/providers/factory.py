"""Provider factory — change vendors in .env, not in code.

Every key below is a PLACEHOLDER. Add your real adapter class to the registry
when you are ready to go live; the rest of the app never changes.
"""

from ..config import Settings
from ..config import settings as default_settings
from .asr import DeepgramASRPlaceholder, DeepgramStreamingASRAdapter, SarvamAIASRAdapter, SarvamStreamingASRAdapter
from .base import ASRProvider, LLMProvider, MessagingProvider, TelephonyProvider, TTSProvider
from .llm import GenericLLMPlaceholder, OpenAILLMAdapter
from .messaging import MessagingPlaceholder, TwilioMessagingAdapter
from .telephony import (
    ExotelPlaceholder,
    ExotelTelephonyAdapter,
    TwilioPlaceholder,
    TwilioTelephonyAdapter,
)
from .tts import SarvamaiTTSAdapter, SarvamStreamingTTSAdapter, SarvamTTSPlaceholder

# ---- PLACEHOLDER REGISTRIES: extend with your chosen vendors ----
LLM_REGISTRY: dict[str, type] = {
    "placeholder_generic": GenericLLMPlaceholder,
    "openai": OpenAILLMAdapter,
    # "anthropic":     YourAnthropicAdapter,
    # "gemini":        YourGeminiAdapter,
    # "groq":          YourGroqAdapter,
    # "ollama":        YourOllamaAdapter,
    # "azure_openai":  YourAzureAdapter,
}
TELEPHONY_REGISTRY: dict[str, type] = {
    "placeholder_twilio": TwilioPlaceholder,
    "placeholder_exotel": ExotelPlaceholder,
    "twilio": TwilioTelephonyAdapter,
    "exotel": ExotelTelephonyAdapter,
    # "your_provider":  YourTelephonyAdapter,
}
ASR_REGISTRY: dict[str, type] = {
    "placeholder_deepgram": DeepgramASRPlaceholder,
    "sarvam_ai": SarvamAIASRAdapter,
    "deepgram_streaming": DeepgramStreamingASRAdapter,
    "sarvam_streaming_asr": SarvamStreamingASRAdapter,
    # "google": ..., "exotel": ..., "azure": ..., "your_provider": ...
}
TTS_REGISTRY: dict[str, type] = {
    "placeholder_sarvam": SarvamTTSPlaceholder,
    "sarvam_ai": SarvamaiTTSAdapter,
    "sarvam_streaming": SarvamStreamingTTSAdapter,
    "sarvam_streaming_asr": SarvamStreamingASRAdapter,
    # "elevenlabs": ..., "google": ..., "azure": ..., "your_provider": ...
}
MESSAGING_REGISTRY: dict[str, type] = {
    "placeholder_twilio": MessagingPlaceholder,
    "twilio": TwilioMessagingAdapter,
    # "your_provider": ...
}


def _build(registry: dict, name: str, label: str, **kwargs):
    cls = registry.get(name)
    if cls is None:
        raise NotImplementedError(
            f"{label}_PROVIDER='{name}' is not registered. "
            f"Available providers: {list(registry)}. Add your adapter to {label}_REGISTRY."
        )
    return cls(**kwargs)


def get_llm(cfg: Settings | None = None) -> LLMProvider:
    cfg = cfg or default_settings
    return _build(
        LLM_REGISTRY,
        cfg.llm_provider,
        "LLM",
        api_key=cfg.llm_api_key,
        model=cfg.llm_model,
        base_url=cfg.llm_base_url,
        api_format=cfg.llm_api_format,
        max_output_tokens=cfg.llm_max_output_tokens,
    )


def get_telephony(cfg: Settings | None = None) -> TelephonyProvider:
    cfg = cfg or default_settings
    name = cfg.telephony_provider
    if name in {"placeholder_exotel", "exotel"}:
        return _build(
            TELEPHONY_REGISTRY,
            name,
            "TELEPHONY",
            api_key=cfg.exotel_api_key,
            api_token=cfg.exotel_api_token,
            base_url=cfg.exotel_base_url,
            sip_account_id=cfg.exotel_sip_account_id,
        )
    if name == "twilio":
        return _build(
            TELEPHONY_REGISTRY,
            name,
            "TELEPHONY",
            account_sid=cfg.twilio_account_sid,
            auth_token=cfg.twilio_auth_token,
            from_number=cfg.twilio_phone_number,
            base_url=cfg.twilio_base_url,
        )
    return _build(
        TELEPHONY_REGISTRY,
        name,
        "TELEPHONY",
        account_sid=cfg.twilio_account_sid,
        auth_token=cfg.twilio_auth_token,
        from_number=cfg.twilio_phone_number,
    )


def get_asr(cfg: Settings | None = None) -> ASRProvider:
    cfg = cfg or default_settings
    if cfg.asr_provider == "sarvam_ai":
        api_key = cfg.asr_api_key or cfg.sarvam_api_key
    else:
        api_key = cfg.asr_api_key or cfg.deepgram_api_key
    if cfg.asr_provider == "deepgram_streaming":
        return _build(
            ASR_REGISTRY,
            cfg.asr_provider,
            "ASR",
            api_key=api_key,
            model=cfg.asr_model,
            base_url=cfg.asr_ws_base_url or cfg.asr_base_url,
        )
    if cfg.asr_provider == "sarvam_streaming_asr":
        return _build(
            ASR_REGISTRY,
            cfg.asr_provider,
            "ASR",
            api_key=api_key,
            model=cfg.asr_model,
            base_url=cfg.asr_ws_base_url or cfg.asr_base_url,
        )
    return _build(
        ASR_REGISTRY,
        cfg.asr_provider,
        "ASR",
        api_key=api_key,
        model=cfg.asr_model,
        base_url=cfg.asr_base_url,
    )


def get_tts(cfg: Settings | None = None) -> TTSProvider:
    cfg = cfg or default_settings
    kwargs = dict(
        api_key=cfg.tts_api_key or cfg.sarvam_api_key,
        model=cfg.tts_model,
        base_url=cfg.tts_base_url,
        speaker=cfg.tts_speaker,
    )
    if cfg.tts_provider == "sarvam_streaming":
        kwargs["chunk_bytes"] = cfg.tts_stream_chunk_bytes
    return _build(TTS_REGISTRY, cfg.tts_provider, "TTS", **kwargs)


def get_messaging(cfg: Settings | None = None) -> MessagingProvider:
    cfg = cfg or default_settings
    return _build(
        MESSAGING_REGISTRY,
        cfg.messaging_provider,
        "MESSAGING",
        sms_token=cfg.sms_auth_token,
        wa_token=cfg.whatsapp_access_token,
        wa_phone_id=cfg.whatsapp_phone_number_id,
        twilio_waba_sid=cfg.twilio_whatsapp_business_account_sid,
        twilio_wam_sid=cfg.twilio_whatsapp_messaging_service_sid,
        account_sid=cfg.twilio_account_sid,
        auth_token=cfg.twilio_auth_token,
        from_number=cfg.twilio_phone_number,
        wa_from=cfg.twilio_whatsapp_number,
        base_url=cfg.sms_provider_base_url,
    )
