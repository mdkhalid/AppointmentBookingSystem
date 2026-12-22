"""VENDOR-AGNOSTIC LLM placeholder.

Change LLM_PROVIDER / LLM_API_FORMAT / LLM_BASE_URL / LLM_MODEL in .env to use
ANY model (OpenAI, Anthropic, Gemini, Groq, Ollama, Azure, self-hosted, ...).
The orchestration layer only depends on the `LLMProvider` interface.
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


class GenericLLMPlaceholder(LLMProvider):
    """Single placeholder adapter for any LLM vendor.

    `api_format` is a PLACEHOLDER selector showing where vendor-specific
    request/response mapping would go, e.g.:
      - openai_compatible : POST {base_url}/chat/completions, Bearer key
      - gemini            : POST {base_url}/models/{model}:generateContent
      - anthropic         : POST {base_url}/v1/messages, x-api-key
      - custom            : your own adapter implementing LLMProvider
    """

    def __init__(self, api_key: str, model: str, base_url: str = "", api_format: str = "openai_compatible",
                 max_output_tokens: int = 160):
        self.api_key = api_key                     # PLACEHOLDER: settings.llm_api_key (NEVER log)
        self.model = model                         # PLACEHOLDER: settings.llm_model
        self.base_url = base_url                   # PLACEHOLDER: settings.llm_base_url
        self.api_format = api_format               # PLACEHOLDER: settings.llm_api_format
        self.max_output_tokens = max_output_tokens # cost guard

    async def extract_turn(self, system_prompt: str, compact_state: dict, transcript: str) -> dict:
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
