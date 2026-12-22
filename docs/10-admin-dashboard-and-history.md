# 10 — Admin Dashboard & User History

> This document answers three explicit requirements: **(1)** we do capture the caller's phone number (with consent), **(2)** there is a full admin dashboard panel, and **(3)** every user has a call history and an appointment-booking history — accessible to staff in the dashboard and to the patient by voice/SMS/web.

## 10.1 What we capture and why

| Data | Captured? | When | Purpose | Consent |
|------|-----------|------|---------|---------|
| **Phone number (caller ID)** | ✅ Yes | Automatically at call answer | Identify repeat patients, lookup bookings, send confirmation | Privacy notice in greeting; explicit consent before linking to a patient record |
| **Patient name** | ✅ Yes | During booking | Appointment record, confirmation | Asked after consent |
| **Language preference** | ✅ Yes | First utterance | Serve correct language next time | Implicit |
| **Call record** (time, duration, intent, outcome, language, cost, recording) | ✅ Yes | For every call | History, analytics, quality | Recorded only after consent notice |
| **Appointment record** (doctor, date, time, status) | ✅ Yes | On booking | History, reschedule/cancel, reminders | Confirmation consent |
| **Appointment audit trail** (created, rescheduled, cancelled, who/what) | ✅ Yes | On every change | History + dispute resolution | Same as appointment |
| **Medical details / symptoms** | ❌ No | — | Agent never stores or acts on medical info | Out of scope by design |

**Phone number is the patient identity key** (`patient_phone`, E.164 normalized). We do **not** require an app login — the phone itself is the identity, which fits low-literacy, phone-first users.

### Consent flow (spoken, bilingual)
```
Greeting + notice:
hi: "यह कॉल गुणवत्ता के लिए रिकॉर्ड की जा सकती है। क्या आप सहमत हैं?"
en: "This call may be recorded for quality. Do you agree?"
→ If yes: set calls.consent_at, collect name/phone.
→ If no: do not record; still allow booking with minimal data; mark consent_declined.
```

## 10.2 Data model additions

These extend the schema in LLD (doc 05).

```sql
-- Patient identity (deduped by phone; one row per phone per tenant)
CREATE TABLE patients (
  id             UUID PRIMARY KEY,
  tenant_id      UUID NOT NULL REFERENCES tenants(id),
  phone          TEXT NOT NULL,                      -- E.164, e.g. +9198xxxxx321
  name           TEXT,
  preferred_lang TEXT NOT NULL DEFAULT 'hi',
  consent_at     TIMESTAMPTZ,
  consent_declined BOOLEAN NOT NULL DEFAULT false,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, phone)
);
CREATE INDEX idx_patients_phone ON patients(tenant_id, phone);

-- Link calls to patients once identified
ALTER TABLE calls ADD COLUMN patient_id UUID REFERENCES patients(id);
ALTER TABLE calls ADD COLUMN consent_at TIMESTAMPTZ;
ALTER TABLE calls ADD COLUMN consent_declined BOOLEAN NOT NULL DEFAULT false;
CREATE INDEX idx_calls_patient ON calls(tenant_id, patient_id, created_at DESC);

-- Immutable appointment change log (full history)
CREATE TABLE appointment_events (
  id              UUID PRIMARY KEY,
  tenant_id       UUID NOT NULL REFERENCES tenants(id),
  appointment_id  UUID NOT NULL REFERENCES appointments(id),
  patient_id      UUID REFERENCES patients(id),
  event_type      TEXT NOT NULL,   -- created|rescheduled|cancelled|completed|no_show|confirmed
  old_starts_at   TIMESTAMPTZ,
  new_starts_at   TIMESTAMPTZ,
  actor           TEXT NOT NULL,   -- voice_agent|patient|staff|system
  call_id         TEXT,
  metadata        JSONB,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_appt_events_appt ON appointment_events(tenant_id, appointment_id, created_at);
CREATE INDEX idx_appt_events_patient ON appointment_events(tenant_id, patient_id, created_at DESC);

-- Link appointments to patients
ALTER TABLE appointments ADD COLUMN patient_id UUID REFERENCES patients(id);
CREATE INDEX idx_appt_patient ON appointments(tenant_id, patient_id, starts_at DESC);
```

