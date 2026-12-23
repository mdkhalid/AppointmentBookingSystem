"""Messaging adapters — Twilio SMS / WhatsApp (placeholder implementations).

Placeholders (MessagingPlaceholder / TwilioMessagingPlaceholder) implement
the `MessagingProvider` interface and read credentials from `.env`. Real
adapters swap in the corresponding SDK / REST calls.

.env config:
    MESSAGING_PROVIDER=twilio          # placeholder_twilio | twilio
    SMS_AUTH_TOKEN=your_sms_token      # from Twilio
    WHATSAPP_ACCESS_TOKEN=your_wa_token # from Twilio
    WHATSAPP_PHONE_NUMBER_ID=your_wapid # from Twilio
    TWILIO_WHATSAPP_BUSINESS_ACCOUNT_SID=your_wabasid
    TWILIO_WHATSAPP_MESSAGING_SERVICE_SID=your_wamsid
"""

from .base import MessagingProvider

# ---- TEMPLATES ----
TEMPLATES = {
    "hi": "नमस्ते, आपका अपॉइंटमेंट {doctor} के साथ {date} {time} कन्फर्म है। कोड: {code}",
    "en": "Hello, your appointment with {doctor} on {date} at {time} is confirmed. Code: {code}",
}


# ---- Vendor-agnostic placeholder (original) ----
class MessagingPlaceholder(MessagingProvider):
    """Placeholder messaging adapter — keep for backward compatibility.

    Use `TwilioMessagingPlaceholder` for Twilio REST wiring.
    """

    def __init__(
        self,
        sms_token: str,
        wa_token: str,
        wa_phone_id: str,
        twilio_waba_sid: str = "",
        twilio_wam_sid: str = "",
    ):
        self.sms_token = sms_token  # PLACEHOLDER: settings.sms_auth_token
        self.wa_token = wa_token  # PLACEHOLDER: settings.whatsapp_access_token
        self.wa_phone_id = wa_phone_id  # PLACEHOLDER: settings.whatsapp_phone_number_id
        self.twilio_waba_sid = twilio_waba_sid
        self.twilio_wam_sid = twilio_wam_sid

    def render(self, lang: str, **kwargs) -> str:
        return TEMPLATES.get(lang, TEMPLATES["en"]).format(**kwargs)

    async def send_sms(self, to: str, text: str, lang: str) -> str:
        # PLACEHOLDER: POST to SMS provider with auth from .env
        return "placeholder_sms_id"

    async def send_whatsapp(self, to: str, text: str, lang: str) -> str:
        # PLACEHOLDER: POST https://graph.facebook.com/vXX/{wa_phone_id}/messages
        # headers={"Authorization": f"Bearer {self.wa_token}"}
        return "placeholder_wa_id"


# ---- Twilio adapter (placeholder — REST calls not wired yet) ----
class TwilioMessagingPlaceholder(MessagingProvider):
    """Twilio SMS / WhatsApp placeholder adapter.

    Reads credentials from .env:
    - sms_token: SMS auth token (from Twilio)
    - wa_token: WhatsApp access token (from Twilio)
    - wa_phone_id: WhatsApp phone number ID (from Twilio)

    Real implementation would use:
      - twilio.rest.Client for SMS
      - twilio.rest.Client.messages.create for WhatsApp
    """

    def __init__(
        self,
        sms_token: str,
        wa_token: str,
        wa_phone_id: str,
        twilio_waba_sid: str = "",
        twilio_wam_sid: str = "",
    ):
        self.sms_token = sms_token  # PLACEHOLDER: settings.sms_auth_token
        self.wa_token = wa_token  # PLACEHOLDER: settings.whatsapp_access_token
        self.wa_phone_id = wa_phone_id  # PLACEHOLDER: settings.whatsapp_phone_number_id
        self.twilio_waba_sid = twilio_waba_sid  # WA Business Account SID
        self.twilio_wam_sid = twilio_wam_sid  # WA Messaging Service SID

    def render(self, lang: str, **kwargs) -> str:
        return TEMPLATES.get(lang, TEMPLATES["en"]).format(**kwargs)

    async def send_sms(self, to: str, text: str, lang: str) -> str:
        # PLACEHOLDER: POST to Twilio SMS API
        # POST https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json
        # Form parameters:
        #   From=twilio_phone_number (from .env TWILIO_PHONE_NUMBER)
        #   To=<to parameter>
        #   Body=<text parameter>
        # Auth: Basic <base64 encoded 'AC{sid}:{auth_token}'>
        return "placeholder_sms_id"

    async def send_whatsapp(self, to: str, text: str, lang: str) -> str:
        # PLACEHOLDER: POST to Twilio WhatsApp API
        # POST https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json
        # Form parameters (form-encoded):
        #   From=whatsapp:+14155238886 (your Twilio WhatsApp-enabled number)
        #   To=whatsapp:<to> (E.164 format, e.g. +919876543210)
        #   Body=<text parameter>
        # Optional: MediaUrl for image/multi-media messages
        return "placeholder_wa_id"
