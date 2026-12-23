# 12 — Cost Analysis (Pre-Deployment Research)

> This document is for **research phase only** — no real API keys are required.
> All figures are approximate and should be validated with your chosen providers.

## Purpose

Estimate the **per-booking cost** and **monthly infrastructure cost** for ClinicAI before committing to any platform. This helps you:

- Compare modality costs (ASR + LLM + TTS + SMS)
- Decide which providers to register for
- Set realistic `.env` values for `REPOSITORY_BACKEND` and `SESSION_BACKEND`
- Budget for Phase 1 MVP and Phase 2-3 scaling

All costs are **indicative only** — actual pricing varies by region, volume, and contract.

---

## 1. Per-Booking Cost Breakdown (Typical Call = 3 minutes)

| Component | Sarvam AI + OpenAI GPT-4o-mini | Deepgram + OpenAI GPT-4o-mini | Google Cloud + OpenAI GPT-4o-mini |
|-----------|-------------------------------|-------------------------------|-----------------------------------|
| **ASR** (3 min audio) | ₹0.15 | ₹0.06 | ₹0.07 |
| **LLM** (~1.3k tokens/input + 240 tokens/output) | ₹0.001 | ₹0.001 | ₹0.001 |
| **TTS** (≈80 chars spoken) | ₹0.01 | ₹0.016 | ₹0.016 |
| **SMS Confirmation** | ₹0.15 | ₹0.15 | ₹0.15 |
| **WhatsApp Confirmation** | — | ₹0.50 | ₹0.50 |
| **Subtotal (SMS-only)** | **₹0.27** | **₹0.23** | **₹0.24** |
| **Subtotal (with WhatsApp)** | N/A | **₹0.73** | **₹0.75** |

**Key insights**:
- **LLM cost is negligible** (~₹0.001/call) after token optimization (doc 06)
- **ASR is the largest variable cost** — choose wisely based on Hindi/Hinglish quality
- **WhatsApp doubles the messaging cost** — SMS is sufficient for confirmations
- **Total per booking**: ~₹0.30-₹0.80 depending on modalities

---

## 2. Monthly Cost Estimate (100 Bookings/Day)

| Component | Monthly Cost (100 bookings/day) |
|-----------|--------------------------------|
| **ASR** (3 min/call) | Sarvam: ₹450 | Deepgram: ₹180 | Google: ₹210 |
| **LLM** (~1.3k tokens/call) | OpenAI GPT-4o-mini: ₹40 | Google Gemini Flash: ₹20 | Anthropic Haiku: ₹15 |
| **TTS** (~80 chars/call) | Sarvam AI: ₹24 | ElevenLabs: ₹38 | Google Cloud: ₹30 |
| **SMS confirmations** | ₹450 (100 × ₹0.45) | — | — |
| **Infrastructure** (Postgres + Redis hosting) | ₹500-₹1,000 (managed) | — | — |
| **Total (SMS only)** | **~₹950-₹1,100** | **~₹650-₹870** | **~₹700-₹920** |
| **Total (with WhatsApp 10%)** | N/A | **~₹850-₹1,170** | **~₹950-₹1,320** |

**Assumptions**: 100% Hindi/English calls, 3 min avg duration, 1.3k LLM tokens/call, 80 char TTS, 100 bookings/day, 30 days/month.

---

## 3. Provider Cost Comparison Matrix

| Modality | Sarvam AI | Deepgram | OpenAI GPT-4o-mini | Google Cloud |
|----------|-----------|----------|-------------------|--------------|
| **Hindi quality** | ⭐⭐⭐⭐⭐ (native) | ⭐⭐⭐⭐ (good) | ⭐⭐⭐ (variable) | ⭐⭐⭐⭐ (good) |
| **Hinglish handling** | ⭐⭐⭐⭐⭐ (optimized) | ⭐⭐⭐⭐ (good) | ⭐⭐⭐ (variable) | ⭐⭐⭐⭐ (good) |
| **Phone-line robustness** | ⭐⭐⭐ (ok) | ⭐⭐⭐⭐⭐ (excellent) | ⭐⭐⭐ (good) | ⭐⭐⭐ (good) |
| **Cost (per call)** | Lowest for Hindi | Moderate | Lowest globally | Moderate |
| **Latency** | Good | Excellent | Very Good | Good |
| **Setup complexity** | Easy (India-focused) | Easy | Easy | Moderate (cloud setup) |

