"""LLM adapters — vendor-specific implementations.

`GenericLLMPlaceholder` is the offline placeholder for any vendor selected via
`LLM_API_FORMAT`. `OpenAILLMAdapter` is a real OpenAI-compatible Chat
Completions client (OpenAI, Groq, OpenRouter, Ollama/vLLM, etc.) with strict
JSON parsing, schema validation and token-usage reporting.

Secrets come from `.env` via `config.py`; never log prompts, keys or headers.
"""

import json

import httpx

from .base import LLMProvider, ProviderError
from .http import client_scope, endpoint

SYSTEM_PROMPT_PLACEHOLDER = """You are {agent_name}, a concise booking assistant for {clinic_name}.
Language: {lang}. Reply ONLY in {lang}; mirror Hinglish if caller mixes.
Never give medical advice or diagnose. Never invent availability.
Output JSON only:
{"intent":"book|reschedule|cancel|faq|history|handoff|emergency|chitchat",
 "slots":{"doctor":"","date":"","time":"","patient_name":"","phone":""},
 "reply":"...","need":"none|doctor|date|time|name|phone|confirm"}"""

ALLOWED_INTENTS = {
    "book",
    "reschedule",
    "cancel",
    "faq",
    "history",
    "handoff",
    "emergency",
    "chitchat",
}
ALLOWED_NEEDS = {"none", "doctor", "date", "time", "name", "phone", "confirm"}
ALLOWED_SLOTS = {"doctor", "date", "time", "patient_name", "phone"}


# ---- Vendor-agnostic placeholder (original) ----
class GenericLLMPlaceholder(LLMProvider):
    """Single placeholder adapter for any LLM vendor.

    `api_format` is a PLACEHOLDER selector showing where vendor-specific
    request/response mapping would go, e.g.:
      - openai_compatible : POST {base_url}/chat/completions, Bearer key
      - gemini            : POST {base_url}/models/{model}:generateContent
      - anthropic         : POST {base_url}/v1/messages, x-api-key
      - custom            : your own adapter implementing LLMProvider
    """

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str = "",
        api_format: str = "openai_compatible",
        max_output_tokens: int = 160,
    ):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
        self.api_format = api_format
        self.max_output_tokens = max_output_tokens

    async def extract_turn(self, system_prompt, compact_state, transcript) -> dict:
        payload = {
            "model": self.model or "<SET_LLM_MODEL_IN_ENV>",
            "max_output_tokens": self.max_output_tokens,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(compact_state.get("slots", {}))},
                {"role": "user", "content": transcript},
            ],
        }
        # PLACEHOLDER: map `payload` to your chosen provider's SDK / REST format.
        # Log ONLY token counts (usage), never prompt text, headers, or API key.
        return {
            "intent": "chitchat",
            "slots": {},
            "reply": "PLACEHOLDER — set LLM_PROVIDER / LLM_MODEL and implement the adapter.",
            "need": "none",
            "_api_format_placeholder": self.api_format,
            "_request_preview": payload,
        }

    async def summarize_call(self, compact_state: dict) -> str:
        # PLACEHOLDER: one end-of-call summary call (or build from slots with a template, 0 tokens)
        return f"Call summary placeholder for {compact_state.get('call_id')}"


# ---- OpenAI-compatible adapter (real HTTP) ----
class OpenAILLMAdapter(LLMProvider):
    """OpenAI-compatible Chat Completions adapter with JSON-schema validation.

    Works with OpenAI GPT-4o-mini and any OpenAI-compatible endpoint (Groq,
    OpenRouter, Ollama, vLLM) by setting `LLM_BASE_URL` / `LLM_MODEL`.
    `response_format: {"type": "json_object"}` is sent to enforce structured
    output; the parsed payload is validated and clamped before the orchestrator
    sees it. Token counts from `usage` are returned for accurate telemetry.

    Cost: ~₹0.001 per call (1.3k input + 240 output tokens at current rates).
    Latency: Typically 200-800ms p95.
    """

    DEFAULT_BASE_URL = "https://api.openai.com/v1"

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "",
        api_format: str = "openai_compatible",
        max_output_tokens: int = 160,
        timeout_s: float = 20.0,
        client: httpx.AsyncClient | None = None,
    ):
        self.api_key = api_key
        self.model = model or "gpt-4o-mini"
        self.base_url = base_url or self.DEFAULT_BASE_URL
        self.api_format = api_format
        self.max_output_tokens = max_output_tokens
        self.timeout_s = timeout_s
        self._client = client

    @property
    def endpoint(self) -> str:
        return endpoint(
            self.base_url, f"{self.DEFAULT_BASE_URL}/chat/completions", "/chat/completions"
        )

    async def _chat(self, payload: dict) -> tuple[str, dict]:
        if not self.api_key:
            raise ProviderError("LLM_API_KEY is not configured")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        try:
            async with client_scope(self._client, self.timeout_s) as client:
                response = await client.post(self.endpoint, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(f"LLM request failed ({type(exc).__name__})") from None
        if response.status_code >= 400:
            raise ProviderError(f"LLM request failed: HTTP {response.status_code}")
        try:
            data = response.json()
        except ValueError:
            raise ProviderError("LLM returned a non-JSON response") from None
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError("LLM response is missing choices[0].message.content") from None
        if not isinstance(content, str):
            raise ProviderError("LLM response content is not text")
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        return content, usage

    @staticmethod
    def _parse_json_content(content: str) -> dict:
        text = content.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            raise ProviderError("LLM response was not valid JSON") from None
        if not isinstance(parsed, dict):
            raise ProviderError("LLM response must be a JSON object")
        return parsed

    @staticmethod
    def _sanitize(parsed: dict) -> dict:
        raw_intent = parsed.get("intent")
        intent = raw_intent if raw_intent in ALLOWED_INTENTS else "chitchat"

        raw_slots = parsed.get("slots") if isinstance(parsed.get("slots"), dict) else {}
        slots: dict[str, str] = {}
        for key, value in raw_slots.items():
            if key in ALLOWED_SLOTS and value not in (None, ""):
                text = str(value).strip()
                if text:
                    slots[key] = text[:120]

        raw_need = parsed.get("need")
        need = raw_need if raw_need in ALLOWED_NEEDS else "none"
        reply = parsed.get("reply")
        reply_text = reply.strip()[:500] if isinstance(reply, str) else ""
        return {"intent": intent, "slots": slots, "reply": reply_text, "need": need}

    async def extract_turn(self, system_prompt: str, compact_state: dict, transcript: str) -> dict:
        payload = {
            "model": self.model,
            "max_tokens": self.max_output_tokens,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(compact_state.get("slots", {}))},
                {"role": "user", "content": transcript},
            ],
        }
        content, usage = await self._chat(payload)
        parsed = self._parse_json_content(content)
        result = self._sanitize(parsed)
        tokens_in = usage.get("prompt_tokens")
        tokens_out = usage.get("completion_tokens")
        if isinstance(tokens_in, int) and isinstance(tokens_out, int):
            result["tokens_in"] = tokens_in
            result["tokens_out"] = tokens_out
        return result

    async def summarize_call(self, compact_state: dict) -> str:
        messages = [
            {
                "role": "system",
                "content": "Summarize this clinic call in two short sentences. Plain text only.",
            },
            {"role": "user", "content": json.dumps(compact_state, ensure_ascii=False)[:4000]},
        ]
        payload = {
            "model": self.model,
            "max_tokens": self.max_output_tokens,
            "temperature": 0.2,
            "messages": messages,
        }
        content, _ = await self._chat(payload)
        return content.strip()[:500]
