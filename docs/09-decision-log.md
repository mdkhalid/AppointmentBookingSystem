# 09 — Architecture Decision Log (ADRs)

Format: **Context → Decision → Consequences → Alternatives**. Status: Proposed / Accepted / Superseded.

---

## ADR-001 — Voice-first, phone-based UX
- **Status**: Accepted
- **Context**: Target patients have low digital literacy and are phone-first; web forms fail in Hindi.
- **Decision**: Primary interface is an inbound phone call with free-speech intent, no app/form.
- **Consequences**: Depends on telephony quality; needs robust ASR + human fallback.
- **Alternatives**: Web form (rejected — poor accessibility), WhatsApp chatbot (Phase 3 supplement, not primary).

## ADR-002 — Compact state machine over free-form LLM agent
- **Status**: Accepted
- **Context**: Naive LLM agents send full history, cost 8–10× more, and are slower.
- **Decision**: Explicit state machine; LLM called only in INTENT/SLOT_FILL/FAQ states; compact state + last 2 turns only.
- **Consequences**: Less flexible for off-script requests — mitigated by handoff. Much lower cost/latency, deterministic reliability.
- **Alternatives**: Full ReAct/agent loop (rejected: cost, latency, unpredictability).

## ADR-003 — Configurable fast/cheap LLM with structured JSON output
- **Status**: Accepted
- **Context**: Need sub-second replies, low cost, reliable field extraction.
- **Decision**: Require a **fast, low-cost, structured-JSON-capable model selected via config** (`LLM_API_FORMAT`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`). Use a single flat JSON schema, `max_output_tokens=160`, temperature 0.2. Fast/cheap models such as Flash-class or mini-class are *candidates*, not a locked-in choice.
- **Consequences**: Limited reasoning on small models — acceptable because tasks are narrow; larger model can be swapped in via `.env` for offline eval or hard calls.
- **Alternatives**: Any vendor/model (all supported via the adapter registry), larger model (higher latency/cost), fine-tuned local model (Phase 4 candidate).

## ADR-004 — Provider-swappable telephony/ASR/TTS via interfaces
- **Status**: Accepted
- **Context**: India needs good Hindi ASR/TTS; vendor pricing/quality varies and changes.
- **Decision**: Abstract each provider behind a `Protocol` interface + config-driven factory (`src/app/providers/factory.py`). Vendor names in docs/code are placeholder examples only; any registered platform can be used by adding one adapter class.
- **Consequences**: Extra adapter code; big upside in resilience and cost negotiation.
- **Alternatives**: Single vendor lock-in (rejected: risk + Hindi quality uncertainty).

## ADR-005 — PostgreSQL as source of truth + Redis for session state
- **Status**: Accepted
- **Context**: Need transactional correctness for bookings and fast ephemeral call state.
- **Decision**: Postgres for appointments/tenants/config; Redis for per-call compact state, idempotency, locks, cache.
- **Consequences**: Two systems to operate; clear responsibility split.
- **Alternatives**: Only Postgres (too slow for per-turn state), only Redis (not durable enough for bookings).

## ADR-006 — Multi-tenancy via `tenant_id` isolation (shared infra)
- **Status**: Accepted
- **Context**: SaaS with many clinics; cost efficiency matters.
- **Decision**: Shared infra, logical isolation with `tenant_id` + Postgres row-level security + Redis key prefix.
- **Consequences**: Strict query discipline required; dedicated infra path reserved for large tenants.
- **Alternatives**: Separate DB per clinic (rejected: operational overhead at MVP).

## ADR-007 — Deterministic parsing before LLM for slots
- **Status**: Accepted
- **Context**: Dates/times/phones are common and rule-solvable.
- **Decision**: Regex/rule parser resolves slots first; LLM sees only unresolved fields.
- **Consequences**: Need to maintain locale rules for Hindi/Hinglish; worth it for tokens + accuracy.
- **Alternatives**: Always-LLM extraction (rejected: cost, hallucination risk).

## ADR-008 — Event-driven async side effects
- **Status**: Accepted
- **Context**: Notifications, summaries, reminders shouldn't block the live call.
- **Decision**: Publish events (`booking.created`, `call.ended`, `reminder.due`) to Redis Streams → workers (upgrade to NATS/Kafka at scale).
- **Consequences**: Eventually consistent side effects; need idempotent consumers.
- **Alternatives**: Synchronous calls (rejected: adds latency to live call).

## ADR-009 — Language mirror + script-based detection
- **Status**: Accepted
- **Context**: Hindi/English/Hinglish callers; language detection must be instant and cheap.
- **Decision**: Devanagari script check first, then provider hint, then ask once if unsure; TTS voice matches language; mirror Hinglish.
- **Consequences**: Tentative detection for pure Latin Hinglish — handled by lexicon heuristic + mirroring.
- **Alternatives**: Always ask language (rejected: adds turn + hurts UX), LLM classify every turn (rejected: cost).

## ADR-010 — Human handoff is a first-class, mandatory fallback
- **Status**: Accepted
- **Context**: Voice agents fail on noise, accents, off-script requests, and emergencies.
- **Decision**: Every failure path ends in warm handoff with a structured summary; "human" command always honored; emergency keywords route immediately.
- **Consequences**: Requires staff UI + transfer integration; essential for trust and safety.
- **Alternatives**: Endless retry loops (rejected: frustration, safety risk).

## ADR-011 — Prompts & config stored outside code
- **Status**: Accepted
- **Context**: Prompt tuning is frequent and must be safe and per-tenant.
- **Decision**: Store prompts, greetings, and flow limits in DB/versioned config; deploy per tenant; canary + rollback.
- **Consequences**: Need a config service/UI; worth it for iteration speed and safety.
- **Alternatives**: Hardcoded prompts (rejected: risky deploys, no per-tenant customization).

---

### How to add an ADR
Copy the template above, assign the next number, keep it short, and record **why** — not just **what**. Superseded decisions stay in the log with a link to the replacement.
