# 04 — High-Level Design (HLD)

## 4.1 Architecture overview

```
                          ┌──────────────┐
   Patient phone  ───────▶│  Telephony   │  (Twilio / Exotel)
                          │  Gateway     │  Streams audio via WebSocket
                          └──────┬───────┘
                                 │ <WebSocket audio + call events>
                          ┌──────▼───────┐
                          │   Media /    │  Audio buffer, VAD,
                          │  Stream Hub  │  DTMF, recording
                          └──────┬───────┘
                                 │
                          ┌──────▼───────┐
                          │   Call       │  Stateless, async workers
                          │  Orchestrator│  (FastAPI / Node) — scales out
                          └──┬───┬───┬───┘
              ┌──────────────┘   │   └──────────────┐
              ▼                  ▼                  ▼
      ┌───────────────┐  ┌──────────────┐  ┌────────────────┐
      │  ASR Service  │  │  LLM Router  │  │  TTS Service   │
      │ (Deepgram /   │  │ (Flash mini) │  │ (Sarvam /      │
      │  Google /     │  │ + structured │  │  ElevenLabs /  │
      │  Exotel)      │  │   output     │  │  Google TTS)   │
      └───────────────┘  └──────┬───────┘  └────────────────┘
                                │
                          ┌─────▼─────┐
                          │  Session  │  Redis: compact state,
                          │  Store    │  dedupe, idempotency
                          └─────┬─────┘
                                │
         ┌──────────────────────┼───────────────────────┐
         ▼                      ▼                       ▼
  ┌──────────────┐      ┌──────────────┐        ┌──────────────┐
  │  Booking /   │      │  Event Bus   │        │  Notification│
  │  Clinic API  │      │ (Redis Streams│       │  Service     │
  │  (Postgres)  │      │  / NATS)     │        │ (SMS/WhatsApp│
  └──────────────┘      └──────┬───────┘        └──────────────┘
                               │
                        ┌──────▼───────┐
                        │  Analytics & │  Langfuse, Prometheus,
                        │  Observability│  Grafana, logs
                        └──────────────┘
```

## 4.2 Components & responsibilities

| Component | Responsibility | Scaling model |
|-----------|----------------|---------------|
| **Telephony Gateway** | Receive calls, stream audio, DTMF, recordings, release calls | Managed by provider; webhook + WebSocket |
| **Stream Hub** | Buffer audio frames, voice-activity detection (VAD), turn-taking | Stateless; scales with connections |
| **Call Orchestrator** | Drives the conversation state machine, calls ASR→LLM→TTS→DB | Stateless async workers; scale horizontally |
| **ASR Service** | Speech → text with language constraint / hints | Provider-managed or own inference pool |
| **LLM Router** | Intent + slot extraction, reply generation, structured JSON | Provider API; batch-friendly, cached |
| **TTS Service** | Reply text → streamed audio in matching language | Provider or own inference pool |
| **Session Store (Redis)** | Per-call compact state, turn count, idempotency keys, lock | Redis Cluster / managed |
| **Booking API** | Doctors, slots, appointments; atomic writes; availability | Stateless service + Postgres (read replicas) |
| **Event Bus** | Async events: booking.created, call.ended, reminder.due | Redis Streams / NATS / Kafka |
| **Notification Service** | SMS/WhatsApp confirmations & reminders | Queue-driven workers |
| **Patient / History Service** | Patient identity by phone, call history, appointment history + change trail, voice lookup | Stateless + read replicas; Redis cache |
| **Admin Dashboard (Web)** | React/TS role-based UI: live calls, calendar, patient lookup, handoff queue, analytics, config | Static assets + BFF API; scales with CDN |
| **Analytics / Observability** | Traces, token/cost metrics, dashboards, alerts | Centralized |

> **Phone capture**: caller ID is captured at answer, normalized, and linked to a `patients` record after spoken consent. All history is keyed by `(tenant_id, patient_id)`. See doc 10.

## 4.3 Data flow — a booking call (happy path)

1. **Inbound** → Provider hits `/webhook/incoming`; Orchestrator answers and opens a WebSocket audio stream.
2. **Language** → ASR transcribes first utterance; fast language detector picks `hi` / `en`; state stores it.
3. **Greeting** → TTS speaks a short, config-driven greeting in that language.
4. **Turn loop** (repeat until intent resolved):
   - Audio frames → VAD detects end-of-speech → final ASR text.
   - Orchestrator builds a **compact LLM request** (system prompt + last 2 turns + current slot state) → LLM returns JSON `{intent, slots, reply, next_state, need}`.
   - Reply text → TTS → audio streamed back.
   - Server validates extracted slots against DB; updates session state.
5. **Availability** → When slots are complete, Booking API returns top 2–3 free slots.
6. **Confirmation** → Agent speaks slots + asks "confirm?"; on yes, Booking API writes appointment in a transaction (row lock on slot).
7. **Notification** → `booking.created` event → SMS/WhatsApp confirmation (best-effort, non-blocking).
8. **End** → `call.ended` event → one summarization LLM call → store call record (linked to patient by phone) + metrics.
9. **History** → `booking.created` / `booking.cancelled` events append to `appointment_events`; dashboard and voice "my history" read from read replicas / Redis cache (never from the write path).

