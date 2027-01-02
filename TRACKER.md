# Development Tracker â€” ClinicAI

> Updated with every commit. Placeholders remain intact; external providers are wired only after development.

**Current phase**: Phase 1 â€” MVP / Happy-path Booking (core domain first)
**Branch**: `main`
**Last updated**: `b49e153`

## Status legend
`[ ]` Not started Â· `[~]` In progress Â· `[x]` Done Â· `[!]` Blocked

---

## Phase 0 â€” Discovery & Design
| ID | Task | Status | Commit | Notes |
|----|------|--------|--------|-------|
| P0-1 | Idea & vision doc | [x] | d69b25a | `docs/01-idea-vision.md` |
| P0-2 | PRD & acceptance criteria | [x] | d69b25a | `docs/02-prd.md` |
| P0-3 | Phase-wise roadmap | [x] | d69b25a | `docs/03-phase-wise-roadmap.md` |
| P0-4 | HLD | [x] | d69b25a | `docs/04-hld.md` |
| P0-5 | LLD | [x] | d69b25a | `docs/05-lld.md` |
| P0-6 | Token optimization, bilingual, scale/cost, ADRs | [x] | d69b25a | `docs/06`â€“`09` |
| P0-7 | Admin dashboard & user history design | [x] | d69b25a | `docs/10-admin-dashboard-and-history.md` |
| P0-8 | Vendor-agnostic provider setup guide | [x] | 1a197b2 | `docs/11-provider-setup.md` |
| P0-9 | Secret/token ignore rules & dev-agent folder exclusions | [x] | 1a197b2 | `.gitignore`, `.env.example`, `README.md` |

## Phase 1 â€” Core domain (no external providers)
| ID | Task | Status | Commit | Notes |
|----|------|--------|--------|-------|
| P1-1 | Placeholder scaffold (config, interfaces, factory, adapters) | [x] | 1a197b2 | `src/app/` |
| P1-2 | Domain models + repository interface + in-memory dev store | [x] | 12d7e59 | `models.py`, `repository.py`, `memory_repository.py` |
| P1-3 | Availability engine (slots, scoring, top-3) | [x] | 12d7e59 | `availability.py`, bilingual labels, blackouts |
| P1-4 | Booking service (atomic commit, idempotency, change trail) | [x] | 12d7e59 | `booking.py`, book/reschedule/cancel/history |
| P1-5 | Session store abstraction + compact history cap | [x] | 12d7e59 | `session.py`, last-2-turns cap, token budget |
| P1-6 | Deterministic slot parser & state machine | [x] | 12d7e59 | Hinglish fixes from test failures |
| P1-7 | Turn orchestrator (deterministic routing + token budget) | [x] | 1a91f84 | `core/orchestrator.py`, `/v1/turn`; LLM remains placeholder |
| P1-8 | FastAPI routers: appointments, availability, history, admin | [x] | 48f98d5 | `api/routes.py`, schemas, deps |
| P1-9 | Unit + API test suite | [x] | f2acc9f | 92 tests passing (domain, API, orchestrator, persistence, security, providers, telephony, reminders, scheduler, auth) |

## Phase 1 â€” Provider integration (pending your platforms)
| ID | Task | Status | Commit | Notes |
|----|------|--------|--------|-------|
| P1-10 | Telephony webhook + WebSocket audio | [x] | e471986 | Real 	wilio and exotel telephony adapters (TwiML/Exotel App XML <Connect><Stream>, REST end/transfer/stream, Twilio Recordings for consented calls); HMAC webhook, signed short-lived WS token; /ws/call/{id} parses Twilio Media Streams JSON/base64 mulaw, DTMF, mark/stop, chunked outbound playback, clear on handoff. Exotel v1 endpoints configurable via EXOTEL_BASE_URL (validate against your account) |
| P1-11 | ASR streaming + VAD | [~] | 1a3652a | Energy-based VAD (src/app/telephony/media.py) segments 8 kHz PCM16 into utterances with silence/min/max controls; ASR receives a stream of 20 ms PCM chunks, but sarvam_ai still uses multipart HTTP per utterance (vendor WebSocket streaming pending) |
| P1-12 | LLM adapter + JSON schema validation | [x] | e9546d1 | `openai` adapter calls OpenAI-compatible `/chat/completions` with JSON mode, fenced-JSON parsing, allow-list sanitization, usage-token reporting, provider errors routed to handoff |
| P1-13 | TTS streaming | [~] | 1a3652a | sarvam_ai HTTP synthesis returns WAV; /ws/call/{id} converts it to 8 kHz mulaw and streams chunked media frames followed by a mark (vendor-side incremental TTS streaming pending) |
| P1-14 | SMS/WhatsApp confirmations | [x] | e9546d1 | `twilio` adapter sends real SMS/WhatsApp via Messages REST (`From`, `MessagingServiceSid`, Basic auth) |
| P1-15 | Postgres + Redis persistence | [x] | Commit F | `db/schema.sql`, `postgres_repository.py`, `redis_session.py`, env-selectable |

