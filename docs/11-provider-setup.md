# 11 — Provider Setup (Bring Your Own Registered Platforms)

> **No vendor is locked in.** Every external capability is selected by an env variable and resolved through `src/app/providers/factory.py`. Use whichever platforms you already have accounts with.

## 11.1 The five swappable capabilities

| Capability | Env selector | Interface | Registered keys in `factory.py` | Network calls |
|------------|--------------|-----------|--------------------------------|---------------|
| Telephony / calls | `TELEPHONY_PROVIDER` | `TelephonyProvider` | `placeholder_twilio`, `placeholder_exotel`, `twilio` | `twilio` = TwiML stream answer + Calls REST (end/transfer/stream); Exotel placeholder |
| Speech-to-text | `ASR_PROVIDER` | `ASRProvider` | `placeholder_deepgram`, `sarvam_ai` | `sarvam_ai` = real HTTP (multipart audio → transcript) |
| Language model | `LLM_PROVIDER` | `LLMProvider` | `placeholder_generic`, `openai` | `openai` = real HTTP (OpenAI-compatible Chat Completions, JSON validated) |
| Text-to-speech | `TTS_PROVIDER` | `TTSProvider` | `placeholder_sarvam`, `sarvam_ai` | `sarvam_ai` = real HTTP (base64 WAV decoded) |
| SMS / WhatsApp | `MESSAGING_PROVIDER` | `MessagingProvider` | `placeholder_twilio`, `twilio` | `twilio` = real REST (SMS + WhatsApp) |

> Placeholder keys make no network calls and are the default in `.env.example`, so local dev/tests work offline. Real adapters read their keys from `.env`; calls raise `ProviderError` with status-only messages (never keys, prompts or transcripts).

## 11.2 Quick start with your accounts

1. Copy `.env.example` → `.env` (`.env` is gitignored; never commit it).
2. Set the five `*_PROVIDER` selectors and fill in only the keys for the platforms you use.
3. For the LLM set:
   - `LLM_API_FORMAT` — `openai_compatible` | `gemini` | `anthropic` | `custom`
   - `LLM_BASE_URL` — your provider endpoint (or local Ollama/vLLM URL)
   - `LLM_MODEL` — any model name you have access to
   - `LLM_API_KEY` — from `.env`, never in code
4. Run `uvicorn src.app.main:app --reload` → `/health` lists which secret **field names** are unset (never values).

### Mix and match freely
You can combine any registered platforms, e.g.:
```
TELEPHONY_PROVIDER=<your telephony>
ASR_PROVIDER=<your ASR>
LLM_PROVIDER=<your LLM>
TTS_PROVIDER=<your TTS with good Hindi voice>
MESSAGING_PROVIDER=<your SMS/WhatsApp>
```

## 11.3 Adding your own adapter (3 steps)

Example — adding an LLM you already have registered:

```python
# 1. Implement the interface in src/app/providers/my_llm.py
from .base import LLMProvider

class MyLLM(LLMProvider):
    def __init__(self, api_key: str, model: str, base_url: str):
        self.api_key, self.model, self.base_url = api_key, model, base_url

    async def extract_turn(self, system_prompt, compact_state, transcript) -> dict:
        # call your platform's SDK / REST API; enforce max_output_tokens=160
        # log token COUNTS only, never prompt text or auth headers
        ...

    async def summarize_call(self, compact_state) -> str:
        ...
```

```python
# 2. Register it in src/app/providers/factory.py
from .my_llm import MyLLM
LLM_REGISTRY["my_llm"] = MyLLM   # constructor kwargs wired in get_llm()
```

```env
# 3. Select it in .env
LLM_PROVIDER=my_llm
LLM_MODEL=<model name on your platform>
LLM_API_KEY=<your key, local .env only>
```

Nothing in `main.py`, the state machine, prompts, or DB changes. Repeat the same pattern for `TELEPHONY_REGISTRY`, `ASR_REGISTRY`, `TTS_REGISTRY`, `MESSAGING_REGISTRY`.

## 11.4 Choosing a model for the live call path

Score each model **you have access to** on these criteria (run the same 100-utterance Hindi/English/Hinglish eval set from doc 05):

| Criterion | Target | Why |
|-----------|--------|-----|
| Structured JSON reliability | ≥ 98% valid | Avoids repair calls / handoffs |
| Hindi + Hinglish quality | ≥ 90% intent accuracy | Core product requirement |
| p95 latency | ≤ 800ms per turn | Voice needs fast replies |
| Output brevity control | 1 short sentence | Keeps tokens & AHT low |
| Cost / 1M tokens | Lowest acceptable | Telephony dominates cost, but keep LLM lean |
| Rate limit (RPM/TPM) | Matches peak calls | Need headroom + failover |

> Fast, cheap models are preferred for **live turns**. You can point `LLM_FALLBACK_MODEL` at a larger/slower model for offline eval or difficult cases — still just an env value.

## 11.5 Failover & cost control

- Configure a primary + fallback provider per capability in `factory.py` (e.g., try primary, on timeout/error build fallback from the same interface).
- Keep `LLM_MAX_OUTPUT_TOKENS=160` and the per-call token budget (doc 06) regardless of vendor.
- Never log API keys, auth headers, or full prompts — only `tokens_in`, `tokens_out`, `llm_calls`, `cost_inr`.
- Validate Hindi TTS naturalness by ear; an otherwise great provider with a poor Hindi voice will hurt UX.

## 11.6 Fill-in worksheet for your registered platforms

| Capability | Platform you have | Model / voice | Endpoint | Cost (fill in) | Notes |
|------------|-------------------|---------------|----------|----------------|-------|
| Telephony | ______________ | — | __________ | ____/min | Hindi ASR? WebSocket? |
| ASR | ______________ | ______________ | __________ | ____/min | `hi-IN` support |
| LLM | ______________ | ______________ | __________ | ____/1M tok | JSON mode? Hindi |
| TTS | ______________ | ______________ | __________ | ____/char | Native Hindi voice |
| SMS/WhatsApp | ______________ | — | __________ | ____/msg | Template approval |

Fill this in after Phase 0 vendor validation; keep it in `docs/private/` if pricing/contracts are confidential.
