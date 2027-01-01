"""Provider factory & configuration tests — no external APIs required."""

import asyncio
import base64
import json
from pathlib import Path

import httpx
import pytest

from src.app.config import Settings
from src.app.providers import factory
from src.app.providers.asr import (
    DeepgramASRPlaceholder,
    SarvamAIASRAdapter,
    DeepgramStreamingASRAdapter,
    WebSocketStreamingASRAdapter,
)
from src.app.providers.base import ProviderError
from src.app.providers.llm import GenericLLMPlaceholder, OpenAILLMAdapter
from src.app.providers.messaging import (
    MessagingPlaceholder,
    TwilioMessagingAdapter,
    TwilioMessagingPlaceholder,
)
from src.app.providers.telephony import (
    ExotelPlaceholder,
    ExotelTelephonyAdapter,
    TwilioPlaceholder,
    TwilioTelephonyAdapter,
)
from src.app.providers.tts import (
    SarvamaiTTSAdapter,
    SarvamStreamingTTSAdapter,
    SarvamTTSPlaceholder,
)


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
        ("ASR_PROVIDER", "deepgram_streaming", factory.get_asr, DeepgramStreamingASRAdapter),
        ("TTS_PROVIDER", "placeholder_sarvam", factory.get_tts, SarvamTTSPlaceholder),
        ("TTS_PROVIDER", "sarvam_ai", factory.get_tts, SarvamaiTTSAdapter),
        ("TTS_PROVIDER", "sarvam_streaming", factory.get_tts, SarvamStreamingTTSAdapter),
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
        ("twilio", TwilioTelephonyAdapter),
        ("exotel", ExotelTelephonyAdapter),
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


def _mock_client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_openai_adapter_parses_json_and_usage():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        content = json.dumps(
            {
                "intent": "book",
                "slots": {"doctor": "dr_sharma", "bogus": "x"},
                "reply": "ठीक है",
                "need": "date",
            }
        )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 30},
            },
        )

    async def run():
        async with _mock_client(handler) as client:
            llm = OpenAILLMAdapter("sk-test-key", "gpt-4o-mini", client=client)
            return await llm.extract_turn("sys", {"slots": {}}, "book doctor")

    result = asyncio.run(run())
    assert captured["url"] == "https://api.openai.com/v1/chat/completions"
    assert captured["auth"] == "Bearer sk-test-key"
    assert captured["body"]["response_format"] == {"type": "json_object"}
    assert result["intent"] == "book"
    assert result["slots"] == {"doctor": "dr_sharma"}
    assert result["tokens_in"] == 120 and result["tokens_out"] == 30


def test_openai_adapter_handles_fenced_json_and_clamps_values():
    def handler(request: httpx.Request) -> httpx.Response:
        content = '```json\n{"intent": "made_up", "slots": {"phone": "99999"}, "reply": "ok"}\n```'
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    async def run():
        async with _mock_client(handler) as client:
            llm = OpenAILLMAdapter("key", client=client)
            return await llm.extract_turn("sys", {"slots": {}}, "hi")

    result = asyncio.run(run())
    assert result["intent"] == "chitchat"
    assert result["need"] == "none"
    assert result["slots"] == {"phone": "99999"}


def test_openai_adapter_errors_never_leak_api_key():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "bad key"})

    async def run():
        async with _mock_client(handler) as client:
            llm = OpenAILLMAdapter("sk-super-secret", client=client)
            await llm.extract_turn("sys", {"slots": {}}, "hi")

    with pytest.raises(ProviderError) as info:
        asyncio.run(run())
    assert "HTTP 401" in str(info.value)
    assert "sk-super-secret" not in str(info.value)


def test_openai_adapter_requires_api_key():
    async def run():
        llm = OpenAILLMAdapter("")
        await llm.extract_turn("sys", {"slots": {}}, "hi")

    with pytest.raises(ProviderError, match="LLM_API_KEY"):
        asyncio.run(run())


def test_sarvam_asr_posts_multipart_audio():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["key"] = request.headers.get("api-subscription-key")
        captured["body"] = request.content
        return httpx.Response(200, json={"transcript": "  मुझे अपॉइंटमेंट चाहिए  "})

    async def chunks():
        yield b"audio-part-1"
        yield b"audio-part-2"

    async def run():
        async with _mock_client(handler) as client:
            asr = SarvamAIASRAdapter("sarvam-key", client=client)
            return await asr.transcribe_stream(chunks(), "hi")

    transcript = asyncio.run(run())
    assert transcript == "मुझे अपॉइंटमेंट चाहिए"
    assert captured["url"] == "https://api.sarvam.ai/speech-to-text"
    assert captured["key"] == "sarvam-key"
    assert b"audio-part-1audio-part-2" in captured["body"]
    assert b"hi-IN" in captured["body"]


