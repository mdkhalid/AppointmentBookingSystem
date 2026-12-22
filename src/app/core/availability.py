"""Availability engine — builds, filters and ranks bookable slots (LLD §5.4.1)."""
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .models import Doctor, Slot, Tenant
from .repository import Repository

# Fallback for Windows hosts without the tzdata package installed.
_TZ_FALLBACK = {"Asia/Kolkata": timezone(timedelta(hours=5, minutes=30))}


def clinic_tz(name: str):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, KeyError):
        return _TZ_FALLBACK.get(name, timezone.utc)


def now_local(tenant: Tenant) -> datetime:
    return datetime.now(clinic_tz(tenant.timezone))


def _parse_hhmm(value: str) -> time:
    hh, mm = map(int, value.split(":"))
    return time(hh, mm)


def _day_label(day: date, today: date, lang: str) -> str:
    delta = (day - today).days
    if lang == "hi":
        words = {0: "आज", 1: "कल", 2: "परसों"}
        return words.get(delta, day.strftime("%d %B"))
    words = {0: "Today", 1: "Tomorrow", 2: "Day after tomorrow"}
    return words.get(delta, day.strftime("%d %B"))


def _time_label(t: time, lang: str) -> str:
    h, m = t.hour, t.minute
    if lang == "hi":
        part = "सुबह" if h < 12 else "दोपहर" if h < 16 else "शाम" if h < 19 else "रात"
        h12 = h % 12 or 12
        return f"{part} {h12}" + (f" {m:02d}" if m else "") + " बजे"
    h12 = h % 12 or 12
    suffix = "AM" if h < 12 else "PM"
    return f"{h12}:{m:02d} {suffix}" if m else f"{h12} {suffix}"


def _make_label(slot_dt: datetime, doctor: Doctor, lang: str, today_local: date) -> str:
    label = f"{_day_label(slot_dt.date(), today_local, lang)} {_time_label(slot_dt.time(), lang)}"
    return f"{label} ({doctor.name})" if lang == "hi" else f"{label} with {doctor.name}"


def format_slot(slot_dt: datetime, doctor: Doctor, lang: str, today_local: date) -> Slot:
    utc = slot_dt.astimezone(timezone.utc)
    return Slot(
        starts_at=utc,
        doctor_id=doctor.id,
        doctor_name=doctor.name,
        label_hi=_make_label(slot_dt, doctor, "hi", today_local),
        label_en=_make_label(slot_dt, doctor, "en", today_local),
        iso=utc.isoformat(),
    )


def get_slots(repo: Repository, tenant: Tenant, day: date,
              doctor_id: Optional[str] = None, preferred_time: Optional[str] = None,
              lang: str = "hi", limit: int = 3) -> list[Slot]:
    """Return up to `limit` free slots ranked by proximity to preferred_time."""
    tz = clinic_tz(tenant.timezone)
    local_now = now_local(tenant)
    today_local = local_now.date()

    doctors = ([repo.get_doctor(tenant.id, doctor_id)] if doctor_id else repo.list_doctors(tenant.id))
    doctors = [d for d in doctors if d is not None]
    if not doctors:
        return []

    hours = [h for h in repo.list_working_hours(tenant.id) if h.weekday == day.weekday()]
    blackouts = repo.list_blackouts(tenant.id,
                                    datetime.combine(day, time.min, tzinfo=tz).astimezone(timezone.utc),
                                    datetime.combine(day, time.max, tzinfo=tz).astimezone(timezone.utc))
    day_start = datetime.combine(day, time.min, tzinfo=tz).astimezone(timezone.utc)
    booked = {(a.doctor_id, a.starts_at.astimezone(timezone.utc))
              for a in repo.list_appointments(tenant.id, start=day_start)
              if a.status == "confirmed"}

    pref = _parse_hhmm(preferred_time) if preferred_time else None
    candidates: list[tuple[int, Slot]] = []
    step = timedelta(minutes=tenant.slot_minutes)

    for doc in doctors:
        applicable = [h for h in hours if h.doctor_id is None or h.doctor_id == doc.id]
        for h in applicable:
            cur = datetime.combine(day, _parse_hhmm(h.start_time), tzinfo=tz)
            end = datetime.combine(day, _parse_hhmm(h.end_time), tzinfo=tz)
            while cur + step <= end:
                utc = cur.astimezone(timezone.utc)
                if utc > datetime.now(timezone.utc) and (doc.id, utc) not in booked and not any(
                    b.starts_at <= utc < b.ends_at and (b.doctor_id is None or b.doctor_id == doc.id)
                    for b in blackouts
                ):
                    minutes = cur.hour * 60 + cur.minute
                    distance = abs(minutes - (pref.hour * 60 + pref.minute)) if pref else minutes
                    candidates.append((distance, format_slot(cur, doc, lang, today_local)))
                cur += step

    candidates.sort(key=lambda x: (x[0], x[1].starts_at))
    return [slot for _, slot in candidates[:limit]]
