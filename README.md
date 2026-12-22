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