> **Why a separate `appointment_events` table?** Appointment rows are mutable (status, time). The audit table is append-only, so the full history ("booked → rescheduled → cancelled") is never lost and can be shown to the patient.

### Call history vs appointment history

| | Call history | Appointment history |
|---|---|---|
| Source table | `calls` | `appointments` + `appointment_events` |
| What user sees | Date/time, direction (in/out), language, intent, outcome, duration, recording (if consented), cost | Doctor, date/time, status, when booked/changed, confirmation code |
| Scope | Per `patient_id` (by phone) | Per `patient_id` (by phone) |
| Retention | 90 days hot, then archive | Indefinite (active) + archive |

## 10.3 Patient self-service history

The same phone number gives access without login. Three access paths:

### A. By voice (all phases)
Add `history` intent to the LLM router:
- Caller says: "मेरी पिछली अपॉइंटमेंट दिखाओ" / "show my last appointments" / "मैंने कॉल किया था..."
- Agent verifies identity by asking the registered phone's last 4 digits (or uses caller ID match).
- Agent speaks the **last 3 appointments** and **last 2 calls** in short sentences:
  - hi: "आपकी पिछली अपॉइंटमेंट 23 दिसंबर को डॉ. शर्मा के साथ थी, वह पूरी हुई।"
  - en: "Your last appointment was with Dr Sharma on Dec 23. It was completed."
- Offer: "पूरी जानकारी SMS में भेज दूँ?" → sends a secure history link.

### B. SMS / WhatsApp link (Phase 2+)
`POST /v1/patients/history-link` sends a one-time, expiring (15 min) signed link to the patient's phone → opens a read-only web page (bilingual) with call + appointment history. No password needed (link is the auth).

### C. Web portal (Phase 3+)
Optional patient login via phone OTP → "My history" page: appointments, calls, downloads, rebook button. Bilingual (hi/en toggle).

## 10.4 Admin dashboard panels

A responsive web app (React + TypeScript, bilingual UI) used by clinic staff and platform admins. Role-based views:

### For clinic staff / front desk
| Panel | Contents |
|-------|----------|
| **Overview (home)** | Today's calls, answered/missed, bookings, confirmations, handoffs, no-shows; live queue |
| **Live calls** | Active calls, language, current state, intent, "listen in", "take over" (warm handoff) |
| **Appointments calendar** | Day/week view by doctor, status colors, click → patient details + history |
| **Patient lookup** | Search by phone/name → patient profile, **full call history**, **full appointment history**, consent status |
| **Call logs** | Filter by date/lang/outcome; duration, cost, tokens, recording playback (consented only) |
| **Handoff queue** | Calls waiting with structured summary + slots; assign to staff |

### For clinic owner / doctor
| Panel | Contents |
|-------|----------|
| **Analytics** | Bookings trend, no-show rate, language mix (hi/en/hinglish), peak hours, cost per booking, AHT |
| **Doctors & schedule** | Doctors, working hours, holidays, slot duration, blackout dates |
| **Agent config** | Agent name, greeting, languages, prompt version, fallback number |
| **Quality** | Low-confidence calls, corrections, sample review queue |

### For platform admin
| Panel | Contents |
|-------|----------|
| **Tenants** | List clinics, onboard new clinic, config, status, usage/billing |
| **Provider health** | Telephony/ASR/LLM/TTS status, rate limits, failover state |
| **Cost & usage** | Tokens, minutes, cost per tenant, anomalies, quotas |
| **Audit & compliance** | Consent records, retention jobs, access logs |

## 10.5 APIs for history & admin

```
GET  /v1/patients?tenant_id=&phone=                 → patient profile + consent status
GET  /v1/patients/:id/calls?limit=&cursor=           → call history (paginated)
GET  /v1/patients/:id/appointments                   → appointment history
GET  /v1/patients/:id/appointments/:id/events        → full change trail
GET  /v1/patients/:id/history                        → combined {calls, appointments, events}
POST /v1/patients/history-link                       → send one-time secure link (SMS/WhatsApp)
GET  /v1/calls?tenant_id=&lang=&outcome=&cursor=     → admin call logs
GET  /v1/appointments?tenant_id=&doctor_id=&date=    → calendar
GET  /v1/analytics/overview?tenant_id=&range=        → dashboard metrics
GET  /v1/analytics/cost?tenant_id=&range=            → token/minute/cost breakdown
GET  /v1/handoffs?tenant_id=                         → live handoff queue
PATCH /v1/tenants/:id/config                         → clinic/agent config
```

