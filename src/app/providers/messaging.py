"""Messaging adapters — SMS / WhatsApp.

`MessagingPlaceholder` is the offline placeholder (`MESSAGING_PROVIDER=placeholder_twilio`).
`TwilioMessagingAdapter` is the real Twilio REST implementation for SMS and
WhatsApp messages (`MESSAGING_PROVIDER=twilio`).

.env config:
    MESSAGING_PROVIDER=twilio
    TWILIO_ACCOUNT_SID=ACxxxxxxxx
    TWILIO_AUTH_TOKEN=your_auth_token
    TWILIO_PHONE_NUMBER=+14155550100
    TWILIO_WHATSAPP_NUMBER=+14155238886        # optional; defaults to TWILIO_PHONE_NUMBER
    TWILIO_WHATSAPP_MESSAGING_SERVICE_SID=MG...  # optional; overrides From for WhatsApp
    SMS_PROVIDER_BASE_URL=                     # optional Twilio API base override
"""

import base64

import httpx

from .base import MessagingProvider, ProviderError
from .http import client_scope

# ---- TEMPLATES ----
TEMPLATES = {
    "hi": "नमस्ते, आपका अपॉइंटमेंट {doctor} के साथ {date} {time} कन्फर्म है। कोड: {code}",
    "en": "Hello, your appointment with {doctor} on {date} at {time} is confirmed. Code: {code}",
}


# ---- Vendor-agnostic placeholder (original) ----
class MessagingPlaceholder(MessagingProvider):
    """Placeholder messaging adapter — keep for backward compatibility."""

    def __init__(
        self,
        sms_token: str = "",
        wa_token: str = "",
        wa_phone_id: str = "",
        twilio_waba_sid: str = "",
        twilio_wam_sid: str = "",
        **kwargs,
    ):
        self.sms_token = sms_token
        self.wa_token = wa_token
        self.wa_phone_id = wa_phone_id
        self.twilio_waba_sid = twilio_waba_sid
        self.twilio_wam_sid = twilio_wam_sid

    def render(self, lang: str, **kwargs) -> str:
        return TEMPLATES.get(lang, TEMPLATES["en"]).format(**kwargs)

    async def send_sms(self, to: str, text: str, lang: str) -> str:
        # PLACEHOLDER: no network call
        return "placeholder_sms_id"

    async def send_whatsapp(self, to: str, text: str, lang: str) -> str:
        # PLACEHOLDER: no network call
        return "placeholder_wa_id"


# ---- Twilio adapter (real REST: SMS + WhatsApp) ----
class TwilioMessagingAdapter(MessagingProvider):
    """Twilio SMS / WhatsApp adapter using the Messages REST API.

    SMS:      POST {base}/2010-04-01/Accounts/{AccountSid}/Messages.json
              Basic auth (AccountSid:AuthToken), form `From`, `To`, `Body`.
    WhatsApp: same endpoint; `From=whatsapp:<number>` (or `MessagingServiceSid`)
              and `To=whatsapp:<E.164>`.
    """

    DEFAULT_BASE_URL = "https://api.twilio.com"

    def __init__(
        self,
        account_sid: str = "",
        auth_token: str = "",
        from_number: str = "",
        wa_from: str = "",
        wa_phone_id: str = "",
        twilio_waba_sid: str = "",
        twilio_wam_sid: str = "",
        sms_token: str = "",
        wa_token: str = "",
        base_url: str = "",
        timeout_s: float = 20.0,
        client: httpx.AsyncClient | None = None,
    ):
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number
        self.wa_from = wa_from
        self.wa_phone_id = wa_phone_id
        self.twilio_waba_sid = twilio_waba_sid  # WhatsApp Business Account SID
        self.twilio_wam_sid = twilio_wam_sid  # WhatsApp Messaging Service SID
        self.sms_token = sms_token
        self.wa_token = wa_token
        self.base_url = (base_url or self.DEFAULT_BASE_URL).rstrip("/")
        self.timeout_s = timeout_s
        self._client = client

    def render(self, lang: str, **kwargs) -> str:
        return TEMPLATES.get(lang, TEMPLATES["en"]).format(**kwargs)

    def _messages_url(self) -> str:
        if not self.account_sid:
            raise ProviderError("TWILIO_ACCOUNT_SID is not configured")
        return f"{self.base_url}/2010-04-01/Accounts/{self.account_sid}/Messages.json"

    async def _send(self, data: dict[str, str]) -> str:
        if not self.auth_token:
            raise ProviderError("TWILIO_AUTH_TOKEN is not configured")
        url = self._messages_url()
        credentials = base64.b64encode(f"{self.account_sid}:{self.auth_token}".encode()).decode()
        headers = {"Authorization": f"Basic {credentials}"}
        try:
            async with client_scope(self._client, self.timeout_s) as client:
                response = await client.post(url, data=data, headers=headers)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Twilio request failed ({type(exc).__name__})") from None
        if response.status_code >= 400:
            raise ProviderError(f"Twilio messaging failed: HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError:
            raise ProviderError("Twilio returned a non-JSON response") from None
        sid = payload.get("sid") if isinstance(payload, dict) else None
        if not isinstance(sid, str) or not sid:
            raise ProviderError("Twilio response is missing sid")
        return sid

    async def send_sms(self, to: str, text: str, lang: str) -> str:
        if not self.from_number:
            raise ProviderError("TWILIO_PHONE_NUMBER is not configured")
        return await self._send({"From": self.from_number, "To": to, "Body": text})

    @staticmethod
    def _whatsapp_address(value: str) -> str:
        return value if value.startswith("whatsapp:") else f"whatsapp:{value}"

    async def send_whatsapp(self, to: str, text: str, lang: str) -> str:
        data: dict[str, str] = {"To": self._whatsapp_address(to), "Body": text}
        if self.twilio_wam_sid:
            data["MessagingServiceSid"] = self.twilio_wam_sid
        else:
            sender = self.wa_from or self.from_number
            if not sender:
                raise ProviderError(
                    "TWILIO_WHATSAPP_NUMBER or TWILIO_PHONE_NUMBER is not configured"
                )
            data["From"] = self._whatsapp_address(sender)
        return await self._send(data)


# Backwards-compatible alias for code importing the old placeholder class name.
TwilioMessagingPlaceholder = TwilioMessagingAdapter
