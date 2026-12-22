"""PLACEHOLDER messaging adapter (Twilio SMS / Meta WhatsApp Business API)."""
from .base import MessagingProvider

TEMPLATES = {
    "hi": "नमस्ते, आपका अपॉइंटमेंट {doctor} के साथ {date} {time} कन्फर्म है। कोड: {code}",
    "en": "Hello, your appointment with {doctor} on {date} at {time} is confirmed. Code: {code}",
}


class MessagingPlaceholder(MessagingProvider):
    def __init__(self, sms_token: str, wa_token: str, wa_phone_id: str):
        self.sms_token = sms_token     # PLACEHOLDER: settings.sms_auth_token
        self.wa_token = wa_token       # PLACEHOLDER: settings.whatsapp_access_token
        self.wa_phone_id = wa_phone_id # PLACEHOLDER: settings.whatsapp_phone_number_id

    def render(self, lang: str, **kwargs) -> str:
        return TEMPLATES.get(lang, TEMPLATES["en"]).format(**kwargs)

    async def send_sms(self, to: str, text: str, lang: str) -> str:
        # PLACEHOLDER: POST to SMS provider with auth from .env
        return "placeholder_sms_id"

    async def send_whatsapp(self, to: str, text: str, lang: str) -> str:
        # PLACEHOLDER: POST https://graph.facebook.com/vXX/{wa_phone_id}/messages
        # headers={"Authorization": f"Bearer {self.wa_token}"}
        return "placeholder_wa_id"
