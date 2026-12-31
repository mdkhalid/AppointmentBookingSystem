# 05 — Low-Level Design (LLD)

## 5.1 Conversation state machine

### States

| State | Meaning | Entry action | Exit triggers |
|-------|---------|--------------|---------------|
| `IDLE` | Call connected, no speech yet | Start ASR stream | First final transcript |
| `LANG_SELECT` | Detect / ask language | Run fast language detector | `hi` / `en` chosen |
| `GREETING` | Speak configured greeting | TTS greeting | Greeting done |
| `INTENT` | Understand caller goal | LLM classify intent | intent determined |
| `SLOT_FILL` | Collect doctor/date/time/name/phone | Ask next missing slot (deterministic) | all required slots present |
| `AVAILABILITY` | Fetch free slots | Booking API query | slots presented |
| `CONFIRM` | Repeat details, ask yes/no | TTS confirmation | yes → BOOK, no → SLOT_FILL, change → SLOT_FILL |
| `BOOK` | Atomic booking | Transaction with slot lock | success / failure |
| `NOTIFY` | Send confirmation | Publish event | ack |
| `END` | Close call | TTS goodbye, hang up | call released |
| `HANDOFF` | Transfer to human | Publish transfer + summary | bridge established |
| `FALLBACK` | Recovery after error | Apology + retry/handoff | recover / handoff |

### Transition diagram

```
        ┌─────────────────────────────────────────────┐
        │                                             │
        ▼                                             │
IDLE → LANG_SELECT → GREETING → INTENT ──┬──▶ SLOT_FILL → AVAILABILITY
                                         │                    │
                                         │              (slots chosen)
                                         │                    ▼
                                         │               CONFIRM ──no/change──▶ SLOT_FILL
                                         │                    │yes
                                         │                    ▼
                                         │                  BOOK ──fail──▶ FALLBACK
                                         │                    │ok
                                         │                    ▼
                                         │                  NOTIFY → END
                                         │
                                         ├──▶ FAQ ──▶ INTENT (or END)
                                         ├──▶ CANCEL / RESCHEDULE ──▶ CONFIRM
                                         ├──▶ HANDOFF (explicit "human")
                                         └──▶ HANDOFF (emergency detected)
```

> **Deterministic states** (`LANG_SELECT`, `GREETING`, `CONFIRM` yes/no parsing, `NOTIFY`, `END`) do **not** call the LLM. Only `INTENT`, `SLOT_FILL`, and `FAQ` do. This is the core of the token optimization.

## 5.2 Session state (Redis)

Stored as a compact JSON blob with TTL = call duration + 5 min.

```json
{
  "call_id": "ca_9f3...",
  "tenant_id": "t_clinic_12",
  "lang": "hi",
  "state": "SLOT_FILL",
  "turn": 3,
  "tokens_used": 412,
  "slots": {
    "intent": "book",
    "doctor": "sharma",
    "date": "2026-12-23",
    "time": "16:00",
    "patient_name": null,
    "phone": "+9198xxxxx321"
  },
  "offered_slots": ["2026-12-23T16:00", "2026-12-23T16:30"],
  "selected_slot": null,
  "confirmed": false,
  "history": [
    {"r": "u", "t": "डॉक्टर शर्मा से कल शाम अपॉइंटमेंट चाहिए"},
    {"r": "a", "t": "कल शाम 4 या 4:30 बजे उपलब्ध है, कौन सा ठीक?"}
  ],
  "idempotency_key": "book_ca_9f3_3"
}
```

- `history` is **capped at last 2 turns** (user+assistant) — old turns are summarized/dropped.
- Key: `sess:{tenant_id}:{call_id}`; TTL refreshed each turn.

## 5.3 Database schema (PostgreSQL)

