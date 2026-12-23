"""Provider factory & configuration tests — no external APIs required."""

import asyncio
from pathlib import Path

import pytest

from src.app.config import Settings
from src.app.providers import factory
from src.app.providers.asr import DeepgramASRPlaceholder, SarvamAIASRAdapter
from src.app.providers.llm import GenericLLMPlaceholder, OpenAILLMAdapter
from src.app.providers.messaging import MessagingPlaceholder, TwilioMessagingPlaceholder
from src.app.providers.telephony import ExotelPlaceholder, TwilioPlaceholder
from src.app.providers.tts import SarvamaiTTSAdapter, SarvamTTSPlaceholder


def _settings(monkeypatch, **env) -> Settings:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings()


@pytest.mark.parametrize(
    ("env_name", "env_value", "getter", "expected_cls"),
    [
        ("LLM_PROVIDER", "placeholder_generic", factory.get_llm, GenericLLMPlaceholder),
        ("LLM_PROVIDER", "openai", factory.get_llm, OpenAILLMAdapter),
        ("ASR_PROVIDER", "placeholder_deepgram", factory.get_asr, DeepgramASRPlaceholder),
        ("ASR_PROVIDER", "sarvam_ai", factory.get_asr, SarvamAIASRAdapter),
        ("TTS_PROVIDER", "placeholder_sarvam", factory.get_tts, SarvamTTSPlaceholder),
        ("TTS_PROVIDER", "sarvam_ai", factory.get_tts, SarvamaiTTSAdapter),
        ("MESSAGING_PROVIDER", "placeholder_twilio", factory.get_messaging, MessagingPlaceholder),
        ("MESSAGING_PROVIDER", "twilio", factory.get_messaging, TwilioMessagingPlaceholder),
    ],
)
def test_factory_builds_registered_providers(
    monkeypatch, env_name, env_value, getter, expected_cls
):
    cfg = _settings(monkeypatch, **{env_name: env_value})
    assert isinstance(getter(cfg), expected_cls)


@pytest.mark.parametrize(
    ("provider", "expected_cls"),
    [
        ("placeholder_twilio", TwilioPlaceholder),
        ("placeholder_exotel", ExotelPlaceholder),
    ],
)
def test_factory_builds_telephony_providers(monkeypatch, provider, expected_cls):
    cfg = _settings(monkeypatch, TELEPHONY_PROVIDER=provider)
    assert isinstance(factory.get_telephony(cfg), expected_cls)


def test_unknown_provider_raises_with_available_names(monkeypatch):
    cfg = _settings(monkeypatch, LLM_PROVIDER="does_not_exist")
    with pytest.raises(NotImplementedError, match="not registered"):
        factory.get_llm(cfg)


def test_twilio_messaging_reads_whatsapp_sids(monkeypatch):
    cfg = _settings(
        monkeypatch,
        MESSAGING_PROVIDER="twilio",
        TWILIO_WHATSAPP_BUSINESS_ACCOUNT_SID="waba_test",
        TWILIO_WHATSAPP_MESSAGING_SERVICE_SID="wam_test",
    )
    provider = factory.get_messaging(cfg)
    assert provider.twilio_waba_sid == "waba_test"
    assert provider.twilio_wam_sid == "wam_test"


def test_sarvam_adapters_run_offline(monkeypatch):
    cfg = _settings(monkeypatch, ASR_PROVIDER="sarvam_ai", TTS_PROVIDER="sarvam_ai")
    asr = factory.get_asr(cfg)
    tts = factory.get_tts(cfg)

    async def chunks():
        yield b"audio"

    transcript = asyncio.run(asr.transcribe_stream(chunks(), "hi"))
    audio = asyncio.run(tts.synthesize("नमस्ते", "hi"))
    assert transcript and isinstance(audio, bytes)


def test_settings_read_env_at_instantiation(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "custom-model")
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "200")
    cfg = Settings()
    assert cfg.llm_model == "custom-model"
    assert cfg.llm_max_output_tokens == 200


def test_env_example_has_unique_keys():
    text = (Path(__file__).resolve().parents[1] / ".env.example").read_text(encoding="utf-8")
    keys = [
        line.split("=", 1)[0].strip()
        for line in text.splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    ]
    assert len(keys) == len(set(keys))
