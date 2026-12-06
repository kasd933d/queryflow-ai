"""Provider abstraction. Every adapter returns a validated `AIDecision`."""

from __future__ import annotations

import json
import logging
import re
from abc import ABC, abstractmethod

from ..config import settings
from ..errors import LlmError
from ..schemas import AIDecision, coerce_decision_payload
from .prompts import JSON_SHAPE

logger = logging.getLogger(__name__)

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def strip_code_fence(text: str) -> str:
    cleaned = (text or "").strip()
    cleaned = _FENCE_RE.sub("", cleaned).strip()
    if cleaned and not cleaned.startswith("{"):
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    return cleaned


def parse_decision(raw: str) -> AIDecision:
    """Parse provider text into AIDecision, raising ValueError on bad output."""
    if not raw or not raw.strip():
        raise ValueError("empty response from the model")
    text = strip_code_fence(raw)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"response was not valid JSON ({exc.msg})") from exc
    if not isinstance(payload, dict):
        raise ValueError("response JSON must be an object")
    return AIDecision.model_validate(coerce_decision_payload(payload))


class LLMProvider(ABC):
    provider_id: str = ""
    label: str = ""

    def __init__(self) -> None:
        self.api_key = settings.api_keys.get(self.provider_id, "") or ""
        self.models = list(settings.models_by_provider.get(self.provider_id, []))

    # ---- public API ------------------------------------------------------
    def is_configured(self) -> bool:
        return settings.provider_configured(self.provider_id)

    def resolve_model(self, model: str | None) -> str:
        candidate = (model or "").strip()
        if candidate:
            return candidate
        if self.models:
            return self.models[0]
        if self.provider_id == settings.default_provider and settings.default_model:
            return settings.default_model
        return ""

    def generate_decision(
        self, system_prompt: str, messages: list[dict], model: str | None = None
    ) -> AIDecision:
        """Call the provider, validate, and retry once with the error text."""
        if not self.is_configured():
            raise LlmError(f"The {self.label or self.provider_id} provider is not configured.")
        chosen_model = self.resolve_model(model)
        if not chosen_model:
            raise LlmError("No model was selected for this provider.")

        system = f"{system_prompt}\n\n{JSON_SHAPE}"

        raw = self._complete_with_retry(system, messages, chosen_model)

        try:
            return parse_decision(raw)
        except ValueError as first_error:
            retry_messages = list(messages) + [
                {
                    "role": "user",
                    "content": (
                        "Your previous reply was invalid: "
                        f"{first_error}. Return ONLY the corrected JSON object with all "
                        "required keys and no prose."
                    ),
                }
            ]
            logger.info("Retrying %s once after invalid output: %s", self.provider_id, first_error)

        try:
            raw_retry = self._complete_with_retry(system, retry_messages, chosen_model)
            return parse_decision(raw_retry)
        except LlmError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM retry failed for %s: %s", self.provider_id, type(exc).__name__)
            raise LlmError(
                "The AI returned an unusable response twice. Please rephrase and try again."
            ) from exc

    def _complete_with_retry(self, system: str, messages: list[dict], model: str) -> str:
        """Call the adapter, retrying once on a transient provider failure.

        Each attempt is bounded by `settings.llm_timeout_seconds`, so the worst
        case is two short attempts rather than one long hang. A failure the
        adapter already classified as LlmError is not retried.
        """
        try:
            return self._complete(system, messages, model)
        except LlmError:
            raise
        except Exception as exc:  # noqa: BLE001 - network / SDK failures
            logger.warning(
                "LLM request failed for %s (%s); retrying once",
                self.provider_id,
                type(exc).__name__,
            )

        try:
            return self._complete(system, messages, model)
        except LlmError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "LLM retry failed for %s (%s)", self.provider_id, type(exc).__name__
            )
            raise LlmError("The AI provider could not be reached. Please retry.") from exc

    # ---- adapter hook ----------------------------------------------------
    @abstractmethod
    def _complete(self, system_prompt: str, messages: list[dict], model: str) -> str:
        """Return raw text from the provider (JSON mode, temperature 0, bounded timeout)."""


def get_provider(provider_id: str | None) -> LLMProvider:
    """Instantiate a provider adapter by id, falling back to the default provider."""
    from .gemini import GeminiProvider
    from .groq_client import GroqProvider
    from .openai_client import OpenAIProvider

    registry: dict[str, type[LLMProvider]] = {
        "gemini": GeminiProvider,
        "openai": OpenAIProvider,
        "groq": GroqProvider,
    }
    key = (provider_id or settings.default_provider or "gemini").strip().lower()
    adapter = registry.get(key)
    if adapter is None:
        raise LlmError(f"Unknown provider '{provider_id}'.")
    return adapter()


def provider_catalog() -> list[dict]:
    catalog = []
    for provider_id in ("gemini", "openai", "groq"):
        provider = get_provider(provider_id)
        catalog.append(
            {
                "id": provider_id,
                "label": provider.label,
                "models": provider.models,
                "configured": provider.is_configured(),
            }
        )
    return catalog
