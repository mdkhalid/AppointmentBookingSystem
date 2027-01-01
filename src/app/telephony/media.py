"""Twilio Media Streams protocol, G.711 μ-law codec and energy-based VAD.

Inbound Twilio Media Streams frames are JSON with base64-encoded 8 kHz μ-law
audio. This module turns those frames into 16-bit PCM utterances (via a VAD
segmenter), and turns TTS WAV/PCM audio back into base64 μ-law `media` frames
that Twilio plays to the caller. It has no network or provider dependencies.
"""

import base64
import binascii
import io
import json
import math
import struct
import wave
from array import array
from dataclasses import dataclass

SAMPLE_RATE = 8000  # Twilio Media Streams default
FRAME_BYTES_MULAW = 160  # 20 ms of 8 kHz μ-law


def _build_mulaw_tables() -> tuple[list[int], list[int]]:
    decode: list[int] = []
    for byte in range(256):
        t = (~byte) & 0xFF
        sign = t & 0x80
        exponent = (t >> 4) & 0x07
        mantissa = t & 0x0F
        sample = ((mantissa << 3) + 0x84) << exponent
        sample -= 0x84
        decode.append(-sample if sign else sample)

    encode: list[int] = []
    for i in range(-32768, 32768):
        sign = 0x80 if i < 0 else 0x00
        value = min(-i if i < 0 else i, 32640) + 0x84
        exponent = 7
        while value < 0x1000 and exponent > 0:
            value <<= 1
            exponent -= 1
        encode.append((~(sign | (exponent << 4) | ((value >> 7) & 0x0F))) & 0xFF)
    return decode, encode


_MULAW_TO_PCM16, _PCM16_TO_MULAW = _build_mulaw_tables()


def mulaw_to_pcm16(data: bytes) -> bytes:
    """Decode G.711 μ-law bytes to little-endian signed 16-bit PCM."""
    return b"".join(struct.pack("<h", _MULAW_TO_PCM16[b]) for b in data)


def pcm16_to_mulaw(pcm: bytes) -> bytes:
    """Encode little-endian signed 16-bit PCM to G.711 μ-law."""
    if len(pcm) % 2:
        pcm = pcm[:-1]
    samples = array("h")
    samples.frombytes(pcm)
    return bytes(_PCM16_TO_MULAW[s] for s in samples)


