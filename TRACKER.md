# Development Tracker — ClinicAI

> Updated with every commit. Placeholders remain intact; external providers are wired only after development.

**Current phase**: Phase 1 — MVP / Happy-path Booking (core domain first)
**Branch**: `main`
**Last updated**: c76cb29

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
| P1-9 | Unit + API test suite | [x] | Commit G | 33 tests passing (domain + API + orchestrator + persistence + security) |

## Phase 1 — Provider integration (pending your platforms)
| ID | Task | Status | Commit | Notes |
|----|------|--------|--------|-------|
| P1-10 | Telephony webhook + WebSocket audio | [~] | Commit G | HMAC verification, tenant lookup, call record & handoff wired; audio stream remains placeholder |
| P1-11 | ASR streaming + VAD | [ ] | — | Placeholder in `providers/asr.py` |
| P1-12 | LLM adapter + JSON schema validation | [ ] | — | Placeholder in `providers/llm.py` |
| P1-13 | TTS streaming | [ ] | — | Placeholder in `providers/tts.py` |
| P1-14 | SMS/WhatsApp confirmations | [ ] | — | Placeholder in `providers/messaging.py` |
| P1-15 | Postgres + Redis persistence | [x] | Commit F | `db/schema.sql`, `postgres_repository.py`, `redis_session.py`, env-selectable |

## Phase 2 — Multi-tenant, history & admin UI
| ID | Task | Status | Commit | Notes |
|----|------|--------|--------|-------|
| P2-1 | Tenant isolation + auth | [ ] | — | |
| P2-2 | Reschedule / cancel APIs + voice flow | [~] | 12d7e59 | API + reschedule/cancel events done; voice reschedule/cancel flow pending |
| P2-3 | Patient call history + appointment history + events | [x] | 48f98d5 | `/v1/history`, patient endpoints, dashboard Patient Lookup panel |
| P2-4 | Admin dashboard web UI (React/TS) | [x] | Commit H | `dashboard/`, bilingual hi/en, 8 panels, Vite build verified |

## Phase 3 — Proactive & Insights
| ID | Task | Status | Commit | Notes |
|----|------|--------|--------|-------|
| P3-1 | Outbound reminders & confirmation IVR | [ ] | — | |
| P3-2 | Analytics dashboard & patient portal | [ ] | — | |

## Provider placeholder status
| Capability | Selector | Adapter | Status |
|------------|----------|---------|--------|
| Telephony | `TELEPHONY_PROVIDER` | `placeholder_twilio` / `placeholder_exotel` | Placeholder |
| ASR | `ASR_PROVIDER` | `placeholder_deepgram` | Placeholder |
| LLM | `LLM_PROVIDER` | `placeholder_generic` | Placeholder |
| TTS | `TTS_PROVIDER` | `placeholder_sarvam` | Placeholder |
| SMS/WhatsApp | `MESSAGING_PROVIDER` | `placeholder_twilio` | Placeholder |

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

## Next actions
1. Choose your registered platforms (doc 11 worksheet) → fill `.env` locally (gitignored).
2. Implement real provider adapters in `src/app/providers/` and register them in `factory.py`
   (telephony audio stream, ASR, LLM, TTS, SMS/WhatsApp).
3. Run `src/app/db/schema.sql` on Postgres and set `REPOSITORY_BACKEND=postgres`, `SESSION_BACKEND=redis`.
4. Build Phase 3: outbound reminders, confirmation IVR, analytics & patient portal.
5. Voice reschedule/cancel flow + recording playback with consent gating.
