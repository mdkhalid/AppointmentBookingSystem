# ClinicAI — AI Voice Agent for Clinics & Appointment Booking

> A bilingual (Hindi + English) AI voice agent that answers clinic calls, understands patient intent, and books / reschedules / cancels appointments — 24×7 — using minimal LLM tokens and an event-driven, horizontally scalable architecture.

## Documentation Index

| # | Document | Purpose |
|---|----------|---------|
| 01 | [Idea & Vision](docs/01-idea-vision.md) | Problem, solution, value proposition, differentiators, success metrics |
| 02 | [Product Requirements (PRD)](docs/02-prd.md) | Personas, user stories, functional & non-functional requirements, acceptance criteria |
| 03 | [Phase-wise Roadmap](docs/03-phase-wise-roadmap.md) | Phases 0–4 with scope, deliverables, timeline, exit criteria |
| 04 | [High-Level Design (HLD)](docs/04-hld.md) | Architecture, components, data flow, tech stack, deployment, multi-tenancy |
| 05 | [Low-Level Design (LLD)](docs/05-lld.md) | State machine, DB schema, API contracts, prompts, algorithms, error handling |
| 06 | [Token Optimization](docs/06-token-optimization.md) | Strategies to minimize LLM cost & latency without hurting UX |
| 07 | [Bilingual Voice Design](docs/07-bilingual-voice-design.md) | Hindi/English/Hinglish handling — ASR, LLM, TTS, UX patterns |
| 08 | [Scalability & Cost](docs/08-scalability-cost.md) | Scaling model, capacity planning, unit economics, cost controls |
| 09 | [Decision Log](docs/09-decision-log.md) | Architecture decisions (ADRs), trade-offs, alternatives considered |
| 10 | [Admin Dashboard & User History](docs/10-admin-dashboard-and-history.md) | Phone capture + consent, patient call/appointment history, admin panels, history scalability |
| 11 | [Provider Setup](docs/11-provider-setup.md) | Bring your own registered platforms; swap LLM/telephony/ASR/TTS/SMS via `.env` + factory |

## Quick Summary

- **What it is**: A phone-based voice agent for clinics that replaces/augments the front desk for appointment booking.
- **Why it matters**: Clinics lose calls and patients wait; an always-on agent books instantly in the caller's language.
- **How it stays cheap**: Compact state machine, tiny system prompts, one LLM call per turn, structured JSON outputs, deterministic parsing for common slots, aggressive caching.
- **How it scales**: Stateless async workers + Redis session store + queue-based telephony events + multi-tenant Postgres.
- **Languages**: Hindi, English, and natural Hinglish code-mixing, auto-detected per call.

## How to use this repo

1. Read `01` → `03` for the "what" and "when".
2. Read `04` → `05` for the "how".
3. Read `06` → `08` for the cross-cutting constraints (cost, language, scale).
4. `09` records why choices were made so the team doesn't relitigate them.
5. Read `10` → `11` for admin/history design and how to plug in your own platforms.

## Integration status

Offline placeholders stay the default so local tests need no external accounts; switch the `*_PROVIDER` selectors in `.env` to use real providers.

| Area | Where | Status |
|------|-------|--------|
| Provider selectors + keys | `.env` (from `.env.example`) | Ready — switch selector to `openai`, `sarvam_ai`, `twilio` |
| LLM | `src/app/providers/llm.py` | Real HTTP (OpenAI-compatible JSON mode, validated, token usage) |
| ASR | `src/app/providers/asr.py` | Real HTTP per utterance (Sarvam); streaming/VAD pending |
| TTS | `src/app/providers/tts.py` | Real HTTP (Sarvam Bulbul); chunked streaming pending |
| SMS/WhatsApp | `src/app/providers/messaging.py` | Real REST (Twilio SMS + WhatsApp) |
| Telephony | `src/app/providers/telephony.py` | Real Twilio TwiML answer + Calls REST (end/transfer/stream, consented recordings) and real Exotel v1 REST + App XML (`TELEPHONY_PROVIDER=exotel`, validate endpoints against your account) |
| Webhook + WebSocket audio | `src/app/main.py`, `src/app/telephony/media.py` | HMAC signature, tenant lookup, TwiML or JSON answer; Twilio Media Streams JSON/base64 μ-law frames → G.711 decode → energy VAD → chunked ASR → orchestrator → TTS → chunked μ-law `media`/`mark`/`clear` playback; DTMF and consented call recording via Twilio Recordings API |
| Reminders | `src/app/reminders.py`, `scheduler.py` | Deduped SMS reminders (per tenant/appointment); enable in-process sweep with `REMINDER_SCHEDULER_ENABLED=true` or call `POST /v1/tenants/{id}/reminders/run` from cron |
| Patient history portal | `src/app/api/portal.py`, `core/security.py` | Bilingual hi/en "My history" page at `/portal/history?token=...` via short-lived phone/tenant-scoped signed links issued by `POST /v1/patients/history-link` (requires `JWT_SECRET` or `WEBHOOK_SIGNING_SECRET`) |
| Postgres + Redis persistence | `src/app/db/schema.sql`, `postgres_repository.py`, `redis_session.py` | Implemented with RLS context; run schema on Postgres |
| Cost/rate figures | Docs 06, 08, 11 worksheet | Phase 0 vendor validation |

---
*Version 0.1 — Draft for review. All numbers are planning estimates and should be validated during Phase 0.*

