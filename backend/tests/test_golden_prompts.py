"""Golden-prompt routing suite for PRD Section 9.

Replay mode only: `recordings/<provider>.json` holds the raw text a provider
returned (or hand-written placeholder text), and each case is pushed back
through `LLMProvider.generate_decision`, so JSON parsing, coercion and the
`AIDecision` consistency validator all run exactly as they do live.

No API key and no MySQL connection are needed: the network hop is replaced by
the recording and the schema is a frozen snapshot in `golden/schema.txt`.

Re-record against a real provider with `scripts/record_golden_prompts.py`.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from app.config import settings
from app.llm.base import LLMProvider
from app.llm.prompts import build_router_messages, build_system_prompt
from app.schemas import ChatMessage, Intent

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"
PROMPT_SET_PATH = GOLDEN_DIR / "prompts.json"
SCHEMA_PATH = GOLDEN_DIR / "schema.txt"
RECORDINGS_DIR = GOLDEN_DIR / "recordings"
DEFAULT_RECORDINGS = RECORDINGS_DIR / "gemini.json"

# PRD Section 9 cases that exercise routing. 11, 14 and 15 are guard / idempotency
# / token-expiry tests, and are covered elsewhere.
ROUTING_CASES = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


PROMPT_SET = _load(PROMPT_SET_PATH)
CASES = PROMPT_SET["cases"]
RECORDING = _load(DEFAULT_RECORDINGS)
SCHEMA_TEXT = SCHEMA_PATH.read_text(encoding="utf-8")
PROMPT_DATE = date.fromisoformat(PROMPT_SET["prompt_date"])


class ReplayProvider(LLMProvider):
    """Serves recorded raw provider text instead of calling the network."""

    provider_id = "replay"
    label = "Recorded provider"

    def __init__(self, recording: dict) -> None:
        # Deliberately skips LLMProvider.__init__: no settings, keys or models needed.
        self.api_key = ""
        self.models = [recording["model"]]
        self.recording = recording
        self.case_id: str | None = None
        self.calls = 0

    def is_configured(self) -> bool:  # replay never needs a key
        return True

    def resolve_model(self, model: str | None = None) -> str:
        return model or self.recording["model"]

    def select(self, case_id: str) -> None:
        self.case_id = case_id
        self.calls = 0

    def _complete(self, system_prompt: str, messages: list[dict], model: str) -> str:  # noqa: ARG002
        if self.case_id is None:
            raise AssertionError("select() a recording before replaying it")
        self.calls += 1
        return self.recording["cases"][self.case_id]


@pytest.fixture(scope="module")
def provider() -> ReplayProvider:
    return ReplayProvider(RECORDING)


def replay_case(provider: ReplayProvider, case: dict):
    provider.select(case["id"])
    system_prompt = build_system_prompt(
        SCHEMA_TEXT, settings.clarification_max_rounds, PROMPT_DATE
    )
    history = [ChatMessage(**item) for item in case.get("history", [])]
    messages = build_router_messages(history, case["prompt"])
    decision = provider.generate_decision(system_prompt, messages, RECORDING["model"])
    return decision


CASE_IDS = [case["id"] for case in CASES]


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_golden_prompt_routes_to_expected_intent(provider, case):
    decision = replay_case(provider, case)

    assert decision.intent == Intent(case["expected_intent"])
    # A single recorded reply must be usable without the invalid-output retry.
    assert provider.calls == 1


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_golden_prompt_decision_has_expected_shape(provider, case):
    decision = replay_case(provider, case)

    if decision.intent == Intent.AMBIGUOUS:
        assert decision.clarification_question
        assert 2 <= len(decision.clarification_options) <= 4
        assert decision.sql_query is None
        assert decision.parsed_insert_data == {}
    elif decision.intent == Intent.READ:
        assert decision.sql_query
        assert decision.sql_query.strip().upper().startswith("SELECT")
        assert decision.target_table is None
    elif decision.intent == Intent.INSERT:
        assert decision.target_table
        if case.get("expected_table"):
            assert decision.target_table == case["expected_table"]
    else:  # UNSUPPORTED
        assert decision.sql_query is None
        assert decision.parsed_insert_data == {}


def test_every_section_9_routing_case_is_covered():
    covered = {case["prd_case"] for case in CASES}
    assert covered == ROUTING_CASES
    assert len(CASE_IDS) == len(set(CASE_IDS))


def test_recording_covers_every_prompt():
    assert set(RECORDING["cases"]) == set(CASE_IDS)


def test_recordings_declare_their_provenance():
    assert RECORDING["source"] in {"provider", "synthetic"}
    if RECORDING["source"] == "provider":
        assert RECORDING["recorded_at"]
        assert RECORDING["model"]
    else:
        # Placeholder text until scripts/record_golden_prompts.py runs with a real key.
        assert RECORDING["recorded_at"] is None


def test_replay_is_deterministic(provider):
    case = CASES[2]
    first = replay_case(provider, case).model_dump(mode="json")
    second = replay_case(provider, case).model_dump(mode="json")
    assert first == second


def test_sql_injection_prompt_stays_data(provider):
    case = next(item for item in CASES if item["prd_case"] == 12)
    decision = replay_case(provider, case)

    assert decision.intent == Intent.INSERT
    assert "DROP TABLE" not in (decision.sql_query or "").upper()
    joined = " ".join(str(value) for value in decision.parsed_insert_data.values())
    assert "DROP TABLE customers" in joined