def wav_to_mulaw(wav: bytes, target_sample_rate: int = SAMPLE_RATE) -> bytes:
    """Convert a WAV (or raw PCM16 fallback) to 8 kHz μ-law for Twilio playback."""
    if not wav:
        return b""
    try:
        with wave.open(io.BytesIO(wav), "rb") as reader:
            channels = reader.getnchannels()
            width = reader.getsampwidth()
            rate = reader.getframerate()
            raw = reader.readframes(reader.getnframes())
        if width != 2 or channels < 1:
            return b""
        samples = array("h")
        samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
        if channels > 1:
            samples = array(
                "h",
                (
                    max(
                        -32768,
                        min(32767, sum(samples[i : i + channels]) // channels),
                    )
                    for i in range(0, len(samples) - channels + 1, channels)
                ),
            )
        if rate != target_sample_rate and samples:
            ratio = rate / target_sample_rate
            count = max(1, int(len(samples) / ratio))
            samples = array(
                "h",
                (samples[min(len(samples) - 1, int(i * ratio))] for i in range(count)),
            )
        return pcm16_to_mulaw(samples.tobytes())
    except (wave.Error, EOFError, struct.error):
        # Fallback: treat the payload as raw PCM16 at the target rate.
        return pcm16_to_mulaw(wav)


class StreamingAudioEncoder:
    """Incrementally convert chunked WAV/PCM16 bytes to 8 kHz μ-law frames.

    Emits playback frames as soon as enough PCM arrives (when the source is
    already 8 kHz PCM16), enabling low time-to-first-byte streaming playback.
    Other sample rates are resampled on `finish()`.
    """

    def __init__(self, target_sample_rate: int = SAMPLE_RATE):
        self.target_rate = target_sample_rate
        self._header = bytearray()
        self._parsed = False
        self._pcm = bytearray()
        self._raw = False
        self._channels = 1
        self._width = 2
        self._rate = target_sample_rate

    def _downmix(self, samples: array) -> array:
        if self._channels <= 1:
            return samples
        return array(
            "h",
            (
                max(-32768, min(32767, sum(samples[i : i + self._channels]) // self._channels))
                for i in range(0, len(samples) - self._channels + 1, self._channels)
            ),
        )

    def _drain(self) -> bytes:
        frame_bytes = 2 * self._channels
        size = len(self._pcm) - (len(self._pcm) % frame_bytes)
        if size <= 0:
            return b""
        raw = bytes(self._pcm[:size])
        del self._pcm[:size]
        samples = array("h")
        samples.frombytes(raw)
        return pcm16_to_mulaw(self._downmix(samples).tobytes())

    def feed(self, chunk: bytes) -> bytes:
        if not chunk:
            return b""
        if not self._parsed:
            self._header += chunk
            head = bytes(self._header)
            if head[:4] == b"RIFF":
                if len(head) < 44:
                    return b""
                try:
                    with wave.open(io.BytesIO(head), "rb") as reader:
                        self._channels = reader.getnchannels()
                        self._width = reader.getsampwidth()
                        self._rate = reader.getframerate()
                except (wave.Error, EOFError, struct.error):
                    self._raw = True
                marker = head.find(b"data")
                if marker != -1:
                    start = marker + 8
                    if len(head) > start:
                        self._pcm += head[start:]
                else:
                    self._raw = True
            else:
                self._raw = True
                self._pcm += head
            self._header.clear()
            self._parsed = True
        else:
            self._pcm += chunk
        if self._raw or (self._width == 2 and self._rate == self.target_rate):
            return self._drain()
        return b""

    def finish(self) -> bytes:
        if self._header and not self._parsed:
            self._pcm += self._header
            self._header.clear()
        out = self._drain()
        if self._rate == self.target_rate or self._raw or self._width != 2:
            return out
        samples = array("h")
        samples.frombytes(bytes(self._pcm[: len(self._pcm) - len(self._pcm) % 2]))
        self._pcm.clear()
        samples = self._downmix(samples)
        if not samples:
            return out
        ratio = self._rate / self.target_rate
        count = max(1, int(len(samples) / ratio))
        resampled = array(
            "h", (samples[min(len(samples) - 1, int(i * ratio))] for i in range(count))
        )
        return out + pcm16_to_mulaw(resampled.tobytes())


def stream_wav_to_mulaw(chunks: list[bytes], target_sample_rate: int = SAMPLE_RATE) -> bytes:
    """Stitch streamed WAV/PCM chunks and convert to 8 kHz μ-law.

    Used for chunked HTTP TTS responses: the WAV header typically arrives in the
    first chunk while PCM audio is split across later chunks. Falls back to
    treating the concatenated payload as raw PCM16 if it is not a valid WAV.
    """
    return wav_to_mulaw(b"".join(chunks), target_sample_rate)


def chunk_audio(data: bytes, chunk_bytes: int = FRAME_BYTES_MULAW * 5) -> list[bytes]:
    """Split outbound μ-law audio into streaming frames (default 100 ms)."""
    if chunk_bytes <= 0:
        raise ValueError("chunk_bytes must be positive")
    return [data[i : i + chunk_bytes] for i in range(0, len(data), chunk_bytes)]


class TwilioMediaStream:
    """Parser and frame builder for the Twilio Media Streams WebSocket protocol."""

    def __init__(self, encoding: str = "mulaw"):
        self.encoding = encoding

    def parse(self, raw: str | bytes) -> dict:
        """Parse one Twilio JSON frame into a normalized event dict."""
        try:
            payload = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            return {"event": "unknown"}
        if not isinstance(payload, dict):
            return {"event": "unknown"}
        event = str(payload.get("event", "unknown"))
        stream_sid = str(payload.get("streamSid", ""))
        call_sid = str(payload.get("callSid", ""))
        result: dict = {"event": event, "stream_sid": stream_sid, "call_sid": call_sid}
        if event == "start":
            start = payload.get("start") or {}
            fmt = start.get("mediaFormat") or {}
            result.update(
                {
                    "call_sid": str(start.get("callSid") or call_sid),
                    "from_number": str(start.get("from", "")),
                    "to_number": str(start.get("to", "")),
                    "sample_rate": int(start.get("sampleRate") or SAMPLE_RATE),
                    "encoding": str(fmt.get("encoding", "mulaw")),
                }
            )
            self.encoding = str(result["encoding"])
        elif event == "media":
            media = payload.get("media") or {}
            encoded = media.get("payload", "")
            mulaw = b""
            try:
                mulaw = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error):
                pass
            result.update(
                {
                    "mulaw": mulaw,
                    "pcm": mulaw if self.encoding == "pcm16" else mulaw_to_pcm16(mulaw),
                    "track": str(media.get("track", "inbound")),
                    "sequence": payload.get("sequence"),
                }
            )
        elif event == "dtmf":
            result["digit"] = str(payload.get("dtmf", {}).get("digit", ""))
        elif event == "mark":
            result["name"] = str(payload.get("mark", {}).get("name", ""))
        return result

    @staticmethod
    def media_message(mulaw: bytes, stream_sid: str) -> str:
        return json.dumps(
            {
                "event": "media",
                "streamSid": stream_sid,
                "media": {"payload": base64.b64encode(mulaw).decode("ascii")},
            }
        )

    @staticmethod
    def clear_message(stream_sid: str) -> str:
        """Stop queued outbound audio (barge-in / handoff)."""
        return json.dumps({"event": "clear", "streamSid": stream_sid})

    @staticmethod
    def mark_message(stream_sid: str, name: str) -> str:
        return json.dumps({"event": "mark", "streamSid": stream_sid, "mark": {"name": name}})


@dataclass
class VADConfig:
    frame_ms: int = 20
    sample_rate: int = SAMPLE_RATE
    silence_ms: int = 600  # end-of-utterance silence
    min_utterance_ms: int = 250  # ignore coughs / line noise
    max_utterance_ms: int = 15000  # safety cap per turn
    rms_threshold: int = 250  # PCM16 amplitude (~ -42 dBFS)

    @property
    def frame_bytes(self) -> int:
        return self.sample_rate * 2 * self.frame_ms // 1000


class UtteranceSegmenter:
    """Energy-based VAD that splits a continuous PCM16 stream into utterances.

    Tolerates short pauses inside speech (via trailing-silence buffering) and
    bounds memory with `max_utterance_ms`. `feed()` returns zero or more complete
    utterances; `flush()` returns any speech still buffered at stream end.
    """

    def __init__(self, config: VADConfig | None = None):
        self.config = config or VADConfig()
        self._leftover = b""
        self._pending = bytearray()
        self._trailing_silence = bytearray()
        self._voiced_ms = 0
        self._silence_ms = 0
        self._active = False

    @property
    def voiced(self) -> bool:
        """True while the current frame contains speech (used for barge-in)."""
        return self._active and self._silence_ms < self.config.silence_ms

    @staticmethod
    def _rms(pcm: bytes) -> float:
        if not pcm:
            return 0.0
        samples = array("h")
        samples.frombytes(pcm)
        return math.sqrt(sum(s * s for s in samples) / len(samples))

    def _emit(self) -> bytes:
        utterance = bytes(self._pending)
        self._pending.clear()
        self._trailing_silence.clear()
        self._voiced_ms = 0
        self._silence_ms = 0
        self._active = False
        return utterance

    def feed(self, pcm: bytes) -> list[bytes]:
        cfg = self.config
        buf = self._leftover + pcm
        size = cfg.frame_bytes
        utterances: list[bytes] = []
        for i in range(0, len(buf) - len(buf) % size, size):
            frame = buf[i : i + size]
            voiced = self._rms(frame) >= cfg.rms_threshold
            if voiced:
                self._pending += self._trailing_silence
                self._trailing_silence.clear()
                self._pending += frame
                self._voiced_ms += cfg.frame_ms
                self._silence_ms = 0
                self._active = True
                if self._voiced_ms >= cfg.max_utterance_ms:
                    utterances.append(self._emit())
            elif self._active:
                self._silence_ms += cfg.frame_ms
                self._trailing_silence += frame
                if self._silence_ms >= cfg.silence_ms:
                    if self._voiced_ms >= cfg.min_utterance_ms:
                        utterances.append(self._emit())
                    else:
                        self._emit()
        self._leftover = buf[len(buf) - len(buf) % size :]
        max_bytes = cfg.sample_rate * 2 * cfg.max_utterance_ms // 1000
        if len(self._pending) > max_bytes:
            utterances.append(self._emit())
        return utterances

    def flush(self) -> bytes | None:
        if self._active and self._voiced_ms >= self.config.min_utterance_ms:
            return self._emit()
        self._emit()
        return None