```sql
-- Tenant / clinic
CREATE TABLE tenants (
  id            UUID PRIMARY KEY,
  name          TEXT NOT NULL,
  phone_number  TEXT UNIQUE NOT NULL,        -- mapped inbound number
  timezone      TEXT NOT NULL DEFAULT 'Asia/Kolkata',
  slot_minutes  INT NOT NULL DEFAULT 15,
  languages     TEXT[] NOT NULL DEFAULT '{hi,en}',
  agent_name    TEXT NOT NULL DEFAULT 'Sahayika',
  greeting_hi   TEXT,
  greeting_en   TEXT,
  prompt_version TEXT NOT NULL DEFAULT 'v1',
  active        BOOLEAN NOT NULL DEFAULT true,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Doctors
CREATE TABLE doctors (
  id          UUID PRIMARY KEY,
  tenant_id   UUID NOT NULL REFERENCES tenants(id),
  name        TEXT NOT NULL,
  specialty   TEXT,
  active      BOOLEAN NOT NULL DEFAULT true
);
CREATE INDEX idx_doctors_tenant ON doctors(tenant_id);

-- Weekly working hours
CREATE TABLE working_hours (
  id          UUID PRIMARY KEY,
  tenant_id   UUID NOT NULL REFERENCES tenants(id),
  doctor_id   UUID REFERENCES doctors(id),   -- null = clinic-wide
  weekday     SMALLINT NOT NULL,              -- 0=Sun..6=Sat
  start_time  TIME NOT NULL,
  end_time    TIME NOT NULL
);

-- Holidays / blocked ranges
CREATE TABLE blackouts (
  id          UUID PRIMARY KEY,
  tenant_id   UUID NOT NULL REFERENCES tenants(id),
  doctor_id   UUID REFERENCES doctors(id),
  starts_at   TIMESTAMPTZ NOT NULL,
  ends_at     TIMESTAMPTZ NOT NULL,
  reason      TEXT
);

-- Appointments (source of truth for bookings)
CREATE TABLE appointments (
  id            UUID PRIMARY KEY,
  tenant_id     UUID NOT NULL REFERENCES tenants(id),
  doctor_id     UUID NOT NULL REFERENCES doctors(id),
  patient_name  TEXT NOT NULL,
  patient_phone TEXT NOT NULL,
  starts_at     TIMESTAMPTZ NOT NULL,
  ends_at       TIMESTAMPTZ NOT NULL,
  status        TEXT NOT NULL DEFAULT 'confirmed', -- confirmed|cancelled|completed|no_show
  language      TEXT NOT NULL DEFAULT 'hi',
  source        TEXT NOT NULL DEFAULT 'voice',
  call_id       TEXT,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_appt_slot ON appointments(tenant_id, doctor_id, starts_at)
  WHERE status = 'confirmed';
CREATE INDEX idx_appt_phone ON appointments(tenant_id, patient_phone);

-- Prevent double-booking: unique active slot per doctor (partial unique index)
CREATE UNIQUE INDEX uq_appt_active_slot
  ON appointments(tenant_id, doctor_id, starts_at)
  WHERE status = 'confirmed';

-- Call records / audit
CREATE TABLE calls (
  id            TEXT PRIMARY KEY,
  tenant_id     UUID NOT NULL REFERENCES tenants(id),
  direction     TEXT NOT NULL,       -- inbound|outbound
  from_number   TEXT,
  language      TEXT,
  intent        TEXT,
  outcome       TEXT,                -- booked|cancelled|handoff|abandoned|faq
  turns         INT,
  tokens_in     INT,
  tokens_out    INT,
  cost_inr      NUMERIC(10,4),
  duration_s    INT,
  summary       TEXT,
  recording_url TEXT,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_calls_tenant ON calls(tenant_id, created_at DESC);

-- Idempotency for mutations
CREATE TABLE idempotency_keys (
  key         TEXT PRIMARY KEY,
  tenant_id   UUID NOT NULL,
  result      JSONB,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Patient identity by phone (captured from caller ID + spoken consent)
CREATE TABLE patients (
  id               UUID PRIMARY KEY,
  tenant_id        UUID NOT NULL REFERENCES tenants(id),
  phone            TEXT NOT NULL,                 -- E.164
  name             TEXT,
  preferred_lang   TEXT NOT NULL DEFAULT 'hi',
  consent_at       TIMESTAMPTZ,
  consent_declined BOOLEAN NOT NULL DEFAULT false,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, phone)
);
CREATE INDEX idx_patients_phone ON patients(tenant_id, phone);

-- Immutable change trail for full appointment history
CREATE TABLE appointment_events (
  id             UUID PRIMARY KEY,
  tenant_id      UUID NOT NULL REFERENCES tenants(id),
  appointment_id UUID NOT NULL REFERENCES appointments(id),
  patient_id     UUID REFERENCES patients(id),
  event_type     TEXT NOT NULL,  -- created|rescheduled|cancelled|completed|no_show|confirmed
  old_starts_at  TIMESTAMPTZ,
  new_starts_at  TIMESTAMPTZ,
  actor          TEXT NOT NULL,  -- voice_agent|patient|staff|system
  call_id        TEXT,
  metadata       JSONB,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_appt_events_appt ON appointment_events(tenant_id, appointment_id, created_at);
CREATE INDEX idx_appt_events_patient ON appointment_events(tenant_id, patient_id, created_at DESC);

ALTER TABLE calls ADD COLUMN patient_id UUID REFERENCES patients(id);
ALTER TABLE calls ADD COLUMN consent_at TIMESTAMPTZ;
CREATE INDEX idx_calls_patient ON calls(tenant_id, patient_id, created_at DESC);
ALTER TABLE appointments ADD COLUMN patient_id UUID REFERENCES patients(id);
CREATE INDEX idx_appt_patient ON appointments(tenant_id, patient_id, starts_at DESC);
```

