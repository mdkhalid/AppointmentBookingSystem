# 01 — Idea & Vision

## 1.1 One-line idea

An AI voice agent that answers a clinic's phone line in **Hindi or English**, understands what the patient wants, checks real-time doctor availability, and books / reschedules / cancels an appointment — with zero app download and minimal token cost.

## 1.2 Problem

| Stakeholder | Pain today |
|-------------|-----------|
| **Patients** | Phone lines busy, hold music, language barrier, can't book outside clinic hours, repeat personal details every time |
| **Clinics / front desk** | High call volume, no-shows, manual logging errors, staff cost, missed calls after hours |
| **Doctors** | Poor schedule utilization, gaps from cancellations, admin overhead |

Indian clinics especially serve a **bilingual / Hinglish** population. Most existing booking tools are English-only web forms — a poor fit for walk-in-heavy, phone-first patients.

## 1.3 Solution

A **voice-first, multilingual agent** placed in front of the clinic's phone number (via Twilio / Exotel):

1. Patient calls the clinic number.
2. Agent greets in the caller's language (auto-detected or chosen).
3. Agent understands intent using a small, fast LLM with structured output.
4. Agent checks live availability from the clinic's calendar / DB.
5. Agent confirms details, books, and sends SMS/WhatsApp confirmation.
6. If it can't help, it warm-transfers to a human with a call summary.

Everything is designed to be **cheap per call** and **fast to respond** (< 1s turn latency).

## 1.4 Value proposition

- **For patients**: "Call and book in your own language, any time." No app, no form, no waiting.
- **For clinics**: Fewer missed calls, fewer no-shows, lower front-desk load, higher doctor utilization.
- **For operators**: Multi-tenant SaaS — one platform, many clinics.

## 1.5 Differentiators

| Differentiator | Why it matters |
|----------------|----------------|
| **Hindi-first, Hinglish-native** | Most voice agents are English-only; this is built for India from day one |
| **Token-lean architecture** | Deterministic state machine + compact prompts = ~10–30× cheaper than naive LLM agents |
| **Phone-first UX** | Works on any ₹ feature phone; no smartphone / data / app required |
| **Human handoff with context** | Agent never traps a caller; passes a structured summary to staff |
| **Multi-tenant by design** | Each clinic gets its own doctors, slots, languages, branding |

## 1.6 Success metrics (north star)

| Metric | Target (MVP) | Target (Scale) |
|--------|--------------|----------------|
| Booking completion rate (calls → confirmed booking) | ≥ 60% | ≥ 80% |
| Average handle time (AIT) | ≤ 90s | ≤ 60s |
| Intent accuracy | ≥ 90% | ≥ 95% |
| Language mismatch (wrong language spoken) | ≤ 5% | ≤ 2% |
| No-show rate reduction vs. baseline | — | ≥ 20% |
| Cost per completed booking | ≤ ₹2 | ≤ ₹0.8 |
| p95 turn latency | ≤ 1.2s | ≤ 0.8s |
| Human handoff rate | ≤ 25% | ≤ 10% |

## 1.7 Target users

- **Primary**: Patients (first-time and repeat) calling Indian clinics; Hindi/English/Hinglish speakers; low digital literacy; mobile-first.
- **Secondary**: Clinic front-desk staff, clinic owners, doctors.
- **Tertiary**: Platform admins / operations.

## 1.8 Scope boundaries (what this is NOT)

- Not a general-purpose chatbot — it is appointment-focused.
- Not a medical diagnostic tool — it never gives medical advice (safety guardrail).
- Not a replacement for emergency services — emergencies are immediately routed to human / emergency number.
- Not a payments system in Phase 1 (no online fee collection).

## 1.9 Risks & mitigations

| Risk | Mitigation |
|------|-----------|
| ASR errors in noisy Indian phone lines | Language-constrained ASR, short utterances, confirm-critical-slots, repeat option |
| LLM hallucinating slots | Structured JSON output + server-side validation against DB; never trust LLM for final availability |
| Privacy of health-adjacent data | Encrypt PII at rest, minimal retention, consent prompt, audit logs |
| Cost blowup from long calls | Hard turn limits, compact context, per-call token budget, caching |
| Caller frustration | Fast fallback to human, "say 'person' anytime", positive confirmations |

## 1.10 Vision statement

> *"Every clinic, regardless of size, should be able to answer every patient call in the patient's own language and book the right appointment instantly — without adding staff."*

## 1.11 Data, phone numbers & history

- **Phone number is captured** automatically from caller ID at answer, and linked to a patient record after a short spoken consent prompt. It is the patient's identity — no app or login required. It powers repeat-booking, confirmations, and history.
- **Every patient has a history**: a complete **call history** (time, language, intent, outcome, duration, recording if consented) and an **appointment history** (doctor, date/time, status, and an immutable change trail of created/rescheduled/cancelled events).
- **Accessible two ways**: by voice ("show my previous appointments") and via a secure one-time SMS/WhatsApp link / web portal (Phase 2–3).
- **Admin dashboard**: staff and clinic owners get role-based panels — live calls, appointments calendar, patient lookup with full history, analytics, and clinic/agent configuration.
- **Scalable by design**: stateless workers, Redis sessions, event-driven side effects, Postgres read replicas + monthly partitioning of history tables (see docs 04, 08 and 10).
