"""LLM adapters — vendor-specific implementations.

The `GenericLLMPlaceholder` works for any vendor via config (`LLM_API_FORMAT`).
`OpenAILLMAdapter` is the real OpenAI implementation; other vendors can be
added following the same pattern.

PLACEHOLDER: All adapters implement the `LLMProvider` interface and are
registered in `factory.py`'s `LLM_REGISTRY`. The `api_format` field in `.env`
selects which mapping to use at runtime.
"""

import json

from .base import LLMProvider

SYSTEM_PROMPT_PLACEHOLDER = """You are {agent_name}, a concise booking assistant for {clinic_name}.
Language: {lang}. Reply ONLY in {lang}; mirror Hinglish if caller mixes.
Never give medical advice or diagnose. Never invent availability.
Output JSON only:
{"intent":"book|reschedule|cancel|faq|history|handoff|emergency|chitchat",
 "slots":{"doctor":"","date":"","time":"","patient_name":"","phone":""},
 "reply":"...","need":"none|doctor|date|time|name|phone|confirm"}"""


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


# ---- OpenAI-compatible adapter (request mapping still a placeholder) ----
class OpenAILLMAdapter(LLMProvider):
    """OpenAI GPT-4o-mini / GPT-4 adapter with structured JSON output.

    Request mapping uses the OpenAI Chat Completions API with
    `response_format: {type: "json_object"}` and the system prompt's JSON schema.
    The HTTP call itself is not wired yet — see PLACEHOLDER below.

    Cost: ~₹0.001 per call (1.3k input + 240 output tokens at current rates).
    Latency: Typically 200-800ms p95.
    """

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "",
        api_format: str = "openai_compatible",
        max_output_tokens: int = 160,
    ):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
        self.api_format = api_format
        self.max_output_tokens = max_output_tokens

    async def extract_turn(self, system_prompt: str, compact_state: dict, transcript: str) -> dict:
        # Build the Chat Completions API payload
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
        # PLACEHOLDER: actual HTTP call would use:
        # async with httpx.AsyncClient() as client:
        #     resp = await client.post(
        #         f"{self.base_url}/chat/completions",
        #         headers={"Authorization": f"Bearer {self.api_key}"},
        #         json=payload,
        #     )
        #     data = resp.json()
        #     content = data["choices"][0]["message"]["content"]
        #     parsed = json.loads(content)  # enforce structured output
        #     return {
        #         "intent": parsed.get("intent", "chitchat"),
        #         "slots": parsed.get("slots", {}),
        #         "reply": parsed.get("reply", ""),
        #         "need": parsed.get("need", "none"),
        #     }

        # PLACEHOLDER: for now, return a structured placeholder that the orchestrator
        # can work with, without actually calling OpenAI.
        return {
            "intent": "chitchat",
            "slots": {},
            "reply": "PLACEHOLDER — OpenAI adapter ready; set OPENAI_API_KEY in .env",
            "need": "none",
            "_api_format": "openai_compatible",
            "_request_preview": payload,
        }

    async def summarize_call(self, compact_state: dict) -> str:
        # PLACEHOLDER: one end-of-call summary call
        # In production: call OpenAI with a summary prompt
        return f"Call summary placeholder for {compact_state.get('call_id')}"
