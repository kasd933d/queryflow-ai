"""OpenAI adapter (chat completions, JSON object response format)."""

from __future__ import annotations

from ..errors import LlmError
from .base import LLMProvider

TIMEOUT_SECONDS = 30


class OpenAIProvider(LLMProvider):
    provider_id = "openai"
    label = "OpenAI"

    def _complete(self, system_prompt: str, messages: list[dict], model: str) -> str:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - dependency missing
            raise LlmError("The openai package is not installed.") from exc

        client = OpenAI(api_key=self.api_key, timeout=TIMEOUT_SECONDS, max_retries=0)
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
            raise LlmError("OpenAI returned an empty response.")
        return text
