"""Groq adapter (OpenAI-compatible chat completions, JSON object mode)."""

from __future__ import annotations

from ..errors import LlmError
from .base import LLMProvider

TIMEOUT_SECONDS = 30


class GroqProvider(LLMProvider):
    provider_id = "groq"
    label = "Groq"

    def _complete(self, system_prompt: str, messages: list[dict], model: str) -> str:
        try:
            from groq import Groq
        except ImportError as exc:  # pragma: no cover - dependency missing
            raise LlmError("The groq package is not installed.") from exc

        client = Groq(api_key=self.api_key, timeout=TIMEOUT_SECONDS, max_retries=0)
        payload = [{"role": "system", "content": system_prompt}]
        payload.extend(
            {"role": message["role"], "content": message["content"]} for message in messages
        )

        response = client.chat.completions.create(
            model=model,
            messages=payload,
            temperature=0,
            response_format={"type": "json_object"},
        )
        text = response.choices[0].message.content if response.choices else None
        if not text:
            raise LlmError("Groq returned an empty response.")
        return text
