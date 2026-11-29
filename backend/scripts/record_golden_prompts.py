"""Record real provider responses for the golden-prompt routing suite.

Each prompt in `tests/golden/prompts.json` is sent to the selected provider once
and the raw reply text is stored in `tests/golden/recordings/<provider>.json`.
`tests/test_golden_prompts.py` replays that text through the normal
`generate_decision` path, so CI needs no API key.

Usage (from `backend/`):
    .venv/Scripts/python.exe scripts/record_golden_prompts.py
    .venv/Scripts/python.exe scripts/record_golden_prompts.py --provider openai --model gpt-4o-mini
    .venv/Scripts/python.exe scripts/record_golden_prompts.py --only prd-09-01-best-customer

This makes real provider calls (billable). It does not touch MySQL: the schema
in the prompt is the frozen snapshot in `tests/golden/schema.txt`.

Exit codes: 0 all prompts matched, 1 at least one mismatch or invalid reply,
2 no usable API key (nothing recorded).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings  # noqa: E402
from app.llm import get_provider  # noqa: E402
from app.llm.base import parse_decision  # noqa: E402
from app.llm.prompts import build_router_messages, build_system_prompt  # noqa: E402
from app.schemas import ChatMessage  # noqa: E402

GOLDEN_DIR = BACKEND_DIR / "tests" / "golden"
PROMPT_SET_PATH = GOLDEN_DIR / "prompts.json"
SCHEMA_PATH = GOLDEN_DIR / "schema.txt"
RECORDINGS_DIR = GOLDEN_DIR / "recordings"


def load_prompt_set() -> dict:
    return json.loads(PROMPT_SET_PATH.read_text(encoding="utf-8"))


def record(args, prompt_set: dict, provider, model: str) -> int:
    schema_text = SCHEMA_PATH.read_text(encoding="utf-8")
    prompt_date = date.fromisoformat(prompt_set["prompt_date"])
    system_prompt = build_system_prompt(
        schema_text, settings.clarification_max_rounds, prompt_date
    )

    cases = prompt_set["cases"]
    if args.only:
        cases = [case for case in cases if case["id"] == args.only]
        if not cases:
            print(f"No golden case with id '{args.only}'.")
            return 1

    out_path = (
        Path(args.out)
        if args.out
        else RECORDINGS_DIR / f"{args.provider}.json"
    )
    existing_cases: dict[str, str] = {}
    if out_path.exists():
        existing = json.loads(out_path.read_text(encoding="utf-8"))
        if existing.get("provider") == args.provider:
            existing_cases = dict(existing.get("cases") or {})
        else:
            print(f"{out_path} belongs to provider '{existing.get('provider')}'; not merging.")
            return 1

    recorded: dict[str, str] = dict(existing_cases)
    failures = 0

    for index, case in enumerate(cases, start=1):
        history = [ChatMessage(**item) for item in case.get("history", [])]
        messages = build_router_messages(history, case["prompt"])
        print(f"[{index}/{len(cases)}] {case['id']}")
        try:
            # Raw text on purpose: replay re-parses it like a live response.
            raw = provider._complete(system_prompt, messages, model)  # noqa: SLF001
        except Exception as exc:  # noqa: BLE001 - provider/SDK failures
            failures += 1
            print(f"  PROVIDER ERROR: {type(exc).__name__}: {exc}")
            continue

        try:
            decision = parse_decision(raw)
        except ValueError as exc:
            failures += 1
            recorded[case["id"]] = raw
            print(f"  INVALID REPLY: {exc}")
            continue

        expected = case["expected_intent"]
        status = "ok" if decision.intent.value == expected else "MISMATCH"
        if status == "MISMATCH":
            failures += 1
        printed = (decision.sql_query or decision.clarification_question or "").replace("\n", " ")
        print(f"  {status}: intent={decision.intent.value} expected={expected}")
        if printed:
            print(f"    {printed[:160]}")
        recorded[case["id"]] = raw

    if failures and not args.keep_failures and len(recorded) == len(existing_cases):
        print("\nNothing recorded: every prompt failed.")
        return 1

    payload = {
        "provider": args.provider,
        "model": model,
        "source": "provider",
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "prompt_date": prompt_set["prompt_date"],
        "cases": recorded,
    }
    RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nWrote {len(recorded)} recording(s) to {out_path.relative_to(BACKEND_DIR)}")
    return 0 if failures == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Record golden routing responses.")
    parser.add_argument(
        "--provider",
        choices=["gemini", "openai", "groq"],
        default=settings.default_provider,
        help="provider id (default: DEFAULT_PROVIDER)",
    )
    parser.add_argument("--model", default=None, help="model id (default: first model for provider)")
    parser.add_argument("--out", default=None, help="output path (default: tests/golden/recordings/<provider>.json)")
    parser.add_argument("--only", default=None, help="record a single case id")
    parser.add_argument(
        "--keep-failures",
        action="store_true",
        help="write the file even when every prompt failed",
    )
    args = parser.parse_args()

    provider = get_provider(args.provider)
    model = provider.resolve_model(args.model)

    print("QueryFlow AI - golden prompt recording")
    print(f"  provider: {provider.label} ({args.provider})")
    print(f"  model   : {model or '(none configured)'}")
    print()

    if not provider.is_configured():
        print(f"SKIPPED: no usable key for {args.provider}.")
        print(f"Set a real {args.provider.upper()}_API_KEY in .env, then rerun.")
        return 2
    if not model:
        print("SKIPPED: no model resolved for this provider.")
        return 2

    try:
        prompt_set = load_prompt_set()
    except (OSError, ValueError) as exc:
        print(f"Cannot read {PROMPT_SET_PATH}: {exc}")
        return 1

    return record(args, prompt_set, provider, model)


if __name__ == "__main__":
    raise SystemExit(main())