All list endpoints are **cursor-paginated** (keyset on `created_at`, `id`), tenant-scoped, and read from read replicas.

**Example — combined history response**
```json
{
  "patient": {"name": "राम कुमार", "phone": "+9198xxxxx321", "preferred_lang": "hi", "consent": true},
  "calls": [
    {"id": "ca_9f3", "at": "2026-12-20T16:02Z", "direction": "inbound", "lang": "hi",
     "intent": "book", "outcome": "booked", "duration_s": 92, "recording_url": null}
  ],
  "appointments": [
    {"id": "ap_77", "doctor": "Dr Sharma", "starts_at": "2026-12-23T16:00+05:30",
     "status": "confirmed", "confirmation": "CLINIC-4821"}
  ],
  "events": [
    {"at": "2026-12-20T16:03Z", "type": "created", "actor": "voice_agent", "call_id": "ca_9f3"}
  ]
}
```

## 10.6 Scalability of history

History grows fastest (`calls` + `appointment_events`), so design for it from day one:

1. **Indexes** as defined above — all queries are `(tenant_id, patient_id, created_at DESC)` or `(tenant_id, created_at DESC)`.
2. **Read replicas** — dashboard/history reads never touch the primary (booking writes stay fast).
3. **Partitioning** — partition `calls` and `appointment_events` **by month** (Postgres declarative partitioning). Hot queries hit the current 1–2 partitions.
4. **Archival** — after 90 days, move call records to cheap object storage (Parquet) in monthly partitions; keep a queryable index. Appointment history stays hot; older than 2 years → archive.
5. **Caching** — cache the patient's last 3 appointments and last 2 calls in Redis (`hist:{tenant}:{patient}`, TTL 5 min) for voice lookups.
6. **Cursor pagination** — no `OFFSET`; keyset pagination keeps deep history pages fast.
7. **Async writes** — `appointment_events` written in the same transaction as the appointment mutation (so history is never missing), but dashboard read models are updated async from events.
8. **Storage estimate** — at 100k calls/day: ~3M calls/month, ~5 GB/month of call rows (recordings separately ~100 GB/month in object storage).

## 10.7 Privacy, retention & access control

- Phone/name encrypted at rest; masking in logs (`+9198xxxxx321`).
- Patient history is **tenant-scoped** — a clinic only sees its own patients; row-level security enforced.
- Staff roles: `agent` (live calls, appointments), `manager` (+ analytics, history), `admin` (+ config, tenants).
- Recording playback only if `consent_at` is set; otherwise button disabled.
- Consent withdrawal → stop recording, anonymize PII on request; keep anonymized call metrics.
- Audit every history access (`who viewed which patient when`) in an access log.

## 10.8 Phasing

| Phase | History / dashboard capability |
|-------|--------------------------------|
| 1 | Call records + appointment records written; basic CLI; consent capture |
| 2 | Patient profile by phone; admin dashboard (calls, appointments, patient lookup, handoff queue); voice history lookup; SMS history link |
| 3 | Combined history API; analytics; patient web portal; appointment change trail |
| 4 | Partitioning + archival; cached history; advanced quality review |

## 10.9 Summary for the reviewer

- ✅ **Phone number captured** — automatically from caller ID; linked to a patient record after spoken consent; used for lookup, confirmation, and history.
- ✅ **Tech stack** — FastAPI/Node orchestrator, Redis, PostgreSQL (+ read replicas), React dashboard, provider-abstracted telephony/ASR/LLM/TTS (doc 04).
- ✅ **Scalable** — stateless workers, Redis sessions, event bus, partitioning, read replicas, K8s HPA (docs 04 & 08).
- ✅ **Admin dashboard** — role-based panels for staff, owners, and platform admins (§10.4).
- ✅ **User history** — full call history + appointment history + change trail, available by voice, SMS link, and web portal (§10.3).