> History tables (`calls`, `appointment_events`) are **partitioned by month** at scale. See doc 10 for full history design, APIs, and pagination.

**Row-level security**: all tenant-scoped tables enforce `tenant_id = current_setting('app.tenant_id')::uuid`.

## 5.4 Core algorithms

### 5.4.1 Availability lookup (`GET /availability`)

```
Input: tenant_id, doctor_id?, date, preferred_time_window
1. Resolve doctor(s): if doctor_id given → that doctor; else all active doctors.
2. Build candidate slots from working_hours for that weekday
   (step = tenants.slot_minutes), clipped to clinic timezone.
3. Subtract blackouts.
4. Subtract confirmed appointments (index idx_appt_slot).
5. Score each free slot:
   score = -|slot_time - preferred_time| + (exact_match_bonus)
6. Return top 3 with doctor name + formatted time in caller language.
```
Never expose full calendar to LLM — only the top 3 formatted strings.

### 5.4.2 Atomic booking (`POST /appointments`)

```
BEGIN;
SELECT ... FROM appointments
 WHERE tenant_id=? AND doctor_id=? AND starts_at=? AND status='confirmed'
 FOR UPDATE;                       -- row lock / or rely on partial unique index
-- if exists → return 409 SLOT_TAKEN
INSERT INTO appointments (...);    -- unique index guarantees no double-book
COMMIT;
-- publish booking.created event (after commit)
```
Use `idempotency_key` to make retries safe: check `idempotency_keys` first; if present, return stored result.

### 5.4.3 Slot parsing (deterministic, no LLM for common cases)

Before calling the LLM for slots, try regex/rule extraction:
- **Date**: "kal/आज/परसों", weekday names, "DD MM", "23 दिसंबर" → resolver using clinic timezone + current date.
- **Time**: "4 baje / 4 बजे / 16:00 / शाम 4 / 4 pm" → 24h normalized.
- **Phone**: 10-digit / +91 patterns.
- Only unresolved / ambiguous values are passed to the LLM with a small "extract these fields" prompt.

### 5.4.4 Language detection (fast path, ~0 tokens)

Order of checks (stop at first confident result):
1. **Script detection**: Devanagari characters present → `hi`; Latin only → `en` (fast, zero cost).
2. **Provider hint**: ASR returns `language_code` with confidence.
3. **Tiny classifier** (Phase 3): distilled model or token-overlap heuristic for Hinglish.
4. **Fallback ask**: "हिंदी या English?" / TTS bilingual prompt.

## 5.5 LLM contract

### 5.5.1 System prompt (hi + en combined, < 300 tokens)

```
You are Sahayika, a concise booking assistant for {clinic_name}.
Language: {lang}. Reply ONLY in {lang} (mirror Hinglish if caller mixes).
Never give medical advice or diagnose. Never invent availability.
Available tools are described by the caller; you only output JSON.
Rules:
- Be warm but brief (1 short sentence per turn).
- Ask for ONE missing piece at a time.
- Confirm details before booking.
- If caller says "human/person/साहब" → intent=handoff.
- If emergency words → intent=emergency.
Output JSON only:
{"intent":"book|reschedule|cancel|faq|history|handoff|emergency|chitchat",
 "slots":{"doctor":"","date":"","time":"","patient_name":"","phone":""},
 "reply":"...","need":"none|doctor|date|time|name|phone|confirm"}
```

### 5.5.2 Per-turn request payload (compact)

