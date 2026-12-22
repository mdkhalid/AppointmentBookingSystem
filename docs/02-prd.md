# 02 — Product Requirements Document (PRD)

## 2.1 Personas

| Persona | Description | Key need |
|---------|-------------|----------|
| **Patient (First-time)** | Calls a clinic for the first time, may speak Hindi/Hinglish, low digital literacy | Simple, guided booking in own language |
| **Patient (Repeat)** | Known patient, returns for follow-up | Fast re-booking using remembered preferences |
| **Front-desk staff** | Handles exceptions and handoffs | Clean summary, no re-asking of details |
| **Clinic owner / doctor** | Manages schedules and views performance | Availability control, no-show insights |
| **Platform admin** | Onboards clinics, monitors health | Multi-tenant config, observability |

## 2.2 User stories

### Epic A — Inbound call handling
- **A1** As a patient, when I call, I want a greeting in my language so I feel understood.
- **A2** As a patient, I want to say *why* I'm calling in natural language so I don't navigate a menu tree.
- **A3** As a patient, I want the agent to ask only for what's needed (doctor, date, time) so the call is short.
- **A4** As a patient, I want to hear available slots spoken clearly so I can pick one.
- **A5** As a patient, I want the agent to repeat/confirm before booking so mistakes are avoided.

### Epic B — Booking management
- **B1** As a patient, I want to reschedule an existing booking using my phone number.
- **B2** As a patient, I want to cancel my appointment.
- **B3** As a patient, I want an SMS/WhatsApp confirmation so I have a record.
- **B4** As a repeat patient, I want my preferences remembered so I book faster.

### Epic C — Multilingual
- **C1** As a Hindi-speaking patient, I want the entire conversation in Hindi.
- **C2** As a patient who mixes Hindi and English, I want to be understood naturally (Hinglish).
- **C3** As a patient, I want to change language mid-call by saying "English please" / "हिंदी में बोलें".

### Epic D — Handoff & safety
- **D1** As a patient, I want to reach a human anytime by saying "person" / "साहब से बात करनी है".
- **D2** As staff, I want a structured call summary when a call is transferred so I don't re-ask questions.
- **D3** As a patient with an emergency, I want to be routed immediately to a human/emergency line.
- **D4** As the system, I must never give medical advice or diagnosis.

### Epic E — Clinic-side
- **E1** As a clinic, I want to set doctors, hours, and slot duration.
- **E2** As a clinic, I want to see bookings and no-show analytics.
- **E3** As a clinic, I want the agent to sound on-brand (name, greeting).
- **E4** As a clinic, I want an admin dashboard with live calls, a calendar, and a handoff queue.

### Epic F — History & self-service
- **F1** As a repeat patient, I want to be recognized by my phone number so I don't repeat my details.
- **F2** As a patient, I want to hear my previous appointments and calls by voice when I ask.
- **F3** As a patient, I want a secure SMS/WhatsApp link to my full history so I have a record.
- **F4** As a front-desk staff member, I want to look up any patient by phone and see their full call + appointment history so I can help quickly.
- **F5** As a clinic owner, I want history/analytics (language mix, no-shows, cost) on my dashboard.
- **F6** As a patient, I want to know my call may be recorded and give consent before details are stored.

## 2.3 Functional requirements

### FR-1 Call lifecycle
| ID | Requirement | Priority |
|----|-------------|----------|
| FR-1.1 | Accept inbound calls on a clinic number via a configurable telephony provider | P0 |
| FR-1.2 | Detect or ask preferred language within first 2 turns | P0 |
| FR-1.3 | Greet with clinic name + agent name in selected language | P0 |
| FR-1.4 | Detect caller intent from free speech (book / reschedule / cancel / FAQ / human) | P0 |
| FR-1.5 | Maintain a compact session state across turns | P0 |
| FR-1.6 | Place outbound confirmation / reminder calls (Phase 3) | P1 |
| FR-1.7 | Warm transfer to human with summary | P1 |

### FR-2 Booking
| ID | Requirement | Priority |
|----|-------------|----------|
| FR-2.1 | Collect required slots: doctor (optional), date, time, patient name, phone | P0 |
| FR-2.2 | Query real-time availability from clinic calendar | P0 |
| FR-2.3 | Offer 2–3 nearest available slots, spoken naturally | P0 |
| FR-2.4 | Confirm all details before committing | P0 |
| FR-2.5 | Write booking to DB atomically (prevent double-booking) | P0 |
| FR-2.6 | Send SMS + WhatsApp confirmation | P1 |
| FR-2.7 | Reschedule / cancel via phone number lookup | P1 |

### FR-3 Language
| ID | Requirement | Priority |
|----|-------------|----------|
| FR-3.1 | Support Hindi and English | P0 |
| FR-3.2 | Support Hinglish code-mixing | P1 |
| FR-3.3 | Language switch mid-call via voice command | P2 |
| FR-3.4 | TTS voice matches detected language | P1 |

### FR-4 Safety & trust
| ID | Requirement | Priority |
|----|-------------|----------|
| FR-4.1 | Never diagnose or give medical advice | P0 |
| FR-4.2 | Detect emergency keywords → immediate human route | P0 |
| FR-4.3 | Consent before storing personal details | P0 |
| FR-4.4 | Audit log of all bookings and transfers | P1 |

