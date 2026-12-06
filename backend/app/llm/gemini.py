"""Google Gemini adapter (google-genai SDK, JSON response mode)."""

from __future__ import annotations

from ..config import settings
from ..errors import LlmError
from .base import LLMProvider


class GeminiProvider(LLMProvider):
    provider_id = "gemini"
    label = "Google Gemini"

    def _complete(self, system_prompt: str, messages: list[dict], model: str) -> str:
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:  # pragma: no cover - dependency missing
            raise LlmError("The google-genai package is not installed.") from exc

        client = genai.Client(
            api_key=self.api_key,
            http_options=types.HttpOptions(timeout=settings.llm_timeout_seconds * 1000),
        )

        contents = [
            types.Content(
                role="model" if message["role"] == "assistant" else "user",
                parts=[types.Part(text=message["content"])],
            )
            for message in messages
        ]

        response = client.models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0,
                response_mime_type="application/json",
                max_output_tokens=2048,
            ),
        )
        text = getattr(response, "text", None)
        if not text:
            raise LlmError("Gemini returned an empty response.")
        return text
