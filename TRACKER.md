# Development Tracker — ClinicAI

> Updated with every commit. Placeholders remain intact; external providers are wired only after development.

**Current phase**: Phase 1 — MVP / Happy-path Booking (core domain first)
**Branch**: `main`
**Last updated**: `99bd6e8`

## Status legend
`[ ]` Not started · `[~]` In progress · `[x]` Done · `[!]` Blocked

---

## Phase 0 — Discovery & Design
| ID | Task | Status | Commit | Notes |
|----|------|--------|--------|-------|
| P0-1 | Idea & vision doc | [x] | d69b25a | `docs/01-idea-vision.md` |
| P0-2 | PRD & acceptance criteria | [x] | d69b25a | `docs/02-prd.md` |
| P0-3 | Phase-wise roadmap | [x] | d69b25a | `docs/03-phase-wise-roadmap.md` |
| P0-4 | HLD | [x] | d69b25a | `docs/04-hld.md` |
| P0-5 | LLD | [x] | d69b25a | `docs/05-lld.md` |
| P0-6 | Token optimization, bilingual, scale/cost, ADRs | [x] | d69b25a | `docs/06`–`09` |
| P0-7 | Admin dashboard & user history design | [x] | d69b25a | `docs/10-admin-dashboard-and-history.md` |
| P0-8 | Vendor-agnostic provider setup guide | [x] | 1a197b2 | `docs/11-provider-setup.md` |
| P0-9 | Secret/token ignore rules & dev-agent folder exclusions | [x] | 1a197b2 | `.gitignore`, `.env.example`, `README.md` |

## Phase 1 — Core domain (no external providers)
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
| P1-9 | Unit + API test suite | [x] | 99bd6e8 | 69 tests passing (domain, API, orchestrator, persistence, security, providers, reminders, auth) |

## Phase 1 — Provider integration (pending your platforms)
| ID | Task | Status | Commit | Notes |
|----|------|--------|--------|-------|
| P1-10 | Telephony webhook + WebSocket audio | [~] | Commit M | HMAC webhook, tenant lookup, call records, handoff + `/ws/call/{id}` route wired; audio/ASR/TTS adapters are still placeholders (no live media stream) |
| P1-11 | ASR streaming + VAD | [~] | Commit J | `sarvam_ai` adapter registered in factory; streaming/VAD remains placeholder (`PLACEHOLDER_SARVAM_TRANSCRIPT`) |
| P1-12 | LLM adapter + JSON schema validation | [ ] | — | Placeholder in `providers/llm.py`; `openai` adapter builds request payload but HTTP call + JSON validation not wired |
| P1-13 | TTS streaming | [~] | Commit K | `sarvam_ai` TTS adapter registered in factory; synthesis is placeholder (`b"PLACEHOLDER_SARVAM_TTS_AUDIO"`) |
| P1-14 | SMS/WhatsApp confirmations | [~] | — | Placeholder in `providers/messaging.py`; `twilio` adapter registered but REST calls not wired |
| P1-15 | Postgres + Redis persistence | [x] | Commit F | `db/schema.sql`, `postgres_repository.py`, `redis_session.py`, env-selectable |

## Phase 2 — Multi-tenant, history & admin UI
| ID | Task | Status | Commit | Notes |
|----|------|--------|--------|-------|
| P2-1 | Tenant isolation + auth | [x] | 99bd6e8 | `api/auth.py`, HS256 staff JWTs (`python -m src.app.issue_jwt`), `ADMIN_API_TOKEN` platform admin, RBAC (agent/manager/admin), tenant resolution on every route, WS token, per-tenant idempotency, Postgres RLS policies |
| P2-2 | Reschedule / cancel APIs + voice flow | [~] | 12d7e59 | Reschedule/cancel APIs + events done; voice flow depends on placeholder ASR/TTS/LLM adapters |
| P2-3 | Patient call history + appointment history + events | [x] | 48f98d5 | `/v1/history`, patient endpoints, dashboard Patient Lookup panel |
| P2-4 | Admin dashboard web UI (React/TS) | [x] | c76cb29 | `dashboard/`, bilingual hi/en, 8 panels, Vite build verified |

## Phase 3 — Proactive & Insights
| ID | Task | Status | Commit | Notes |
|----|------|--------|--------|-------|
| P3-1 | Outbound reminders & confirmation IVR | [~] | — | Reminder service + endpoints (`/v1/calls/{id}/confirm`, `/v1/tenants/{id}/reminders/run`) wired and tested; scheduler not set up, messaging provider is a placeholder |
| P3-2 | Analytics dashboard & patient portal | [~] | — | Repository analytics + `/v1/analytics/overview` and dashboard analytics panel ready; patient portal not built |

## Provider placeholder status
| Capability | Selector | Adapter | Status |
|------------|----------|---------|--------|
| Telephony | `TELEPHONY_PROVIDER` | `placeholder_twilio` / `placeholder_exotel` | Placeholder |
| ASR | `ASR_PROVIDER` | `placeholder_deepgram` / `sarvam_ai` | Placeholder (no network call yet) |
| LLM | `LLM_PROVIDER` | `placeholder_generic` / `openai` | Placeholder (no network call yet) |
| TTS | `TTS_PROVIDER` | `placeholder_sarvam` / `sarvam_ai` | Placeholder (no network call yet) |
| SMS/WhatsApp | `MESSAGING_PROVIDER` | `placeholder_twilio` / `twilio` | Placeholder (no network call yet) |

## Commit log
| Commit | Message |
|--------|---------|
| d69b25a | Initial Commit — docs 01–10, `.gitignore`, `.env.example`, `README.md` |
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

## Next actions
1. Research costs using `docs/12-cost-analysis.md` — compare Sarvam AI / Deepgram / OpenAI / Google options
2. Sign up for free tiers on chosen platforms (recommended: Sarvam AI ASR, OpenAI GPT-4o-mini LLM, Sarvam AI TTS, Twilio SMS/WhatsApp)
3. Fill `.env` with your keys (gitignored, never commit real values); it is loaded automatically by `config.py`
4. Wire real provider calls in `src/app/providers/` (ASR, LLM, TTS, SMS/WhatsApp) and register new adapters in `factory.py`
5. Run `src/app/db/schema.sql` on Postgres and set `REPOSITORY_BACKEND=postgres`, `SESSION_BACKEND=redis`.
6. Add a scheduler/cron job that calls `POST /v1/tenants/{tenant_id}/reminders/run` (or `check_and_send_reminders`), authenticated with an admin/platform token
7. Add analytics patient portal and voice reschedule/cancel flow.
8. Extend dashboard with multi-tenant selection (currently fixed to `t_demo`) and role-aware panels; production Postgres role must be a non-owner subject to RLS.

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

## Recommended stack (cost + quality)
- ASR: Sarvam AI (best Hindi + Hinglish, lowest India cost)
- LLM: OpenAI GPT-4o-mini (best structured JSON, ₹0.001/call)
- TTS: Sarvam AI (natural Hindi voice)
- SMS/WhatsApp: Twilio (universal, easiest setup)