def test_sarvam_asr_requires_key_and_audio():
    async def chunks():
        yield b"audio"

    with pytest.raises(ProviderError, match="not configured"):
        asyncio.run(SarvamAIASRAdapter("").transcribe_stream(chunks(), "hi"))

    async def empty():
        if False:
            yield b""

    with pytest.raises(ProviderError, match="No audio"):
        asyncio.run(SarvamAIASRAdapter("key").transcribe_stream(empty(), "hi"))


def test_sarvam_tts_decodes_base64_audio():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["key"] = request.headers.get("api-subscription-key")
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json={"audios": [base64.b64encode(b"RIFFwav").decode()]})

    async def run():
        async with _mock_client(handler) as client:
            tts = SarvamaiTTSAdapter("sarvam-key", client=client)
            return await tts.synthesize("नमस्ते", "hi")

    audio = asyncio.run(run())
    assert audio == b"RIFFwav"
    assert captured["url"] == "https://api.sarvam.ai/text-to-speech"
    assert captured["key"] == "sarvam-key"
    assert captured["body"]["target_language_code"] == "hi-IN"
    assert captured["body"]["inputs"] == ["नमस्ते"]
    assert captured["body"]["model"] == "bulbul:v2"


def test_sarvam_tts_errors():
    with pytest.raises(ProviderError, match="not configured"):
        asyncio.run(SarvamaiTTSAdapter("").synthesize("hi", "hi"))

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"audios": []})

    async def run():
        async with _mock_client(handler) as client:
            await SarvamaiTTSAdapter("key", client=client).synthesize("hi", "hi")

    with pytest.raises(ProviderError, match="audios"):
        asyncio.run(run())


def test_twilio_messaging_sends_sms_over_rest():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["form"] = dict(httpx.QueryParams(request.content.decode()))
        return httpx.Response(201, json={"sid": "SM123"})

    async def run():
        async with _mock_client(handler) as client:
            msg = TwilioMessagingAdapter(
                account_sid="AC123",
                auth_token="tok",
                from_number="+14155550100",
                client=client,
            )
            return await msg.send_sms("+919999999999", "hello", "en")

    sid = asyncio.run(run())
    assert sid == "SM123"
    assert captured["url"] == "https://api.twilio.com/2010-04-01/Accounts/AC123/Messages.json"
    assert captured["auth"].startswith("Basic ")
    assert captured["form"] == {
        "From": "+14155550100",
        "To": "+919999999999",
        "Body": "hello",
    }


def test_twilio_messaging_whatsapp_uses_messaging_service_or_number():
    forms = []

    def handler(request: httpx.Request) -> httpx.Response:
        forms.append(dict(httpx.QueryParams(request.content.decode())))
        return httpx.Response(201, json={"sid": "SM456"})

    async def run():
        async with _mock_client(handler) as client:
            svc = TwilioMessagingAdapter(
                account_sid="AC1",
                auth_token="tok",
                from_number="+1415",
                wa_from="+14155238886",
                twilio_wam_sid="MG1",
                client=client,
            )
            await svc.send_whatsapp("+9199", "hi", "hi")
            num = TwilioMessagingAdapter(
                account_sid="AC1",
                auth_token="tok",
                from_number="+1415",
                client=client,
            )
            await num.send_whatsapp("+9199", "hi", "hi")

    asyncio.run(run())
    assert forms[0]["MessagingServiceSid"] == "MG1"
    assert forms[0]["To"] == "whatsapp:+9199"
    assert "From" not in forms[0]
    assert forms[1]["From"] == "whatsapp:+1415"


def test_twilio_messaging_config_errors():
    with pytest.raises(ProviderError, match="TWILIO_ACCOUNT_SID"):
        asyncio.run(
            TwilioMessagingAdapter(auth_token="tok", from_number="+1").send_sms("+1", "hi", "en")
        )
    with pytest.raises(ProviderError, match="TWILIO_AUTH_TOKEN"):
        asyncio.run(
            TwilioMessagingAdapter(account_sid="AC1", from_number="+1").send_sms("+1", "hi", "en")
        )


