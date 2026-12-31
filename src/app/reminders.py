"""Outbound reminders & confirmation IVR for ClinicAI.

Sends SMS/WhatsApp reminders for upcoming confirmed appointments and handles
digit input from a confirmation IVR (1 = confirm, 2 = cancel).

.env config (via MESSAGING_PROVIDER / get_messaging()):
  - placeholder_twilio: no real messages are sent
  - twilio: real SMS delivery through Twilio REST
"""

import logging
from datetime import UTC, datetime, timedelta

from .core.availability import clinic_tz
from .core.models import Appointment
from .core.repository import Repository
from .providers.factory import get_messaging

logger = logging.getLogger(__name__)

REMINDER_HOURS_BEFORE = (24, 2, 1)

TEMPLATES = {
    "hi": (
        "नमस्ते {patient_name}, आपका अपॉइंटमेंट {doctor} के साथ "
        "{date} {time} है। कन्फर्मेशन कोड: {code}. "
        "कन्फर्म करने के लिए दबाएं 1, रद्द करने के लिए दबाएं 2।"
    ),
    "en": (
        "Hello {patient_name}, your appointment with {doctor} "
        "on {date} at {time}. Confirmation code: {code}. "
        "Press 1 to confirm, Press 2 to cancel."
    ),
}


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _local_start(appointment: Appointment, tenant_timezone: str | None) -> datetime:
    starts_at = _as_utc(appointment.starts_at)
    return starts_at.astimezone(clinic_tz(tenant_timezone or "UTC"))


async def send_appointment_reminder(
    tenant_id: str,
    appointment: Appointment,
    days_before: int = 1,
    repo: Repository | None = None,
    now: datetime | None = None,
) -> bool:
    """Send a reminder for an appointment due within `days_before` days.

    Returns True when the messaging provider accepted the reminder, False when
    the appointment is outside the reminder window or delivery failed.
    """
    current = _as_utc(now or datetime.now(UTC))
    starts_at = _as_utc(appointment.starts_at)
    if starts_at <= current or starts_at - current > timedelta(days=days_before):
        return False

    # Dedupe: never remind the same appointment twice for the same window.
    idem_key = f"reminder:{appointment.id}:{days_before}"
    if repo is not None and repo.get_idempotency(tenant_id, idem_key):
        return False

    tenant = repo.get_tenant(tenant_id) if repo else None
    doctor = repo.get_doctor(tenant_id, appointment.doctor_id) if repo else None
    local_start = _local_start(appointment, tenant.timezone if tenant else None)
    lang = appointment.language or "en"
    template = TEMPLATES.get(lang, TEMPLATES["en"])
    rendered = template.format(
        patient_name=appointment.patient_name or "Patient",
        doctor=doctor.name if doctor else appointment.doctor_id,
        date=local_start.strftime("%d %b %Y"),
        time=local_start.strftime("%I:%M %p"),
        code=appointment.confirmation_code,
    )

    try:
        messaging = get_messaging()
        await messaging.send_sms(to=appointment.patient_phone, text=rendered, lang=lang)
        if repo is not None:
            repo.set_idempotency(
                tenant_id, idem_key, {"sent": True, "appointment_id": appointment.id}
            )
        return True
    except Exception:
        logger.exception("Failed to send reminder for appointment %s", appointment.id)
        return False


async def send_confirmation_request(
    call_id: str,
    tenant_id: str,
    patient_phone: str,
    language: str = "en",
    confirmation_code: str = "",
) -> dict | None:
    """Send a confirmation SMS with the appointment code. Returns details or None."""
    if not patient_phone:
        return None
    if language == "hi":
        template = (
            "नमस्ते, आपके अपॉइंटमेंट के लिए कन्फर्मेशन कोड: {code}. "
            "कन्फर्म करने के लिए 1 दबाएं, रद्द करने के लिए 2 दबाएं।"
        )
    else:
        template = (
            "Hello, your appointment confirmation code is: {code}. "
            "Press 1 to confirm, Press 2 to cancel."
        )
    text = template.format(code=confirmation_code)
    try:
        messaging = get_messaging()
        await messaging.send_sms(to=patient_phone, text=text, lang=language)
        return {"call_id": call_id, "tenant_id": tenant_id, "phone": patient_phone, "text": text}
    except Exception:
        logger.exception("Failed to send confirmation request for call %s", call_id)
        return None


async def check_and_send_reminders(
    tenant_id: str, repo: Repository, now: datetime | None = None
) -> dict:
    """Send reminders for confirmed appointments due within the reminder window.

    Intended to be triggered by a scheduler/cron endpoint.
    """
    reminders_sent = 0
    for appointment in repo.list_appointments(tenant_id):
        if appointment.status != "confirmed":
            continue
        if await send_appointment_reminder(
            tenant_id, appointment, days_before=1, repo=repo, now=now
        ):
            reminders_sent += 1
    return {"reminders_sent": reminders_sent, "confirmations_requested": 0}


async def handle_confirmation_ivr(call_id: str, digits: str, repo: Repository) -> dict:
    """Handle IVR confirmation/cancel input from a voice call.

    Args:
        call_id: The call record ID
        digits: The digit pressed by the patient ("1" = confirm, "2" = cancel)
        repo: Repository for updating call records
    """
    call = repo.get_call(call_id)
    if not call:
        return {"error": "call_not_found", "outcome": "not_found"}

    if digits == "1":
        call.outcome = "confirmed"
        call.intent = "confirm"
        repo.add_call(call)
        return {
            "outcome": "confirmed",
            "message": "Your appointment is confirmed. We'll see you there!",
            "next_action": "hangup",
        }
    if digits == "2":
        call.outcome = "cancelled"
        call.intent = "cancel"
        repo.add_call(call)
        return {
            "outcome": "cancelled",
            "message": "Your appointment has been cancelled. Is there anything else I can help you with?",
            "next_action": "hangup",
        }
    return {
        "outcome": "invalid_input",
        "message": "I'm sorry, I didn't understand that. Press 1 to confirm or 2 to cancel.",
        "next_action": "repeat_ivr",
    }
