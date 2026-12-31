"""Deterministic slot parsing (zero LLM tokens) for Hindi / English / Hinglish."""

import re
from datetime import date, timedelta

RELATIVE_DAYS = {"आज": 0, "today": 0, "kal": 1, "कल": 1, "tomorrow": 1, "परसों": 2, "day after": 2}
WEEKDAYS = {
    "सोमवार": 0,
    "monday": 0,
    "मंगलवार": 1,
    "tuesday": 1,
    "बुधवार": 2,
    "wednesday": 2,
    "गुरुवार": 3,
    "thursday": 3,
    "शुक्रवार": 4,
    "friday": 4,
    "शनिवार": 5,
    "saturday": 5,
    "रविवार": 6,
    "sunday": 6,
}
EVENING = {"शाम": 12, "evening": 12, "pm": 12, "sham": 12, "shaam": 12, "साँझ": 12}
TIME_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(बजे|baje|pm|am|o'clock)?\b", re.I)
PHONE_RE = re.compile(r"(?:\+91[\s-]?)?[6-9](?:\d[\s-]?){9}")


def parse_date(text: str, today: date | None = None) -> str | None:
    today = today or date.today()
    low = text.lower()
    for word, offset in RELATIVE_DAYS.items():
        if word in low:
            return (today + timedelta(days=offset)).isoformat()
    for word, wd in WEEKDAYS.items():
        if word in low:
            delta = (wd - today.weekday()) % 7 or 7
            return (today + timedelta(days=delta)).isoformat()
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b", text)
    if m:
        d, mo, y = map(int, m.groups())
        if y < 100:
            y += 2000
        return date(y, mo, d).isoformat()
    return None


def parse_time(text: str) -> str | None:
    low = text.lower()
    # Strip date tokens first so "01-01-2027" is not read as the time "01:00".
    low = re.sub(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", " ", low)
    m = TIME_RE.search(low)
    if not m:
        return None
    hour, minute, suffix = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "")
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    if any(k in low for k in EVENING) and hour < 12:
        hour += 12
    if suffix == "am" and hour == 12:
        hour = 0
    return f"{hour:02d}:{minute:02d}"


def parse_phone(text: str) -> str | None:
    m = PHONE_RE.search(text)
    if not m:
        return None
    digits = re.sub(r"\D", "", m.group(0))
    return "+91" + digits[-10:]


def extract_slots(text: str) -> dict:
    """Only unresolved fields go to the LLM."""
    return {
        "date": parse_date(text),
        "time": parse_time(text),
        "phone": parse_phone(text),
    }