## Phase 2 â€” Multi-tenant, history & admin UI
| ID | Task | Status | Commit | Notes |
|----|------|--------|--------|-------|
| P2-1 | Tenant isolation + auth | [x] | 99bd6e8 | `api/auth.py`, HS256 staff JWTs (`python -m src.app.issue_jwt`), `ADMIN_API_TOKEN` platform admin, RBAC (agent/manager/admin), tenant resolution on every route, WS token, per-tenant idempotency, Postgres RLS policies |
| P2-2 | Reschedule / cancel APIs + voice flow | [x] | f2acc9f | Reschedule/cancel APIs + events done; orchestrator detects reschedule/cancel intents deterministically (hi/en), finds the caller's next confirmed appointment, confirms and executes reschedule/cancel with 0 LLM tokens; date tokens no longer parsed as times |
| P2-3 | Patient call history + appointment history + events | [x] | 48f98d5 | `/v1/history`, patient endpoints, dashboard Patient Lookup panel |
| P2-4 | Admin dashboard web UI (React/TS) | [x] | c76cb29 | `dashboard/`, bilingual hi/en, 8 panels, Vite build verified |

## Phase 3 â€” Proactive & Insights
| ID | Task | Status | Commit | Notes |
|----|------|--------|--------|-------|
| P3-1 | Outbound reminders & confirmation IVR | [x] | 1fd8472 | Reminder service + endpoints wired; per-appointment dedupe; in-process scheduler (`REMINDER_SCHEDULER_ENABLED=true`, `REMINDER_INTERVAL_MINUTES`) sweeping active tenants; external cron can call `/v1/tenants/{id}/reminders/run`; real Twilio messaging available |
| P3-2 | Analytics dashboard & patient portal | [x] | b49e153 | Repository analytics + /v1/analytics/overview, dashboard analytics panel; bilingual patient self-service portal /portal/history via 15-min phone/tenant-scoped signed links (POST /v1/patients/history-link, SMS delivery) |

## Provider placeholder status
| Capability | Selector | Adapter | Status |
|------------|----------|---------|--------|
| Telephony | `TELEPHONY_PROVIDER` | `placeholder_twilio` / `placeholder_exotel` / `twilio` | `twilio`: TwiML answer + Calls REST; Exotel/placeholder = no network calls |
| ASR | `ASR_PROVIDER` | `placeholder_deepgram` / `sarvam_ai` | `sarvam_ai`: real HTTP (non-streaming multipart) |
| LLM | `LLM_PROVIDER` | `placeholder_generic` / `openai` | `openai`: real HTTP (OpenAI-compatible, JSON validated) |
| TTS | `TTS_PROVIDER` | `placeholder_sarvam` / `sarvam_ai` | `sarvam_ai`: real HTTP (base64 WAV) |
| SMS/WhatsApp | `MESSAGING_PROVIDER` | `placeholder_twilio` / `twilio` | `twilio`: real REST (SMS + WhatsApp) |