def test_settings_read_env_at_instantiation(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "custom-model")
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "200")
    cfg = Settings()
    assert cfg.llm_model == "custom-model"
    assert cfg.llm_max_output_tokens == 200


def test_twilio_telephony_answer_returns_stream_twiml():
    adapter = TwilioTelephonyAdapter()
    result = asyncio.run(adapter.answer("CA123", "wss://clinic.example/ws/call/CA123?token=a&b=c"))
    assert result["content_type"] == "application/xml"
    assert result["body"].startswith("<?xml")
    assert "<Connect><Stream url=" in result["body"]
    assert "wss://clinic.example/ws/call/CA123?token=a&amp;b=c" in result["body"]

    with pytest.raises(ProviderError, match="ws_url"):
        asyncio.run(adapter.answer("CA123"))


def test_twilio_telephony_call_control_uses_rest_api():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(
            {
                "url": str(request.url),
                "auth": request.headers.get("authorization"),
                "form": dict(httpx.QueryParams(request.content.decode())),
            }
        )
        return httpx.Response(200, json={"sid": "CA123", "status": "completed"})

    async def run():
        async with _mock_client(handler) as client:
            adapter = TwilioTelephonyAdapter(
                account_sid="AC123",
                auth_token="tok",
                from_number="+1415",
                client=client,
            )
            await adapter.start_audio_stream("CA123", "wss://clinic.example/ws/call/CA123")
            await adapter.end_call("CA123")
            await adapter.transfer_to_human("CA123", "+919876543210", "wants human")

    asyncio.run(run())
    assert len(calls) == 3
    assert all(
        c["url"] == "https://api.twilio.com/2010-04-01/Accounts/AC123/Calls/CA123.json"
        for c in calls
    )
    assert all(c["auth"].startswith("Basic ") for c in calls)
    assert "Connect" in calls[0]["form"]["Twiml"]
    assert "wss://clinic.example/ws/call/CA123" in calls[0]["form"]["Twiml"]
    assert calls[1]["form"] == {"Status": "completed"}
    assert "+919876543210" in calls[2]["form"]["Twiml"]
    assert "<Dial>" in calls[2]["form"]["Twiml"]


def test_twilio_telephony_start_recording_uses_recordings_endpoint():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(201, json={"sid": "RE123", "status": "in-progress"})

    async def run():
        async with _mock_client(handler) as client:
            adapter = TwilioTelephonyAdapter(account_sid="AC123", auth_token="tok", client=client)
            return await adapter.start_recording("CA123")

    url = asyncio.run(run())
    assert calls == ["https://api.twilio.com/2010-04-01/Accounts/AC123/Calls/CA123/Recordings.json"]
    assert url.endswith("/Calls/CA123/Recordings/RE123")


def test_exotel_telephony_answer_and_call_control():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(
            {
                "url": str(request.url),
                "auth": request.headers.get("authorization"),
                "form": dict(httpx.QueryParams(request.content.decode())),
            }
        )
        return httpx.Response(
            200, json={"status": "ok", "recording_url": "https://api.exotel.com/rec/RE1"}
        )

    async def run():
        async with _mock_client(handler) as client:
            adapter = ExotelTelephonyAdapter(
                api_key="EX123",
                api_token="tok",
                base_url="https://exotel.test",
                client=client,
            )
            answer = await adapter.answer("CALL1", "wss://clinic.example/ws/call/CALL1")
            await adapter.start_audio_stream("CALL1", "wss://clinic.example/ws/call/CALL1")
            await adapter.transfer_to_human("CALL1", "+919876543210", "wants human")
            recording = await adapter.start_recording("CALL1")
            await adapter.end_call("CALL1")
            return answer, recording

    answer, recording = asyncio.run(run())
    assert answer["provider"] == "exotel" and answer["content_type"] == "application/xml"
    assert "<Connect><Stream url=" in answer["body"]
    assert recording == "https://api.exotel.com/rec/RE1"
    assert [c["url"] for c in calls] == [
        "https://exotel.test/v1/Accounts/EX123/Calls/CALL1/Connect.json",
        "https://exotel.test/v1/Accounts/EX123/Calls/CALL1/Transfer.json",
        "https://exotel.test/v1/Accounts/EX123/Calls/CALL1/Record.json",
        "https://exotel.test/v1/Accounts/EX123/Calls/CALL1/Hangup.json",
    ]
    assert all(c["auth"].startswith("Basic ") for c in calls)
    assert calls[0]["form"]["Url"] == "wss://clinic.example/ws/call/CALL1"
    assert calls[1]["form"]["Destination"] == "+919876543210"


