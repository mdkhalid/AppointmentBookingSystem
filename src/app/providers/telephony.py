"""Telephony adapters — Twilio (real REST/TwiML) and offline placeholders.

`TwilioTelephonyAdapter` (`TELEPHONY_PROVIDER=twilio`):
- `answer()` returns TwiML that connects the inbound call to the media
  WebSocket (`<Connect><Stream url=.../></Connect>`).
- `start_audio_stream()`, `end_call()` and `transfer_to_human()` update the
  live call through the Twilio Calls REST API.

`TwilioPlaceholder` / `ExotelPlaceholder` make no network calls and remain the
default for local development/tests.
"""

from urllib.parse import quote
from xml.sax.saxutils import escape, quoteattr

import httpx

from .base import ProviderError, TelephonyProvider
from .http import client_scope


class TwilioPlaceholder(TelephonyProvider):
    """Placeholder telephony adapter — keep for backward compatibility."""

    def __init__(
        self,
        account_sid: str,
        auth_token: str,
        from_number: str,
        **kwargs,
    ):
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number

    async def answer(self, call_sid: str, ws_url: str = "") -> dict:
        return {"call_sid": call_sid, "action": "answer", "provider": "twilio"}

    async def start_audio_stream(self, call_sid: str, ws_url: str) -> dict:
        return {"call_sid": call_sid, "stream_url": ws_url, "status": "placeholder"}

    async def end_call(self, call_sid: str) -> None:
        return None

    async def transfer_to_human(self, call_sid: str, target_number: str, summary: str) -> None:
        return None

    async def start_recording(self, call_sid: str) -> str:
        return ""


class TwilioTelephonyAdapter(TelephonyProvider):
    """Real Twilio Voice adapter (TwiML + Calls REST API).

    .env config:
        TELEPHONY_PROVIDER=twilio
        TWILIO_ACCOUNT_SID=ACxxxxxxxx
        TWILIO_AUTH_TOKEN=your_auth_token
        TWILIO_PHONE_NUMBER=+14155550100
        TWILIO_BASE_URL=            # optional API base override (default https://api.twilio.com)
    """

    DEFAULT_BASE_URL = "https://api.twilio.com"

    def __init__(
        self,
        account_sid: str = "",
        auth_token: str = "",
        from_number: str = "",
        base_url: str = "",
        timeout_s: float = 20.0,
        client: httpx.AsyncClient | None = None,
        **kwargs,
    ):
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number
        self.base_url = (base_url or self.DEFAULT_BASE_URL).rstrip("/")
        self.timeout_s = timeout_s
        self._client = client

    @staticmethod
    def _twiml(inner: str) -> str:
        return f'<?xml version="1.0" encoding="UTF-8"?><Response>{inner}</Response>'

    @staticmethod
    def _stream_twiml(ws_url: str) -> str:
        return TwilioTelephonyAdapter._twiml(
            f"<Connect><Stream url={quoteattr(ws_url)} /></Connect>"
        )

    def _call_url(self, call_sid: str) -> str:
        if not self.account_sid:
            raise ProviderError("TWILIO_ACCOUNT_SID is not configured")
        return (
            f"{self.base_url}/2010-04-01/Accounts/{quote(self.account_sid, safe='')}"
            f"/Calls/{quote(call_sid, safe='')}.json"
        )

    def _recordings_url(self, call_sid: str) -> str:
        return self._call_url(call_sid)[:-5] + "/Recordings.json"

    async def _post(self, url: str, data: dict[str, str]) -> dict:
        if not self.auth_token:
            raise ProviderError("TWILIO_AUTH_TOKEN is not configured")
        auth = httpx.BasicAuth(self.account_sid, self.auth_token)
        try:
            async with client_scope(self._client, self.timeout_s) as client:
                response = await client.post(url, data=data, auth=auth)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Twilio request failed ({type(exc).__name__})") from None
        if response.status_code >= 400:
            raise ProviderError(f"Twilio request failed: HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError:
            return {}
        return payload if isinstance(payload, dict) else {}

    async def _update_call(self, call_sid: str, data: dict[str, str]) -> dict:
        return await self._post(self._call_url(call_sid), data)

    async def start_recording(self, call_sid: str) -> str:
        """Start a consented call recording via Twilio's Recordings REST API."""
        payload = await self._post(self._recordings_url(call_sid), {})
        sid = payload.get("sid") if isinstance(payload, dict) else None
        if not isinstance(sid, str) or not sid:
            raise ProviderError("Twilio Recordings response is missing sid")
        return (
            f"{self.base_url}/2010-04-01/Accounts/{quote(self.account_sid, safe='')}"
            f"/Calls/{quote(call_sid, safe='')}/Recordings/{quote(sid, safe='')}"
        )

    async def answer(self, call_sid: str, ws_url: str = "") -> dict:
        """Return TwiML instructing Twilio to stream call audio to `ws_url`."""
        if not ws_url:
            raise ProviderError("ws_url is required for Twilio Media Streams")
        return {
            "call_sid": call_sid,
            "provider": "twilio",
            "content_type": "application/xml",
            "body": self._stream_twiml(ws_url),
        }

    async def start_audio_stream(self, call_sid: str, ws_url: str) -> dict:
        await self._update_call(call_sid, {"Twiml": self._stream_twiml(ws_url)})
        return {"call_sid": call_sid, "stream_url": ws_url, "status": "updated"}

    async def end_call(self, call_sid: str) -> None:
        await self._update_call(call_sid, {"Status": "completed"})

    async def transfer_to_human(self, call_sid: str, target_number: str, summary: str) -> None:
        twiml = self._twiml(
            f"<Say>Connecting you to our team.</Say><Dial>{escape(target_number)}</Dial>"
        )
        await self._update_call(call_sid, {"Twiml": twiml})


class ExotelPlaceholder(TelephonyProvider):
    """India-first alternative (placeholder — no network calls yet)."""

    def __init__(self, api_key: str, api_token: str, **kwargs):
        self.api_key = api_key
        self.api_token = api_token

    async def answer(self, call_sid: str, ws_url: str = "") -> dict:
        return {"call_sid": call_sid, "action": "answer", "provider": "exotel"}

    async def start_audio_stream(self, call_sid: str, ws_url: str) -> dict:
        return {"call_sid": call_sid, "stream_url": ws_url, "status": "placeholder"}

    async def end_call(self, call_sid: str) -> None:
        return None

    async def transfer_to_human(self, call_sid: str, target_number: str, summary: str) -> None:
        return None

    async def start_recording(self, call_sid: str) -> str:
        return ""


# Backwards-compatible alias for code importing the old placeholder class name.
TwilioTelephonyPlaceholder = TwilioPlaceholder