```json
{
  "model": "<LLM_MODEL from .env — any vendor>",
  "max_output_tokens": 160,
  "temperature": 0.2,
  "response_format": {"type":"json_object","schema": <json_schema>},
  "messages": [
    {"role":"system","content":"<system prompt + current datetime + tenant config>"},
    {"role":"user","content":"<last 2 turns compacted>"},
    {"role":"user","content":"<latest ASR transcript>"}
  ]
}
```
- **No full conversation history.**
- **No tool/function schema bloat** — a single flat JSON schema.
- `max_output_tokens` capped at 160 (replies are 1 short sentence).

### 5.5.3 Few-shot examples (kept to 2, inline in system prompt)

```
U: "डॉक्टर शर्मा से कल शाम 4 बजे"
A: {"intent":"book","slots":{"doctor":"sharma","date":"tomorrow","time":"16:00"},
    "reply":"कल शाम 4 बजे ठीक है, आपका नाम?", "need":"name"}
U: "I want to cancel my appointment"
A: {"intent":"cancel","slots":{},"reply":"Sure, please tell me your phone number.","need":"phone"}
U: "मेरी पिछली अपॉइंटमेंट दिखाओ"
A: {"intent":"history","slots":{},"reply":"आपकी पिछली अपॉइंटमेंट कल थी। SMS में भेज दूँ?","need":"none"}
```

## 5.6 API contracts (internal)

### `POST /v1/calls/incoming` (telephony webhook)
```json
{ "call_sid":"ca_...", "from":"+9198...", "to":"+9122...", "direction":"inbound" }
```
Response: TwiML / Exotel XML instructing WebSocket stream.

### `GET /v1/availability?tenant_id=&doctor_id=&date=&window=`
```json
{ "slots":[{"iso":"2026-12-23T16:00","label_hi":"कल शाम 4 बजे",
            "label_en":"Tomorrow 4 PM","doctor":"Dr Sharma"}] }
```

### `POST /v1/appointments`
```json
{ "tenant_id":"t12","doctor_id":"d1","starts_at":"2026-12-23T16:00:00+05:30",
  "patient_name":"राम","patient_phone":"+9198...","language":"hi",
  "call_id":"ca_...","idempotency_key":"book_ca_..._3" }
```
Response `201`: `{ "appointment_id":"...", "confirmation":"CLINIC-4821" }`
Errors: `409 SLOT_TAKEN`, `422 INVALID_SLOT`, `409 DUP_KEY`.

### `POST /v1/appointments/:id/cancel`, `PATCH /v1/appointments/:id/reschedule`

### `POST /v1/calls/:id/handoff`
```json
{ "reason":"explicit|emergency|low_confidence", "summary":"...", "slots":{...} }
```

### `POST /v1/events` (internal event bus)
Topics: `booking.created`, `booking.cancelled`, `call.ended`, `reminder.due`, `handoff.requested`.

## 5.7 Turn-processing sequence (per utterance)

```
1. Audio frames → VAD end-of-speech → final ASR text (+ lang hint)
2. Deterministic pre-parse: date/time/phone via rules (doc 06)
3. If state in deterministic set → no LLM; produce reply from templates
4. Else build compact LLM request (system + 2 turns + transcript)
5. Parse JSON; validate slots against DB (doctor exists, date plausible)
6. State transition; if SLOT_FILL complete → call AVAILABILITY
7. Render reply text (template or LLM `reply`), send to TTS
8. Append turn to session (cap 2); increment token/cost counters
9. On BOOK → atomic insert + event; on END → one summarization call
```

## 5.8 Error handling & fallbacks

| Failure | Behavior |
|---------|----------|
| ASR empty / low confidence | "कृपया फिर से कहें / Please repeat" (template, 0 tokens) |
| LLM timeout (>800ms) | Retry once with 400ms budget, then deterministic "sorry, connecting you" → handoff |
| Invalid JSON from LLM | Schema-repair attempt; else fallback template + handoff |
| Slot taken (409) | Offer next best slot from availability list |
| DB down | Queue booking intent; tell caller "we'll confirm shortly"; alert ops |
| TTS down | Fallback to provider-native TTS; if both fail, play recorded menu + handoff |
| Caller says "human" | Immediate handoff with summary built from slot state (no extra LLM) |
| Emergency keyword | Immediate route + alert; agent says "Connecting you to a person now" |

## 5.9 Configuration (no prompts in code)