def test_exotel_telephony_missing_config_raises_provider_error():
    with pytest.raises(ProviderError, match="EXOTEL_API_KEY"):
        asyncio.run(ExotelTelephonyAdapter(api_token="tok").end_call("CALL1"))
    with pytest.raises(ProviderError, match="EXOTEL_API_TOKEN"):
        asyncio.run(ExotelTelephonyAdapter(api_key="EX1").end_call("CALL1"))
    with pytest.raises(ProviderError, match="ws_url"):
        asyncio.run(ExotelTelephonyAdapter(api_key="EX1", api_token="tok").answer("CALL1"))


def test_twilio_telephony_missing_config_raises_provider_error():
    with pytest.raises(ProviderError, match="TWILIO_AUTH_TOKEN"):
        asyncio.run(TwilioTelephonyAdapter(account_sid="AC1").end_call("CA1"))
    with pytest.raises(ProviderError, match="TWILIO_ACCOUNT_SID"):
        asyncio.run(TwilioTelephonyAdapter(auth_token="tok").end_call("CA1"))


def test_env_example_has_unique_keys():
    text = (Path(__file__).resolve().parents[1] / ".env.example").read_text(encoding="utf-8")
    keys = [
        line.split("=", 1)[0].strip()
        for line in text.splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    ]
    assert len(keys) == len(set(keys))


class FakeStreamingWebSocket:
    def __init__(self, url, **kwargs):
        self.url = url
        self.kwargs = kwargs
        self.sent: list = []
        self.replies = [
            json.dumps(
                {
                    "type": "Results",
                    "is_final": False,
                    "channel": {"alternatives": [{"transcript": "namaste"}]},
                }
            ),
            json.dumps(
                {
                    "type": "Results",
                    "is_final": True,
                    "channel": {"alternatives": [{"transcript": "kal 4 baje"}]},
                }
            ),
        ]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def send(self, data):
        self.sent.append(data)

    def __aiter__(self):
        self._i = 0
        return self

    async def __anext__(self):
        if self._i >= len(self.replies):
            raise StopAsyncIteration
        item = self.replies[self._i]
        self._i += 1
        return item


def test_websocket_streaming_asr_sends_chunks_and_returns_final_transcript():
    sockets = []

    def factory(url, **kwargs):
        ws = FakeStreamingWebSocket(url, **kwargs)
        sockets.append(ws)
        return ws

    async def run():
        adapter = WebSocketStreamingASRAdapter(api_key="dg_key", ws_factory=factory)
        chunks = [b"\xff" * 320, b"\x7f" * 320]

        async def audio():
            for chunk in chunks:
                yield chunk

        return await adapter.transcribe_stream(audio(), "hi")

    assert asyncio.run(run()) == "kal 4 baje"
    assert len(sockets) == 1
    assert sockets[0].sent[:2] == [b"\xff" * 320, b"\x7f" * 320]
    assert json.loads(sockets[0].sent[2]) == {"type": "Finalize"}
    assert "language=hi" in sockets[0].url
    assert sockets[0].kwargs["additional_headers"]["Authorization"] == "Token dg_key"


def test_websocket_streaming_asr_requires_key():
    with pytest.raises(ProviderError, match="DEEPGRAM_API_KEY"):
        asyncio.run(WebSocketStreamingASRAdapter().transcribe_stream(iter(()), "hi"))


def test_sarvam_streaming_tts_returns_chunks():
    requests = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200, content=b"WAVCHUNK1WAVCHUNK2", headers={"content-type": "audio/wav"}
        )

    async def run():
        async with _mock_client(handler) as client:
            adapter = SarvamStreamingTTSAdapter(api_key="key", chunk_bytes=9, client=client)
            return [chunk async for chunk in adapter.synthesize_stream("namaste", "hi")]

    chunks = asyncio.run(run())
    assert b"".join(chunks) == b"WAVCHUNK1WAVCHUNK2"
    # The adapter should yield at least one chunk; exact count depends on how
    # aiter_bytes splits the 18-byte body with chunk_bytes=9.
    assert len(chunks) >= 1
    assert json.loads(requests[0].content)["target_language_code"] == "hi-IN"
