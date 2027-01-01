"""Patient self-service 'My history' web portal (doc 10 A10.3).

The signed, short-lived link is the authentication: no staff bearer token, no
password. `GET /portal/history?token=<portal_jwt>` verifies the token and renders
the patient's appointments, call history and appointment change trail in Hindi
or English. Tokens are phone- and tenant-scoped and cannot be used as API tokens.
"""

import html
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse

from ..config import settings
from ..core.booking import BookingService
from ..core.errors import NotFoundError
from ..core.security import TokenError, decode_portal_token
from .deps import get_booking, get_repo

router = APIRouter(tags=["Patient Portal"])

COPY = {
    "en": {
        "title": "My History — ClinicAI",
        "patient": "Patient",
        "appointments": "Appointments",
        "calls": "Call History",
        "events": "Change Trail",
        "doctor": "Doctor",
        "time": "Time",
        "status": "Status",
        "code": "Code",
        "outcome": "Outcome",
        "intent": "Intent",
        "language": "Lang",
        "event": "Event",
        "actor": "Actor",
        "old": "Old",
        "new": "New",
        "empty": "No records yet.",
        "invalid": "This link is invalid or has expired. Request a new one from the clinic.",
    },
    "hi": {
        "title": "मेरा इतिहास — ClinicAI",
        "patient": "रोगी",
        "appointments": "अपॉइंटमेंट",
        "calls": "कॉल इतिहास",
        "events": "बदलाव का इतिहास",
        "doctor": "डॉक्टर",
        "time": "समय",
        "status": "स्थिति",
        "code": "कोड",
        "outcome": "परिणाम",
        "intent": "इरादा",
        "language": "भाषा",
        "event": "घटना",
        "actor": "कर्ता",
        "old": "पुराना",
        "new": "नया",
        "empty": "अभी कोई रिकॉर्ड नहीं है।",
        "invalid": "यह लिंक अमान्य है या समाप्त हो गया है। क्लिनिक से नया लिंक माँगें।",
    },
}


def _e(value) -> str:
    return html.escape(str(value or "—"), quote=True)


def _short_time(value) -> str:
    return str(value or "—")[:16].replace("T", " ")


def _table(headers: list[str], rows: list[list[str]], empty: str) -> str:
    if not rows:
        return f"<p class='muted'>{empty}</p>"
    head = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{_e(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


@router.get("/portal/history", response_class=HTMLResponse)
def patient_portal(
    token: str = Query(...),
    lang: str = Query("hi"),
    svc: BookingService = Depends(get_booking),
    repo=Depends(get_repo),
):
    lang = "hi" if lang.lower().startswith("hi") else "en"
    c = COPY[lang]
    secret = settings.portal_signing_secret
    if not secret:
        raise HTTPException(503, "Patient history portal is not configured")
    try:
        tenant_id, phone = decode_portal_token(token, secret)
    except TokenError as exc:
        raise HTTPException(401, f"{c['invalid']} ({exc})") from exc
    if not repo.get_tenant(tenant_id):
        raise NotFoundError("Tenant not found")
    data = svc.history(tenant_id, phone)
    patient = data["patient"]

    appt_rows = [
        [a["doctor_id"], _short_time(a["starts_at"]), a["status"], a["confirmation"]]
        for a in data["appointments"]
    ]
    call_rows = [
        [_short_time(x["at"]), x["language"], x["intent"], x["outcome"]] for x in data["calls"]
    ]
    event_rows = [
        [
            _short_time(e["at"]),
            e["type"],
            e["actor"],
            _short_time(e["old_starts_at"]),
            _short_time(e["new_starts_at"]),
        ]
        for e in data["events"]
    ]
    other_lang = "en" if lang == "hi" else "hi"
    switch = f"/portal/history?{urlencode({'token': token, 'lang': other_lang})}"
    switch_label = "English" if lang == "hi" else "हिंदी"

    return HTMLResponse(
        f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="robots" content="noindex, nofollow" />
<title>{_e(c["title"])}</title>
<style>
body{{font-family:system-ui,sans-serif;margin:0;background:#f5f7fb;color:#1c2738}}
main{{max-width:960px;margin:24px auto;padding:0 16px}}
header{{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}}
a.btn{{background:#2457c5;color:#fff;text-decoration:none;padding:8px 14px;border-radius:8px}}
section{{background:#fff;border-radius:12px;padding:16px 20px;margin:16px 0;box-shadow:0 1px 4px #dbe3ef}}
h2{{font-size:1.05rem;margin:0 0 12px}}
table{{width:100%;border-collapse:collapse;font-size:.9rem}}
th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid #e6ecf4}}
th{{color:#5a6b82;font-weight:600}}
.muted{{color:#6b7a90}}
.badge{{padding:3px 8px;border-radius:999px;background:#eaf0fb}}
</style></head><body><main>
<header><h1>{_e(c["title"])}</h1><a class="btn" href="{_e(switch)}">{_e(switch_label)}</a></header>
<section><h2>{_e(c["patient"])}</h2>
<p class="muted">{_e(patient["name"])} · {_e(patient["phone"])} · {_e(patient["preferred_lang"])}</p></section>
<section><h2>{_e(c["appointments"])}</h2>
{_table([c["doctor"], c["time"], c["status"], c["code"]], appt_rows, c["empty"])}</section>
<section><h2>{_e(c["calls"])}</h2>
{_table([c["time"], c["language"], c["intent"], c["outcome"]], call_rows, c["empty"])}</section>
<section><h2>{_e(c["events"])}</h2>
{_table([c["time"], c["event"], c["actor"], c["old"], c["new"]], event_rows, c["empty"])}</section>
</main></body></html>"""
    )