Stored in `tenants` + a `prompt_versions` table:
```json
{
  "version": "v1",
  "system_hi": "...","system_en": "...",
  "greeting_hi":"नमस्ते, मैं {clinic} की {agent} हूँ।",
  "greeting_en":"Hello, I'm {agent} from {clinic}.",
  "confirm_hi":"क्या {date} {time} बुक करूँ?",
  "max_turns": 12,
  "token_budget": 2500
}
```
Prompt changes are versioned and rolled out per tenant; never hot-edited in code.

## 5.10 Security details

- Inbound auth: validate provider signature (Twilio `X-Twilio-Signature`).
- API auth: every `/v1/*` route requires `Authorization: Bearer <token>` once `JWT_SECRET` or `ADMIN_API_TOKEN` is configured (and always in `APP_ENV=production`, which returns 503 if no auth secret is set). Local dev with neither secret stays open for the demo dashboard/tests.
  - `ADMIN_API_TOKEN` = platform admin (cross-tenant).
  - `JWT_SECRET` signs short-lived HS256 staff tokens carrying `tenant_id` + role (`agent` < `manager` < `admin`); issued via `python -m src.app.issue_jwt`. `platform_admin` can never be claimed by a JWT.
  - Roles: `agent` = availability, appointments, calls/handoffs; `manager` = + analytics and patient history; `admin` = + tenant config and reminder runs.
  - Tenant-bound tokens are pinned to their own tenant (query/body/path mismatch → 403; cross-tenant call IDs → 404). `GET /v1/tenants` returns only the caller's tenant for staff tokens, all tenants for platform admin.
  - Telephony WebSocket `/ws/call/{call_id}?token=<jwt>` requires the same bearer token when auth is enabled.
- Tenant context set on every DB transaction via `set_config('app.tenant_id', ...)`. `src/app/db/schema.sql` defines RLS policies on all tenant tables; `app.bypass_rls` is set only for explicit cross-tenant lookups (phone-number routing, platform-admin listings, globally-addressed call/idempotency lookups).
- PII fields encrypted at rest (patient_phone, name) via app-level or DB column encryption.
- Call recordings in object storage with lifecycle policy (e.g., 30-day retention).
- Consent record stored in `calls.consent_at` before collecting name/phone.
- Rate limits per number; anomaly alert on call spikes.
- **Token/secret safety**: all provider keys load from environment / secret manager at startup — never from source, prompts, or docs. Never log auth headers, raw API keys, or full prompt/transcript payloads. Telemetry records only `tokens_in`, `tokens_out`, `llm_calls`, and `cost_inr` (counts, not secrets). Mask any token in logs as `sk-…abcd`. Rotate immediately if exposed.

## 5.11 Testing strategy

| Layer | Approach |
|-------|----------|
| Unit | Slot parsers, state transitions, availability scoring, prompt builders |
| Integration | Mock telephony + real Postgres/Redis; run scripted conversations |
| Eval set | 100 Hindi + 100 English + 60 Hinglish utterances with expected JSON |
| Load | 100 concurrent synthetic calls; assert p95 latency & no double-book |
| Canary | New prompt version to 5% of calls, compare completion rate |
| Regression | Golden-file transcript tests for every prompt change |

## 5.12 History & admin APIs (summary)

```
GET  /v1/patients?tenant_id=&phone=            → patient profile + consent
GET  /v1/patients/:id/history                  → {calls, appointments, events}
GET  /v1/patients/:id/calls?limit=&cursor=     → call history (keyset pagination)
GET  /v1/patients/:id/appointments             → appointment history + change trail
POST /v1/patients/history-link                 → one-time expiring secure link (SMS/WhatsApp)
GET  /v1/calls?tenant_id=&lang=&outcome=       → admin call logs
GET  /v1/analytics/overview?tenant_id=&range=  → dashboard metrics
GET  /v1/handoffs?tenant_id=                   → live handoff queue
```

- Voice `history` intent: verify identity (caller ID or last 4 digits) → read last 3 appointments / 2 calls from Redis cache (`hist:{tenant}:{patient}`, TTL 5 min) → TTS in caller language → offer SMS link.
- `appointment_events` rows are written **in the same transaction** as the appointment mutation so history is never missing.
- All reads go to Postgres **read replicas**; pagination is keyset (`WHERE created_at < :cursor`), never `OFFSET`.
- Admin dashboard is role-scoped (`agent | manager | admin`) and tenant-isolated via RLS.

Full details: [doc 10 — Admin Dashboard & User History](10-admin-dashboard-and-history.md).
