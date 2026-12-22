# 07 — Bilingual Voice Design (Hindi · English · Hinglish)

## 7.1 Language strategy

| Language | Mode | Priority |
|----------|------|----------|
| **Hindi** | Full conversation, Devanagari prompts, Hindi TTS voice | P0 |
| **English** | Full conversation, natural clinic phrases | P0 |
| **Hinglish** | Mixed Hindi/English in same utterance — understood and mirrored | P1 |
| **Language switch** | Caller says "English please" / "हिंदी में बोलें" mid-call | P2 |

Design goal: the caller should **never have to think about language** — the agent adapts.

## 7.2 Language detection pipeline (fast → slow)

```
1. Script check (0 tokens):
   Devanagari present? → hi   |   Latin only? → en (tentative)
2. ASR language hint: provider language_code + confidence
3. Hinglish heuristic (Phase 3): token overlap with Hindi/English lexicons
4. If confidence < threshold → ask once:
   "हिंदी में बात करेंगे या English?" (bilingual prompt, template)
5. Store lang in session; TTS voice selected from lang.
```
Run detection on the **first final transcript**; re-evaluate cheaply each turn (script check only).

## 7.3 Per-language prompt design

- Keep **one system prompt template** with a `{lang}` slot, not two divergent prompts — easier to maintain and cheaper.
- Instruction: "Reply ONLY in {lang}. If caller mixes, mirror their mix (Hinglish)."
- Few-shot examples include **one Hindi** and **one English** example (kept short).
- Use **Romanized field names** in JSON (`doctor`, `date`) so the model doesn't spend tokens transliterating keys.

### Greeting templates

| Lang | Greeting |
|------|----------|
| hi | "नमस्ते, मैं {clinic} की {agent} हूँ। आप किस विषय में मदद चाहती हैं?" |
| en | "Hello, I'm {agent} from {clinic}. How can I help you today?" |

### Confirmation templates

| Lang | Confirmation |
|------|--------------|
| hi | "{doctor} के साथ {date} {time} बुक कर दूँ? क्या यह ठीक है?" |
| en | "Shall I book {doctor} on {date} at {time}? Does that work?" |

### Key phrases (spoken)

| Intent | Hindi | English |
|--------|-------|---------|
| Repeat | "कृपया दोबारा कहें" | "Please say that again" |
| Human | "मैं आपको किसी व्यक्ति से जोड़ता हूँ" | "Let me connect you to a person" |
| Not understood | "माफ़ कीजिए, समझ नहीं पाई" | "Sorry, I didn't catch that" |
| Emergency | "अभी किसी को जोड़ रहा हूँ" | "Connecting you right away" |

## 7.4 ASR considerations for Indian phone lines

- **Constrained ASR / grammar hints**: pass expected slots (doctor names, "कल/आज", times) as hints to bias recognition.
- **Language parameter**: set `language='hi-IN'` or `en-IN` on the provider where supported; for Hinglish use auto-detect.
- **Short utterances**: VAD tuned for Indian speaking cadence; avoid cutting speech.
- **Noise robustness**: phone-band audio; rely on confirmations for critical slots, not raw ASR.
- **Never trust ASR for final booking**: always confirm date/time back to caller.

## 7.5 TTS considerations

- Use **native Hindi voices** (Sarvam AI, Google, ElevenLabs Hindi) — avoid English voice reading Hindi (sounds broken).
- **Stream first audio chunk** as soon as text is ready to cut perceived latency.
- **Consistent voice per language**; if caller switches, switch voice too.
- Number/date reading: format for speech ("4 बजे", "quarter past four") rather than digits.
- Keep utterances short — TTS latency scales with text length.

## 7.6 Hinglish handling

Examples the agent must handle naturally:
- "मुझे appointment book करना है tomorrow" → intent=book, date=tomorrow
- "डॉक्टर Sharma ka time kya hai?" → doctor=Sharma, intent=availability
- "cancel kar do mera apointment" → intent=cancel

**Approach**:
1. Don't force a language label — script check sees Latin → tentative `en`, but Hindi words in Roman ("kal", "baje", "sharma") via lexicon hint flip to `hinglish`.
2. System prompt for Hinglish: "Mirror the caller's mix; reply in simple Hinglish."
3. Slot parser recognizes both Hindi-in-Roman (`kal`, `aaj`, `baje`, `sham`) and English tokens.
4. Eval set includes ≥ 60 Hinglish cases.

## 7.7 UX rules for low-literacy / general users

1. **One question at a time** — never a list of 4 things.
2. **Short sentences** — 6–10 words max per prompt.
3. **Confirm critical slots** — read back date/time/name before booking.
4. **No jargon** — say "समय" not "slot"; "अपॉइंटमेंट" is widely understood.
5. **Always offer a human** — "किसी व्यक्ति से बात करनी है तो 'व्यक्ति' कहें।"
6. **DTMF fallback** — "Press 1 to confirm" for noisy lines.
7. **No menu trees** — free speech first; DTMF only as fallback.
8. **Graceful repetition** — never sound annoyed when repeating.

## 7.8 Safety & cultural notes

- Use polite, respectful register (आप, not तू).
- Avoid assumptions about gender; use neutral phrasing ("आप किस विषय में मदद चाहेंगे?").
- Emergency keywords in either language ((" emergency", "आपातकाल", "chest pain", "दर्द") → immediate human route.
- Never give medical advice — route clinical questions to staff/doctor.

## 7.9 Testing multilingual quality

| Test | Method |
|------|--------|
| Language detection accuracy | 200 labeled utterances (hi/en/hinglish) |
| ASR word error rate (Hindi) | Sample 100 real calls, manual transcript comparison |
| TTS naturalness | 5-point human rating on 20 samples |
| Intent accuracy by language | Eval set split: 100 hi / 100 en / 60 hinglish |
| Code-mix robustness | Adversarial Hinglish scripts |