## Commit log
| Commit | Message |
|--------|---------|
| d69b25a | Initial Commit â€” docs 01â€“10, `.gitignore`, `.env.example`, `README.md` |
| 1a197b2 | docs: vendor-agnostic placeholders, secret safety, admin/history design and scaffold |
| 12d7e59 | feat(core): domain models, availability, booking service, session store and 14 tests |
| 48f98d5 | feat(api): REST endpoints for availability, bookings, history, admin overview and API tests |
| 1a91f84 | feat(orchestrator): deterministic turn engine, token budget guard, /v1/turn endpoint and 25 tests |
| a4af07c | chore: pytest config, local dev instructions and finalized tracker |
| 1b142a8 | feat(persistence): Postgres repository, schema.sql, Redis session store, backend selection and 4 tests |
| 94f7438 | feat(webhook): HMAC signature verification, tenant lookup, call records and handoff endpoint |
| c76cb29 | feat(dashboard): bilingual React/TS admin panel, appointments/handoffs endpoints |
| acf72b4 | fix(providers): wire env config, factory adapters, reminders and tooling |
| 99bd6e8 | feat(auth): tenant-scoped JWT auth, role checks and RLS policies |
| e9546d1 | feat(providers): real HTTP adapters for LLM, Sarvam ASR/TTS and Twilio messaging |
| e399ea3 | feat(telephony): real Twilio TwiML/REST adapter, WebSocket orchestrator pipeline and calls upsert |
| 1fd8472 | feat(reminders): deduped reminder delivery and in-process scheduler |
| f2acc9f | feat(voice): reschedule/cancel intents in orchestrator and date-safe time parsing |
| 33d4c69 | test: make booking fixtures weekday-safe for fixed-date environments |
| f3dfd32 | feat(dashboard): add tenant selection and tenant-scoped refresh |
| 4979f0d | feat(dashboard): hide admin panels by token role |
| 7c3ee36 | docs(tracker): record dashboard tenant/role UX progress |
| b49e153 | feat(portal): signed patient history links and bilingual self-service portal |
| 1a3652a | feat(media): Twilio Media Streams framing, G.711, VAD, chunked playback and consented recordings |
| e471986 | feat(providers): real Exotel v1 REST telephony adapter |

## Next actions
1. Research costs using `docs/12-cost-analysis.md` â€” compare Sarvam AI / Deepgram / OpenAI / Google options
2. Sign up for free tiers on chosen platforms (recommended: Sarvam AI ASR, OpenAI GPT-4o-mini LLM, Sarvam AI TTS, Twilio SMS/WhatsApp)
3. Fill `.env` with your keys (gitignored, never commit real values) and switch `*_PROVIDER` selectors to the real adapters (`openai`, `sarvam_ai`, `twilio`)
4. Run `src/app/db/schema.sql` on Postgres and set `REPOSITORY_BACKEND=postgres`, `SESSION_BACKEND=redis`.
5. Add analytics patient portal (`P3-2`).
6. Extend dashboard with multi-tenant selection (currently fixed to `t_demo`) and role-aware panels; production Postgres role must be a non-owner subject to RLS.
7. Vendor-side streaming ASR/TTS (Deepgram/Sarvam WebSockets) and barge-in tuning; validate Exotel v1 call-control endpoints against your Exotel account. ?? In progress ? code wired, tests passing, awaiting provider keys / deployment.