## 4.4 Technology stack (recommended)

| Layer | Choice | Rationale |
|-------|--------|-----------|
| Telephony | **Configurable** — examples: Twilio, Exotel, or any SIP/WebSocket provider | Hindi-capable, WebSocket streaming |
| ASR | **Configurable** — examples: Deepgram, Google, Exotel, Azure | Streaming, language hints, Indic support |
| LLM | **Configurable** — any model you have access to (OpenAI, Anthropic, Gemini, Groq, Ollama, Azure, self-hosted) | Fast, low-cost, structured JSON output, good Hindi |
| TTS | **Configurable** — examples: Sarvam AI, ElevenLabs, Google, Azure | Native Hindi voice, low-latency streaming |

> **No vendor is mandatory.** Select providers with `TELEPHONY_PROVIDER`, `ASR_PROVIDER`, `LLM_PROVIDER`, `TTS_PROVIDER`, `MESSAGING_PROVIDER` in `.env` and register each adapter in `src/app/providers/factory.py`. The suggested names in this document are **examples only**.
| Orchestrator | Python FastAPI (async) or Node.js | Async WebSocket handling, fast dev |
| Session / cache | Redis (Cluster) | Sub-ms state, TTL, distributed locks |
| DB | PostgreSQL (primary + read replicas) | Reliable transactions, JSONB for config |
| Event bus | Redis Streams → NATS/Kafka at scale | Simple start, upgrade path |
| Queue workers | Celery / BullMQ | Notifications, async jobs |
| Deploy | Docker + Kubernetes (HPA) | Horizontal scaling, rolling deploys |
| Observability | Langfuse + Prometheus + Grafana | LLM traces + infra metrics |
| Config/prompts | DB / Git-backed config service | Versioned, no hardcoded prompts |

> Provider choices are intentionally swappable behind interfaces (see ADRs, doc 09).

## 4.5 Multi-tenancy

- **Model**: Shared infrastructure, logically isolated by `tenant_id` (clinic).
- **Isolation**: Every query scoped by `tenant_id`; row-level security in Postgres; per-tenant Redis key prefix.
- **Config**: Each clinic has doctors, hours, slot duration, holiday list, greeting, agent name, language set, prompt version.
- **Number mapping**: Incoming number → tenant lookup (cached in Redis).
- **Upgrade path**: Large tenants can be moved to dedicated DB schema / region.

## 4.6 State model (high level)

```
IDLE ──▶ GREETING ──▶ INTENT ──▶ SLOT_FILLING ──▶ AVAILABILITY
                                                       │
                        ┌──────────────────────────────┤
                        ▼                              ▼
                   CONFIRM ──▶ BOOKED ──▶ NOTIFY ──▶ END    FALLBACK ──▶ HANDOFF
```

(Canonical state machine in LLD, doc 05.)

## 4.7 Deployment topology

```
Internet
   │
┌──▼───────────────┐
│ Provider edge    │  (Twilio/Exotel media + signaling)
└──┬───────────────┘
   │  WSS + HTTPS webhooks
┌──▼───────────────────────────────────────────┐
│ Ingress / API Gateway (auth, rate limit, TLS)│
└──┬───────────────────────────────────────────┘
   │
┌──▼───────────────────────┐   ┌──────────────────────┐
│ Orchestrator Pods (HPA)   │   │ Worker Pods (notifs, │
│ stateless, N replicas     │   │ summaries, reminders)│
└──┬───────────────────────┘   └──────────┬───────────┘
   │                                      │
┌──▼──────────────────────────────────────▼──┐
│ Managed Redis | Postgres (primary+replica)  │
│ Event bus | Object store (recordings)      │
└─────────────────────────────────────────────┘
```

## 4.8 Non-functional design choices

- **Latency**: Streaming ASR partial results + VAD; LLM call fires on end-of-speech; TTS streams first chunk immediately.
- **Cost**: See doc 06 — compact context, one call/turn, caching, deterministic parsing.
- **Reliability**: Idempotency keys on every mutation; Redis locks on slot booking; retries with backoff to providers; human fallback on any LLM/ASR failure.
- **Security**: TLS everywhere; PII encrypted; short retention; tenant-scoped auth; audit logs.
- **Observability**: One trace ID per call spanning ASR→LLM→TTS→DB; token & cost counters per turn.

## 4.9 Capacity envelope (design targets)

| Dimension | MVP | Scale |
|-----------|-----|-------|
| Concurrent calls | 100 | 10,000 |
| Calls/day | 5k | 100k |
| Avg turns/call | 6 | 6 |
| LLM calls/day | 30k | 600k |
| Concurrent Redis ops/s | ~1k | ~100k |
| Postgres writes/day | ~5k | ~100k |

All components scale horizontally except Postgres primary (vertically scaled + read replicas; sharded by tenant only if needed).