---

## 4. Recommended Stack (Cost + Quality Balance)

| Modality | Recommended Provider | Why |
|----------|---------------------|-----|
| **ASR** | **Sarvam AI** | Best Hindi + Hinglish, lowest cost for Indian market, easy .env config |
| **LLM** | **OpenAI GPT-4o-mini** | Best structured JSON reliability, ₹0.001/call, predictable quality |
| **TTS** | **Sarvam AI** | Natural Hindi voice, India-optimized, low cost | 
| **SMS/WhatsApp** | **Twilio** | Universal, easy setup, both channels, predictable per-message cost |

**Total estimated per-booking cost**: **₹0.30–₹0.45** (SMS confirmations only)
**Estimated monthly cost (100 bookings/day)**: **₹950–₹1,100**

---

## 5. How to Research Your Own Costs

### Step 1: Create `.env` with placeholder keys
```env
# From .env.example — leave keys empty for now
ASR_PROVIDER=placeholder_deepgram
ASR_API_FORMAT=placeholder_deepgram
ASR_BASE_URL=
ASR_MODEL=
ASR_API_KEY=

LLM_PROVIDER=placeholder_generic
LLM_API_FORMAT=openai_compatible
LLM_BASE_URL=
LLM_MODEL=
LLM_API_KEY=

TTS_PROVIDER=placeholder_sarvam
TTS_API_FORMAT=placeholder_sarvam
TTS_BASE_URL=
TTS_MODEL=
TTS_API_KEY=

SMS_AUTH_TOKEN=
SMS_PROVIDER_BASE_URL=
```

`src/app/config.py` loads `.env` automatically with `python-dotenv`; real process
environment variables take precedence over values in the file.

### Step 2: Sign up for free tiers
- **Sarvam AI**: Free tier available for Indian languages
- **OpenAI**: $5 free credit (lasts ~500K tokens ≈ 380K calls at 1.3k tokens/call)
- **Twilio**: Free trial with ~$15 credit (≈ 150 SMS messages)
- **Deepgram**: Free tier available

### Step 3: Test with the existing scaffold
```bash
# Run existing tests (no API keys needed)
python -m pytest -q

# The app boots with in-memory repository —
# no external calls are made until you populate .env
```

### Step 4: Compare actual costs
After integrating your chosen adapters, track:
- `tokens_in` / `tokens_out` per call (from LLM telemetry)
- ASR latency and accuracy on Hindi/Hinglish samples
- TTS naturalness rating (1-5 scale)
- SMS/WhatsApp delivery rate and cost per message

---

## 6. Final Recommendation Summary

| Decision | Recommendation | Rationale |
|----------|----------------|-----------|
| **ASR** | **Sarvam AI** | Best Hindi + Hinglish quality, India-optimized pricing, easy .env config |
| **LLM** | **OpenAI GPT-4o-mini** | Best structured JSON output, ₹0.001/call, reliable, predictable |
| **TTS** | **Sarvam AI** | Natural Hindi voice, India-optimized, ₹0.01/char |  |
| **SMS/WhatsApp** | **Twilio** | Universal, easiest setup, both channels, ₹0.10/SMS + ₹0.50/WhApp |

**Total estimated cost**: ₹0.30–₹0.45 per booking, ₹950–₹1,100/month at 100 bookings/day

**Next steps**:
1. Sign up for free tiers on the recommended platforms
2. Populate `.env` with your keys
3. Run `python -m pytest -q` to verify integration
4. Monitor telemetry (`tokens_in`, `tokens_out`, `llm_calls`) to validate cost model
5. Adjust `.env`/`factory.py` if you want to swap providers later (no code changes needed)

---

*This document is research-only. No real API keys should be committed. All values are approximate and should be validated with your chosen providers before production deployment.*