## Recent progress
- `config.py` now loads `.env` via `python-dotenv` and reads env vars when `Settings()` is instantiated; added ASR/TTS/Twilio fields
- `.env.example` deduplicated, keys aligned with `config.py`
- `providers/factory.py` fixed: all registered provider selections construct cleanly; removed duplicate app-state helpers
- `SarvamAIASRAdapter` / `SarvamaiTTSAdapter` / `OpenAILLMAdapter` / Twilio messaging accept factory kwargs; fixed missing `asyncio` imports
- `reminders.py` fixed imports, wired `/v1/calls/{id}/confirm` and `/v1/tenants/{id}/reminders/run`; removed dead stub code
- Booking confirmations now render actual doctor/time/code from the booked appointment
- WebSocket `/ws/call/{id}` fixed to pass an async byte stream to ASR
- Added `pyproject.toml` ruff config; `ruff check` and `ruff format --check` pass
- 69 tests passing (provider factory, config, reminders/IVR, confirmation, WebSocket and auth/isolation tests)
- P2-1 auth/isolation: `api/auth.py` enforces bearer auth once `JWT_SECRET` or `ADMIN_API_TOKEN` is set (and always in production); tenant-pinned staff JWTs with agent/manager/admin roles; `python -m src.app.issue_jwt` issues tokens; cross-tenant IDs rejected (403/404)
- Per-tenant orchestrator cache replaces the single global orchestrator; `/v1/turn` accepts an optional `tenant_id`
- Idempotency keys are now scoped per tenant; Postgres repo sets `app.tenant_id`/`app.bypass_rls` and `db/schema.sql` defines RLS policies on all tenant tables
- Dashboard accepts a staff/admin bearer token in Settings and sends it on API calls; `/health` reports `auth_required`
- Provider adapters now make real HTTP calls via shared `httpx` helper (`providers/http.py`): OpenAI-compatible LLM with JSON mode/validation + usage tokens, Sarvam ASR/TTS, Twilio SMS/WhatsApp; errors raise `ProviderError` with status-only messages, and LLM failures hand off to a human
- 79 tests passing (provider adapter tests now use `httpx.MockTransport` instead of offline placeholder expectations)
- Telephony: `TELEPHONY_PROVIDER=twilio` now returns real TwiML `<Connect><Stream>` from `/webhook/incoming` and uses the Twilio Calls REST API for stream/end/transfer; webhook appends a short-lived tenant-scoped WS token when `JWT_SECRET` is set
- `/ws/call/{call_id}` now routes audio through ASR â†’ per-tenant orchestrator â†’ TTS, persists the call outcome/turns, triggers human handoff when a tenant fallback number exists, and enforces tenant ownership of the call
- Postgres `add_call` is now an upsert (`ON CONFLICT (id) DO UPDATE`) so call/handoff updates persist; 85 tests passing
- Reminders: each appointment is reminded once per window (tenant-scoped idempotency key); new `src/app/scheduler.py` sweeps all active tenants and starts automatically with `REMINDER_SCHEDULER_ENABLED=true` via FastAPI lifespan; 89 tests passing
- Exotel telephony: TELEPHONY_PROVIDER=exotel uses ExotelTelephonyAdapter with BasicAuth(EXOTEL_API_KEY, EXOTEL_API_TOKEN), App XML stream answer and v1 REST Connect/Hangup/Transfer/Record actions, configurable via EXOTEL_BASE_URL; 103 tests passing
- Media Streams (P1-10/11/13): src/app/telephony/media.py implements G.711 ?-law/PCM16 codec, 16 kHz stereo WAV ? 8 kHz ?-law resampling, Twilio JSON frame parser/builder, and energy-based VAD; /ws/call/{id} segments inbound audio, streams 20 ms PCM chunks to ASR, plays TTS back as chunked ?-law media frames + mark, handles DTMF and clear, and starts consented Twilio recordings; 101 tests passing
- Patient portal (P3-2): POST /v1/patients/history-link issues a 15-minute phone/tenant-scoped HS256 portal token (	yp=portal, distinct from staff bearer tokens), optionally sends it by SMS, and /portal/history?token=... renders bilingual (hi/en) appointments, call history and change trail with HTML escaping; 95 tests passing
- Voice reschedule/cancel: orchestrator detects reschedule/cancel requests deterministically (Hindi/English + LLM fallback intent), locates the caller's next confirmed appointment, reads back the time/doctor, and cancels or rebooks on "yes"/"haan" with 0 extra LLM tokens; already-cancelled reschedule targets fall back to lookup; `parse_time` ignores numeric date tokens; 92 tests passing

## Recommended stack (cost + quality)
- ASR: Sarvam AI (best Hindi + Hinglish, lowest India cost)
- LLM: OpenAI GPT-4o-mini (best structured JSON, â‚¹0.001/call)
- TTS: Sarvam AI (natural Hindi voice)
- SMS/WhatsApp: Twilio (universal, easiest setup)

