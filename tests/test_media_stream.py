"""Twilio Media Streams framing, μ-law codec, VAD and streaming WS tests."""

import base64
import io
import json
import struct
import wave
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from src.app import main
from src.app.config import settings
from src.app.core.models import CallRecord
from src.app.providers.base import ASRProvider, TTSProvider
from src.app.telephony.media import (
    SAMPLE_RATE,
    TwilioMediaStream,
    UtteranceSegmenter,
    VADConfig,
    chunk_audio,
    mulaw_to_pcm16,
    pcm16_to_mulaw,
    wav_to_mulaw,
)


def _pcm_tone(duration_ms: int, amplitude: int = 2000, rate: int = SAMPLE_RATE) -> bytes:
    count = rate * duration_ms // 1000
    return b"".join(
        struct.pack("<h", int(amplitude * (1 if i % 2 == 0 else -1))) for i in range(count)
    )


def _silence(duration_ms: int, rate: int = SAMPLE_RATE) -> bytes:
    return b"\x00\x00" * (rate * duration_ms // 1000)


def _wav(pcm: bytes, rate: int = 16000, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


class FakeStreamASR(ASRProvider):
    def __init__(self):
        self.chunk_counts: list[int] = []

    async def transcribe_stream(self, audio_chunks, lang: str) -> str:
        count = 0
        async for chunk in audio_chunks:
            count += 1
            assert len(chunk) <= 320
        self.chunk_counts.append(count)
        return "मुझे कल शाम 4 बजे अपॉइंटमेंट चाहिए"


class FakeChunkTTS(TTSProvider):
    def __init__(self):
        self.texts: list[str] = []

    async def synthesize(self, text: str, lang: str) -> bytes:
        self.texts.append(text)
        return _wav(_pcm_tone(100, amplitude=3000, rate=16000))


class FakeRecordingTelephony:
    def __init__(self):
        self.recordings: list[str] = []

    async def start_recording(self, call_sid: str) -> str:
        self.recordings.append(call_sid)
        return f"https://api.twilio.com/Recordings/{call_sid}"


def test_mulaw_codec_and_wav_conversion():
    assert mulaw_to_pcm16(b"\xff\x7f") == b"\x00\x00\x00\x00"
    pcm = _pcm_tone(20, amplitude=4000)
    encoded = pcm16_to_mulaw(pcm)
    assert len(encoded) == len(pcm) // 2 == 160
    decoded = mulaw_to_pcm16(encoded)
    assert len(decoded) == len(pcm)
    # G.711 is lossy; check correlation rather than exact equality.
    assert abs(sum(struct.unpack("<160h", decoded)) - sum(struct.unpack("<160h", pcm))) < 80000

    stereo_wav = _wav(_pcm_tone(40, rate=16000, amplitude=2000) * 2, rate=16000, channels=2)
    mulaw = wav_to_mulaw(stereo_wav, SAMPLE_RATE)
    assert len(mulaw) > 0 and len(mulaw) % 160 == 0
    chunks = chunk_audio(mulaw, 320)
    assert sum(len(c) for c in chunks) == len(mulaw)
    assert all(len(c) <= 320 for c in chunks)


def test_twilio_media_stream_frame_parsing_and_building():
    stream = TwilioMediaStream()
    assert stream.parse("not-json")["event"] == "unknown"
    start = stream.parse(
        json.dumps(
            {
                "event": "start",
                "streamSid": "MZ123",
                "start": {
                    "callSid": "CA123",
                    "from": "+919876543210",
                    "to": "+912240000001",
                    "sampleRate": 8000,
                    "mediaFormat": {"encoding": "mulaw", "channels": "1"},
                },
            }
        )
    )
    assert start["event"] == "start" and start["from_number"] == "+919876543210"
    assert stream.encoding == "mulaw"

    mulaw = b"\xff" * 160
    media = stream.parse(
        json.dumps(
            {
                "event": "media",
                "streamSid": "MZ123",
                "media": {"payload": base64.b64encode(mulaw).decode(), "track": "inbound"},
            }
        )
    )
    assert media["mulaw"] == mulaw and media["pcm"] == b"\x00\x00" * 160

    out = json.loads(TwilioMediaStream.media_message(mulaw, "MZ123"))
    assert out["event"] == "media" and out["streamSid"] == "MZ123"
    assert base64.b64decode(out["media"]["payload"]) == mulaw
    assert json.loads(TwilioMediaStream.clear_message("MZ123"))["event"] == "clear"
    assert (
        json.loads(TwilioMediaStream.mark_message("MZ123", "tts_done"))["mark"]["name"]
        == "tts_done"
    )
    assert stream.parse(json.dumps({"event": "dtmf", "dtmf": {"digit": "1"}}))["digit"] == "1"


def test_vad_segments_speech_and_ignores_short_noise():
    vad = UtteranceSegmenter(VADConfig(silence_ms=100, min_utterance_ms=120, max_utterance_ms=1000))
    # Short noise burst (< min_utterance_ms) must be discarded.
    assert vad.feed(_pcm_tone(40, amplitude=3000)) == []
    assert vad.feed(_silence(200)) == []
    # 300 ms speech with 40 ms internal pause, then 160 ms trailing silence.
    utterances = vad.feed(
        _pcm_tone(160, amplitude=3000) + _silence(40) + _pcm_tone(140, amplitude=3000)
    )
    assert utterances == []
    utterances = vad.feed(_silence(160))
    assert len(utterances) == 1 and len(utterances[0]) >= SAMPLE_RATE * 2 * 200 // 1000
    # Max-duration cap forces an utterance without waiting for silence.
    assert len(vad.feed(_pcm_tone(1100, amplitude=3000))) == 1


def test_twilio_websocket_streams_vad_asr_and_chunked_mulaw(monkeypatch):
    asr = FakeStreamASR()
    tts = FakeChunkTTS()
    monkeypatch.setattr(main, "get_asr", lambda: asr)
    monkeypatch.setattr(main, "get_tts", lambda: tts)
    monkeypatch.setattr(settings, "vad_silence_ms", 100)
    monkeypatch.setattr(settings, "vad_min_utterance_ms", 100)
    monkeypatch.setattr(settings, "tts_stream_chunk_ms", 20)

    client = TestClient(main.app)
    with client.websocket_connect("/ws/call/ca_media_1") as ws:
        ws.send_text(
            json.dumps(
                {
                    "event": "start",
                    "streamSid": "MZ_MEDIA_1",
                    "start": {"callSid": "CA111", "from": "+919876543210"},
                }
            )
        )
        audio = pcm16_to_mulaw(_pcm_tone(300, amplitude=3000) + _silence(200))
        for i in range(0, len(audio), 320):
            ws.send_text(
                json.dumps(
                    {
                        "event": "media",
                        "streamSid": "MZ_MEDIA_1",
                        "media": {
                            "payload": base64.b64encode(audio[i : i + 320]).decode(),
                            "track": "inbound",
                        },
                    }
                )
            )
        ws.send_text(json.dumps({"event": "stop", "streamSid": "MZ_MEDIA_1"}))
        frames = []
        while True:
            try:
                frames.append(ws.receive_json())
            except Exception:
                break

    assert len(asr.chunk_counts) >= 1 and sum(asr.chunk_counts) >= 10
    assert tts.texts
    media_frames = [f for f in frames if f.get("event") == "media"]
    marks = [f for f in frames if f.get("event") == "mark"]
    replies = [f for f in frames if "reply" in f]
    assert media_frames and marks and replies
    assert all(f["streamSid"] == "MZ_MEDIA_1" for f in media_frames)
    assert replies[0]["state"] == "INTENT"


def test_recording_started_only_with_consent(monkeypatch):
    fake_telephony = FakeRecordingTelephony()
    asr = FakeStreamASR()
    monkeypatch.setattr(main, "telephony", fake_telephony)
    monkeypatch.setattr(main, "get_asr", lambda: asr)
    monkeypatch.setattr(main, "get_tts", lambda: FakeChunkTTS())
    monkeypatch.setattr(settings, "call_recording_enabled", True)
    monkeypatch.setattr(settings, "vad_silence_ms", 100)

    consented = CallRecord(id="ca_consent", tenant_id="t_demo", consent_at=datetime.now(UTC))
    main.repo.add_call(consented)
    client = TestClient(main.app)
    with client.websocket_connect("/ws/call/ca_consent") as ws:
        ws.send_text(
            json.dumps(
                {
                    "event": "start",
                    "streamSid": "MZ_CONSENT",
                    "start": {"callSid": "CA_CONSENT"},
                }
            )
        )
        ws.send_text(json.dumps({"event": "stop"}))
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    assert fake_telephony.recordings == ["CA_CONSENT"]
    assert main.repo.get_call("ca_consent").recording_url.endswith("CA_CONSENT")

    # Without recorded consent, no recording may be started.
    fake_telephony.recordings.clear()
    main.repo.add_call(CallRecord(id="ca_no_consent", tenant_id="t_demo"))
    with client.websocket_connect("/ws/call/ca_no_consent") as ws:
        ws.send_text(
            json.dumps({"event": "start", "streamSid": "MZ_NO", "start": {"callSid": "CA_NO"}})
        )
        ws.send_text(json.dumps({"event": "stop"}))
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    assert fake_telephony.recordings == []
