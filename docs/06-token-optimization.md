# 06 — Token Optimization Strategy

> Goal: minimize LLM tokens (cost + latency) **without** degrading booking accuracy or UX. Naive agents send the whole transcript + long prompts every turn; we do the opposite.

## 6.1 The problem with naive agents

A typical voice agent per turn sends: full conversation history (500–2000 tokens) + long system prompt (600 tokens) + tool definitions (400 tokens), and lets the model reply verbosely (300 tokens). At 6 turns that's ~12k tokens/call. **We target ~2k tokens/call.**

## 6.2 Principles

1. **Don't call the LLM unless needed.** Deterministic states and rule-based parsing handle most work for free.
2. **One LLM call per turn, max.** No chains, no reflexion loops.
3. **Send state, not history.** Pass a compact slot object + last 2 turns, not the full transcript.
4. **Tiny system prompt.** < 300 tokens, config-driven, one flat JSON schema.
5. **Cap output.** `max_output_tokens=160`, replies are one short sentence.
6. **Cheap model.** Use whichever fast, low-cost model you have registered; reserve larger models for offline eval or fallback, not default live calls.
7. **Cache aggressively.** FAQ and greetings are templates; semantic cache for repeated questions.

## 6.3 Techniques (ordered by impact)

### T1 — Route before you call (biggest win)
A rule-based router decides whether the current state needs the LLM at all:

| State / condition | LLM? |
|-------------------|------|
| Greeting, confirm yes/no, notify, end, repeat-request | ❌ Template |
| Date/time/phone parse succeeds by rule | ❌ Rule parser |
| Intent already known, slot present | ❌ Deterministic |
| New intent, ambiguous slot, FAQ, free-form reply | ✅ 1 call |

Result: only ~2–3 of 6 turns call the LLM.

### T2 — Compact state instead of history
Replace conversation history with:
- system prompt (≤300 tok)
- `slots` object (≤80 tok)
- last 2 turns (≤100 tok)
- latest transcript (≤40 tok)

~500 tokens/turn vs ~2000.

### T3 — Cap output tokens
System prompt demands 1-sentence replies; `max_output_tokens=160`. Cuts output cost ~3×.

### T4 — Deterministic slot parsing (zero tokens)
Regex/rules for the common cases (see LLD §5.4.3):
```
kal / आज / परसों / मंगलवार  → date
4 बजे / 4pm / 16:00 / शाम 4 → time
10 digits / +91...          → phone
```
LLM only sees what rules can't resolve.

### T5 — Structured output, no tool bloat
One flat JSON schema instead of function-calling tool definitions. Saves ~300–400 tokens/turn.

### T6 — Caching
- **Greetings/confirmations/FAQ**: pure templates, never LLM.
- **Semantic FAQ cache**: embed question → nearest answered FAQ (Hindi/English); if similarity ≥ 0.9, serve cached answer (0 tokens).
- **Availability formatting**: cache formatted slot labels per (tenant, date, lang).
- **Language detection**: script-based (0 tokens).

### T7 — Summarize once, at end
One summarization call at `call.ended` with compact state, not per turn. If state already contains slots+intent, build summary with a template instead.

### T8 — Token budget guard
Session tracks `tokens_used`; if it exceeds `tenant.token_budget` (default 2500), switch to deterministic mode + handoff. Prevents runaway calls.

### T9 — Prompt compression & few-shot discipline
- 2 few-shot examples max, inline, short.
- No long persona/backstory.
- Abbreviated field names in schema (`need`, not `need_more_information`).

### T10 — Distillation (Phase 4)
After logs accumulate, train a small intent classifier (fastText / distilled transformer) to replace the LLM for intent classification. Keeps LLM only for reply phrasing (or removes it entirely for standard flows).

## 6.4 Token budget (target per call)

| Component | Tokens/call |
|-----------|-------------|
| System prompt (2 LLM turns × 250) | 500 |
| Compact state + last 2 turns (2 × 180) | 360 |
| Latest transcripts (6 × 30) | 180 |
| Output (2 × 120) | 240 |
| End summary (template or 1 call) | 0–200 |
| **Total** | **~1,280–1,480** |

Compare naive: ~12,000. **~8–10× reduction.**

## 6.5 Cost model (illustrative)

Illustrative placeholder pricing for a fast/cheap model (≈ ₹0.5 / 1M input tokens, ₹2 / 1M output tokens — replace with your chosen platform's actual rates):

- Per call: (1,040 in × ₹0.5/1M) + (240 out × ₹2/1M) ≈ ₹0.00052 + ₹0.00048 ≈ **₹0.001** in LLM cost.
- Add telephony + ASR + TTS ≈ ₹0.4–1.2/call.
- **LLM is no longer the cost driver** — at this point optimize audio/minutes, not tokens.

> Takeaway: token optimization mainly buys **latency and scale headroom**; after T1–T10, telephony minutes dominate cost (see doc 08).

## 6.6 Observability for token optimization

Track per call and per turn:
- `tokens_in`, `tokens_out`, `llm_calls`, `cache_hits`, `rules_hit`, `cost_inr`
- Ratio `llm_calls / turns` (target ≤ 0.5)
- Ratio `cache_hits / faq_intents` (target ≥ 0.6)

Alert if `llm_calls/turn` rises after a prompt deploy — indicates a regression.

## 6.7 Anti-patterns to avoid

- ❌ Sending full transcript every turn
- ❌ Long tool/function definitions in every request
- ❌ Verbose system prompts with personality backstories
- ❌ Multiple LLM calls to "check" or "reflection" each other
- ❌ Letting the model output paragraphs when one sentence suffices
- ❌ Using the LLM for date/time math that code can do
- ❌ Re-summarizing the whole call on every turn