## Sensitive files — never commit

`.gitignore` blocks secrets, credentials, keys, recordings, patient data, DB dumps, and local-only docs from being pushed.

- Put anything confidential in **`docs/private/`** — the entire folder is gitignored and stays on your machine only.
- Keep team design docs in `docs/` (versioned). Name any sensitive doc with `-confidential` / `_internal` to be ignored anywhere in the repo.
- `.gitignore` does **not** untrack a file that was already committed. Run `git rm --cached <file>` before committing the ignore rule.
- If sensitive data already reached history, purge it with `git filter-repo` or BFG before pushing.

Required before any deployment: create `.env` locally from a safe template (`.env.example` stays tracked; real `.env` never does).

## Tokens & secrets — handling rules

- **Never put a real token, key, or password in a file, doc, prompt, log, or dashboard.** All secrets come from `.env` / a secret manager at runtime.
- `.env.example` contains **empty placeholders only** — it is tracked; your filled `.env` is not.
- Tokens are masked everywhere: logs show `sk-…abcd`, traces show token **counts** (`tokens_in`, `tokens_out`) but never raw prompt text or auth headers.
- The admin dashboard shows aggregated token **usage/cost**, never the secret itself.
- Rotate any token that was ever pasted into a doc, ticket, or chat. `.gitignore` cannot undo an exposure.

## Local development (placeholders only)

```bash
python -m pytest -q                          # tests, no external APIs needed
python -m ruff check src tests               # lint + import/style checks
python -m uvicorn src.app.main:app --reload  # http://127.0.0.1:8000/docs
```

`python-dotenv` loads a local `.env` automatically (process environment variables win).
The app boots with a seeded demo clinic (`t_demo`, Dr Sharma & Dr Patel) using an
in-memory repository. Try `GET /v1/availability`, `POST /v1/turn`, `POST /v1/appointments`,
`GET /v1/history`, `POST /v1/calls/{id}/confirm`, and `GET /v1/analytics/overview`.
Progress is tracked in [TRACKER.md](TRACKER.md).

Admin dashboard (React/TS, bilingual): `cd dashboard && npm install && npm run dev` → http://127.0.0.1:5173.

## API auth & tenant isolation

- **Local dev**: with neither `JWT_SECRET` nor `ADMIN_API_TOKEN` set and `APP_ENV=development`, auth is off so the demo dashboard and tests work immediately.
- **Enforced**: as soon as either secret is set (or `APP_ENV=production`), every `/v1/*` route needs `Authorization: Bearer <token>`. Production with no auth secret refuses protected routes with `503`.
- **Platform admin**: send `ADMIN_API_TOKEN` directly — full access across all tenants.
- **Clinic staff**: issue a tenant-scoped HS256 JWT signed with `JWT_SECRET`:
  ```bash
  python -m src.app.issue_jwt --tenant t_demo --role admin --subject staff@clinic
  ```
  Roles: `agent` (availability, appointments, calls/handoffs), `manager` (+ analytics, patient history), `admin` (+ tenant config, reminder runs). Tokens default to an 8h lifetime (`--ttl` seconds).
- **Isolation**: tenant-bound tokens always resolve to their own tenant — naming another tenant in a query/body/path returns `403`, and another tenant's call IDs return `404`. `GET /v1/tenants` lists only the caller's tenant for staff tokens, all tenants for platform admin. Idempotency keys are scoped per tenant; Postgres row-level security policies live in `src/app/db/schema.sql`.
- **Telephony WebSocket**: `/ws/call/{call_id}?token=<jwt>` when auth is enabled.
- **Dashboard**: paste a staff/admin token in *Settings → Staff / Admin API Token → Save Token* (kept in browser localStorage, sent as Bearer).

## Provider-agnostic by design

No LLM, telephony, ASR, TTS, or SMS vendor is hardcoded. Select providers in `.env`
(`LLM_PROVIDER`, `TELEPHONY_PROVIDER`, `ASR_PROVIDER`, `TTS_PROVIDER`, `MESSAGING_PROVIDER`)
and register your adapters in `src/app/providers/factory.py`. Any model or platform you already have
registered can be used. See [doc 11](docs/11-provider-setup.md) for the 3-step adapter guide.

Real adapters currently included: `LLM_PROVIDER=openai` (any OpenAI-compatible endpoint via `LLM_BASE_URL`), `ASR_PROVIDER=sarvam_ai`, `TTS_PROVIDER=sarvam_ai`, `MESSAGING_PROVIDER=twilio`, and `TELEPHONY_PROVIDER=twilio` (TwiML `<Connect><Stream>` answer + Calls REST for end/transfer/stream; set `PUBLIC_BASE_URL` to your public `wss://` host). Telephony webhook media-stream tokens are issued automatically as short-lived tenant-scoped JWTs when `JWT_SECRET` is set.

## AI dev agent folders — never commit

Local folders from coding agents (`.opencode/`, `.claude/`, `.cursor/`, `.windsurf/`, `.commandcode/`, `.codex/`, `.mcp.json`, `agent-sessions/`, etc.) and local shell/command history (`.bash_history`, `.pshistory`, `.command_history`) are gitignored automatically, including their session history, memory, and MCP credentials. Use `git rm -r --cached <folder>` if one was already staged; shared, intentional project config can be force-added with `git add -f` only after checking it contains no secrets.
