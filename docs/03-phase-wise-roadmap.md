# 03 — Phase-wise Development Roadmap

Each phase has a clear scope, deliverables, and **exit criteria** (a gate that must be met before the next phase starts).

---

## Phase 0 — Discovery & Design (2 weeks)

**Goal**: Validate assumptions, freeze architecture, set up skeletal infra.

| Work item | Detail |
|-----------|--------|
| Clinic interviews | 5–10 clinics: call patterns, languages, hours, existing tools |
| Baseline metrics | Current missed-call rate, no-show rate, AHT |
| Provider selection | Telephony, ASR, LLM, TTS, SMS vendors; cost comparison |
| Architecture sign-off | Approve HLD (doc 04) and ADRs (doc 09) |
| Prompt design v0 | Hindi + English system prompts, JSON schema, few-shot examples |
| Dev/staging infra | Cloud accounts, Docker/K8s base, CI/CD, secrets |
| Test plan | Call-scripts, eval set of 100 utterances (Hindi/English/Hinglish) |

**Exit criteria**: Signed HLD; chosen vendors; eval set ready; infra reachable.

---

## Phase 1 — MVP / Happy-path Booking (5–6 weeks)

**Goal**: One clinic, inbound booking, Hindi + English, deterministic and cheap.

| Work item | Detail |
|-----------|--------|
| Telephony integration | Inbound answer, streaming audio, recording, DTMF fallback |
| Conversation engine | Compact state machine + 1 LLM call/turn + structured JSON |
| Bilingual ASR/TTS | Language detection, constrained grammars, TTS per language |
| Booking core | Slot lookup, confirmation, atomic DB write |
| DB schema | Clinics, doctors, slots, appointments, calls |
| Basic admin | CLI/config to set doctors & hours for one clinic |
| Observability | Per-call trace, token/cost counters, basic dashboard |
| Eval harness | Run 100-script eval, measure intent & slot accuracy |

**Exit criteria**:
- ≥ 60% booking completion on eval scripts
- Intent accuracy ≥ 90%
- p95 turn latency ≤ 1.2s
- Zero double-bookings in load test
- Cost per booking ≤ ₹2

---

## Phase 2 — Multi-tenant & Management (4 weeks)

**Goal**: Many clinics; reschedule/cancel; confirmations; human handoff.

| Work item | Detail |
|-----------|--------|
| Multi-tenancy | Tenant isolation, per-clinic config & prompts, auth |
| Reschedule / cancel | Lookup by phone, modify existing booking |
| SMS + WhatsApp confirmations | Templates in Hindi/English, delivery status |
| Human handoff | Warm transfer + structured summary to staff UI |
| Admin dashboard Web UI | Live calls, doctors/hours/holidays, appointments calendar, patient lookup with full history, handoff queue |
| Patient history | Call history + appointment history + change trail; voice lookup; one-time SMS/WhatsApp history link |
| Hinglish support | Code-mixed NLU improvements, eval expansion |
| Safety guardrails | Emergency detection, "no medical advice" enforcement |
| Consent & audit | Spoken consent prompt, patient record by phone, audit log, retention policy |

**Exit criteria**:
- 10 clinics onboarded without code changes
- Reschedule/cancel success ≥ 85%
- Handoff summary correct ≥ 95%
- Hinglish intent accuracy ≥ 88%

---

## Phase 3 — Proactive & Insights (4 weeks)

**Goal**: Reduce no-shows, give clinics value beyond booking.

| Work item | Detail |
|-----------|--------|
| Outbound reminders | Auto-call/SMS/WhatsApp 24h & 2h before appointment |
| Confirmation IVR | "Press 1 to confirm" → updates no-show prediction |
| Waitlist / auto-fill | Fill cancelled slots from waitlist automatically |
| Analytics dashboard | Bookings, no-shows, language mix, cost, satisfaction, history trends |
| Patient web portal | Phone-OTP login → "My history" (calls + appointments), rebook button, hi/en toggle |
| Ratings/feedback | Post-call "press 1–5" or one-tap SMS survey |
| Prompt/flow versioning | Config-driven prompt versions, A/B testing |
| Mid-call language switch | "English please" / "हिंदी में बोलें" |

**Exit criteria**:
- No-show rate down ≥ 20% vs. baseline (pilot clinics)
- Reminder confirmation rate ≥ 60%
- Dashboard live for all pilot clinics

---

## Phase 4 — Scale & Optimization (ongoing)

**Goal**: Higher volume, lower cost, self-improvement.

| Work item | Detail |
|-----------|--------|
| Horizontal autoscaling | K8s HPA on queue depth / concurrent calls |
| Caching & prompt compression | FAQ cache, semantic cache, shorter prompts |
| Distillation | Train a small classifier for intent (replace LLM classification) |
| Advanced slots | Multiple doctors, recurring appointments, insurance (optional) |
| Voice customization | Per-clinic voice, brand greeting |
| Self-learning loop | Mine failed calls → new eval cases → prompt updates |
| Multi-region | Mumbai + Singapore for resilience |

**Exit criteria**:
- 10k concurrent calls, 100k calls/day
- Cost per booking ≤ ₹0.8
- p95 turn latency ≤ 0.8s
- Human handoff ≤ 10%

---

## 3.1 Phase dependency map

```
Phase 0 ──▶ Phase 1 ──▶ Phase 2 ──▶ Phase 3 ──▶ Phase 4
   │           │           │           │           │
 Design     MVP core   Multi-tenant  Proactive    Scale &
 freeze     booking    + handoff     + insights   optimize
```

## 3.2 Release cadence

- **Sprint length**: 2 weeks.
- **Demo**: End of every sprint with real phone calls.
- **Go/No-go**: Exit-criteria review at each phase boundary.

## 3.3 Risk buffer

Add **15–20% buffer** to each phase for telephony-provider quirks and language-quality tuning — this is the most common source of slippage.