### FR-5 Clinic admin
| ID | Requirement | Priority |
|----|-------------|----------|
| FR-5.1 | Configure doctors, working hours, slot duration, holidays | P1 |
| FR-5.2 | View bookings, call logs, analytics dashboard | P2 |
| FR-5.3 | Onboard a new clinic via config (no code) | P1 |

### FR-6 Phone capture, history & admin dashboard
| ID | Requirement | Priority |
|----|-------------|----------|
| FR-6.1 | Capture caller phone from caller ID; normalize to E.164 | P0 |
| FR-6.2 | Spoken consent notice before recording/linking phone to a patient record | P0 |
| FR-6.3 | Create/dedupe a patient record keyed by `(tenant_id, phone)` | P0 |
| FR-6.4 | Store a call record for every call: language, intent, outcome, duration, tokens, cost, recording (if consented) | P0 |
| FR-6.5 | Store an immutable appointment change trail (created / rescheduled / cancelled / completed) | P1 |
| FR-6.6 | Voice access to last 3 appointments and last 2 calls after identity check | P1 |
| FR-6.7 | Send a one-time, expiring, signed history link via SMS/WhatsApp | P1 |
| FR-6.8 | Role-based admin dashboard: live calls, calendar, patient lookup with history, handoff queue, analytics, config | P1 |
| FR-6.9 | Cursor-paginated history APIs, tenant-scoped, read from replicas | P1 |

## 2.4 Non-functional requirements

| ID | Category | Requirement |
|----|----------|-------------|
| NFR-1 | **Latency** | p95 turn response ≤ 1.2s (MVP), ≤ 0.8s (scale) |
| NFR-2 | **Cost** | ≤ ₹2 per completed booking; ≤ ~1,500 input + 300 output tokens/turn |
| NFR-3 | **Scalability** | 10,000 concurrent calls; 100k calls/day at scale |
| NFR-4 | **Availability** | 99.9% call answer rate; graceful degradation to human |
| NFR-5 | **Accuracy** | Intent ≥ 90%; slot extraction ≥ 92%; no double-bookings |
| NFR-6 | **Security** | TLS in transit, AES-256 at rest, PII minimization, role-based access |
| NFR-7 | **Compliance** | Consent capture, call recording retention policy, audit logs |
| NFR-8 | **Maintainability** | Prompts/flows config-driven, versioned; no prompt in code |
| NFR-9 | **Observability** | Trace per call (ASR→LLM→TTS→DB), token & cost metrics |
| NFR-10 | **Portability** | Cloud-agnostic services; telephony provider abstracted |
| NFR-11 | **History scalability** | Monthly partitioning of `calls` / `appointment_events`; read replicas for all history/dashboard reads; keyset pagination |
| NFR-12 | **Retention** | Call metadata 90 days hot then archive; appointment history retained; recordings only with consent |

## 2.5 Acceptance criteria (happy path — Hindi)

```
GIVEN a patient calls the clinic number
WHEN the call is answered
THEN the agent greets in Hindi: "नमस्ते, मैं क्लिनिक की सहायक हूँ। आप किस विषय में मदद चाहते हैं?"
WHEN the patient says "डॉक्टर शर्मा से अपॉइंटमेंट चाहिए कल शाम"
THEN the agent extracts intent=book, doctor=Sharma, date=tomorrow, time=evening
AND queries availability and offers: "कल शाम 4 बजे या 4:30 बजे उपलब्ध है, कौन सा ठीक है?"
WHEN the patient says "4 बजे"
THEN the agent confirms: "कल शाम 4 बजे डॉ. शर्मा के साथ बुक कर दूँ? आपका नाम और फ़ोन नंबर?"
WHEN patient provides details and says "हाँ"
THEN booking is committed and SMS confirmation is sent
AND the agent ends with "धन्यवाद, आपका अपॉइंटमेंट कन्फर्म है।"
```

### 2.5b Acceptance criteria — history & admin

```
GIVEN a repeat patient calls from a known number
WHEN the agent confirms identity and the patient says "मेरी पिछली अपॉइंटमेंट बताओ"
THEN the agent speaks the last appointments in Hindi from the history API
AND offers to send a secure history link by SMS

GIVEN staff open the admin dashboard
WHEN they search the patient's phone number
THEN they see the patient profile, full call history, and full appointment history
AND any recording is playable only if consent was captured

GIVEN an appointment is rescheduled
WHEN the change is committed
THEN an immutable appointment_event is written in the same transaction
AND both old and new times appear in the patient's history
```

## 2.6 Out of scope (Phase 1)

- Online payments / insurance verification
- Prescription refills
- Teleconsultation/video
- Walk-in queue management
- Non-Indian languages

## 2.7 Dependencies

- A telephony provider with WebSocket audio + Hindi ASR/TTS (vendor of your choice)
- Clinic's calendar / availability source (DB or external calendar sync)
- An SMS/WhatsApp provider (vendor of your choice)
- Any LLM you have access to that supports structured JSON output and low latency
- All names in the docs are examples/placeholders — see `.env.example` and `src/app/providers/factory.py`
