"""PLACEHOLDER telephony adapters (Twilio / Exotel).

No live calls are made. Replace the `...` bodies with provider SDK / REST calls
using keys loaded from `.env` via `src.app.config.settings`.
"""
from .base import TelephonyProvider


class TwilioPlaceholder(TelephonyProvider):
    """Real calls would use Twilio REST + <Connect><Stream url="wss://..."/></Connect>."""

    def __init__(self, account_sid: str, auth_token: str, from_number: str):
        self.account_sid = account_sid   # PLACEHOLDER: from settings.twilio_account_sid
        self.auth_token = auth_token     # PLACEHOLDER: from settings.twilio_auth_token
        self.from_number = from_number   # PLACEHOLDER: from settings.twilio_phone_number

    async def answer(self, call_sid: str) -> dict:
        # PLACEHOLDER: return TwiML / XML that opens the media WebSocket
        # <Response><Connect><Stream url="wss://api.example.com/ws/call/{call_sid}"/></Connect></Response>
        return {"call_sid": call_sid, "action": "answer", "provider": "twilio"}

    async def start_audio_stream(self, call_sid: str, ws_url: str) -> dict:
        # PLACEHOLDER: attach WebSocket stream to the live call
        return {"call_sid": call_sid, "stream_url": ws_url, "status": "placeholder"}

    async def end_call(self, call_sid: str) -> None:
        # PLACEHOLDER: POST https://api.twilio.com/2010-04-01/Accounts/{SID}/Calls/{call_sid}.json
        # data={"Status": "completed"}, auth=(account_sid, auth_token)
        return None

    async def transfer_to_human(self, call_sid: str, target_number: str, summary: str) -> None:
        # PLACEHOLDER: <Dial>{target_number}</Dial> + publish summary to staff UI
        return None


class ExotelPlaceholder(TelephonyProvider):
    """India-first alternative with strong Hindi ASR/TTS support."""

    def __init__(self, api_key: str, api_token: str):
        self.api_key = api_key       # PLACEHOLDER: settings.exotel_api_key
        self.api_token = api_token   # PLACEHOLDER: settings.exotel_api_token

    async def answer(self, call_sid: str) -> dict:
        # PLACEHOLDER: Exotel app / passthru applet response
        return {"call_sid": call_sid, "action": "answer", "provider": "exotel"}

    async def start_audio_stream(self, call_sid: str, ws_url: str) -> dict:
        return {"call_sid": call_sid, "stream_url": ws_url, "status": "placeholder"}

    async def end_call(self, call_sid: str) -> None:
        return None

    async def transfer_to_human(self, call_sid: str, target_number: str, summary: str) -> None:
        return None
