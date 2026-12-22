"""Provider factory — change vendors in .env, not in code.

Every key below is a PLACEHOLDER. Add your real adapter class to the registry
when you are ready to go live; the rest of the app never changes.
"""
from ..config import Settings, settings as default_settings
from .base import ASRProvider, LLMProvider, MessagingProvider, TTSProvider, TelephonyProvider
from .asr import DeepgramASRPlaceholder
from .llm import GenericLLMPlaceholder
from .messaging import MessagingPlaceholder
from .telephony import ExotelPlaceholder, TwilioPlaceholder
from .tts import SarvamTTSPlaceholder

# ---- PLACEHOLDER REGISTRIES: extend with your chosen vendors ----
LLM_REGISTRY: dict[str, type] = {
    "placeholder_generic": GenericLLMPlaceholder,
    # "openai":        YourOpenAIAdapter,
    # "anthropic":     YourAnthropicAdapter,
    # "gemini":        YourGeminiAdapter,
    # "groq":          YourGroqAdapter,
    # "ollama":        YourOllamaAdapter,
    # "azure_openai":  YourAzureAdapter,
}
TELEPHONY_REGISTRY: dict[str, type] = {
    "placeholder_twilio": TwilioPlaceholder,
    "placeholder_exotel": ExotelPlaceholder,
    # "your_provider":  YourTelephonyAdapter,
}
ASR_REGISTRY: dict[str, type] = {
    "placeholder_deepgram": DeepgramASRPlaceholder,
    # "google": ..., "exotel": ..., "azure": ..., "your_provider": ...
}
TTS_REGISTRY: dict[str, type] = {
    "placeholder_sarvam": SarvamTTSPlaceholder,
    # "elevenlabs": ..., "google": ..., "azure": ..., "your_provider": ...
}
MESSAGING_REGISTRY: dict[str, type] = {
    "placeholder_twilio": MessagingPlaceholder,
    # "your_provider": ...
}


def _build(registry: dict, name: str, label: str, cfg: Settings, **kwargs):
    cls = registry.get(name)
    if cls is None:
        raise NotImplementedError(
            f"{label}_PROVIDER='{name}' is not registered. "
            f"Available placeholders: {list(registry)}. Add your adapter to {label}_REGISTRY."
        )
    return cls(**kwargs)


def get_llm(cfg: Settings = default_settings) -> LLMProvider:
    return _build(LLM_REGISTRY, cfg.llm_provider, "LLM", cfg,
                  api_key=cfg.llm_api_key, model=cfg.llm_model,
                  base_url=cfg.llm_base_url, api_format=cfg.llm_api_format,
                  max_output_tokens=cfg.llm_max_output_tokens)


def get_telephony(cfg: Settings = default_settings) -> TelephonyProvider:
    name = cfg.telephony_provider
    if name == "placeholder_exotel":
        return _build(TELEPHONY_REGISTRY, name, "TELEPHONY", cfg,
                      api_key=cfg.exotel_api_key, api_token=cfg.exotel_api_token)
    return _build(TELEPHONY_REGISTRY, name, "TELEPHONY", cfg,
                  account_sid=cfg.twilio_account_sid, auth_token=cfg.twilio_auth_token,
                  from_number=cfg.twilio_phone_number)


def get_asr(cfg: Settings = default_settings) -> ASRProvider:
    return _build(ASR_REGISTRY, cfg.asr_provider, "ASR", cfg, api_key=cfg.deepgram_api_key)


def get_tts(cfg: Settings = default_settings) -> TTSProvider:
    return _build(TTS_REGISTRY, cfg.tts_provider, "TTS", cfg, api_key=cfg.sarvam_api_key)


def get_messaging(cfg: Settings = default_settings) -> MessagingProvider:
    return _build(MESSAGING_REGISTRY, cfg.messaging_provider, "MESSAGING", cfg,
                  sms_token=cfg.sms_auth_token, wa_token=cfg.whatsapp_access_token,
                  wa_phone_id=cfg.whatsapp_phone_number_id)
