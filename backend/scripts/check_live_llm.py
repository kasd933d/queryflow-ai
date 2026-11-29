"""Opt-in live check: send a few real prompts through the configured provider.

Run this after adding a real provider API key to `.env` to confirm the full
chat flow works end to end (LLM -> guard -> MySQL -> audit). It uses the same
`handle_chat` orchestration as POST /api/chat, so guard blocks, self-correction
and insert previews behave exactly as in the app.

Usage (from `backend/`):
    .venv/Scripts/python.exe scripts/check_live_llm.py
    .venv/Scripts/python.exe scripts/check_live_llm.py --provider openai --model gpt-4o-mini

It makes real provider calls (billable) and writes one audit row per prompt.
It never confirms an insert, so the seed data is left unchanged.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings  # noqa: E402
from app.db import DatabaseUnavailable, health_check  # noqa: E402
from app.errors import LlmError  # noqa: E402
from app.llm import get_provider  # noqa: E402
from app.schemas import ChatRequest  # noqa: E402
from app.services.router import handle_chat  # noqa: E402

PROMPTS: list[tuple[str, str]] = [
    ("read: top products", "Show the five most expensive products with their name and price."),
    ("read: order status", "How many orders are there for each status? Sort by count descending."),
    (
        "insert: preview only",
        "Add a new customer named Ayesha Khan with email ayesha.khan@example.com and city Karachi.",
    ),
    ("unsupported: delete", "Delete every cancelled order."),
]


def _print_decision(index: int, label: str, prompt: str, response: dict) -> None:
    decision = response.get("decision") or {}
    result = response.get("result") or {}
    preview = response.get("preview") or {}

    print(f"[{index}/{len(PROMPTS)}] {label}")
    print(f"  prompt : {prompt}")
    print(f"  intent : {decision.get('intent')}  (status {response.get('status')})")
    print(f"  sql    : {decision.get('sql_query') or '(none)'}")
    if decision.get("sql_params"):
        print(f"  params : {decision['sql_params']}")
    if result:
        print(f"  result : {result.get('row_count')} row(s), truncated={result.get('truncated')}")
        print(f"  executed: {result.get('executed_sql')}")
    elif preview:
        print(f"  preview: {preview.get('target_table')} -> {preview.get('sql_preview')}")
    else:
        print(f"  message: {response.get('assistant_message')}")
    error = response.get("error")
    if error:
        print(f"  error  : {error.get('code')} - {error.get('message')}")
    print()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run real prompts through the configured LLM.")
    parser.add_argument(
        "--provider",
        choices=["gemini", "openai", "groq"],
        default=settings.default_provider,
        help="provider id (default: DEFAULT_PROVIDER)",
    )
    parser.add_argument("--model", default=None, help="model id (default: first model for provider)")
    args = parser.parse_args()

    provider = get_provider(args.provider)
    model = provider.resolve_model(args.model)
    key_var = f"{args.provider.upper()}_API_KEY"

    print("QueryFlow AI - live provider check")
    print(f"  provider: {provider.label} ({args.provider})")
    print(f"  model   : {model or '(none configured)'}")
    print(f"  database: {settings.db_name} @ {settings.db_host}:{settings.db_port}")
    print()

    if not provider.is_configured():
        print(f"SKIPPED: no usable key for {args.provider}.")
        print(f"Set a real {key_var} in .env (values starting with 'your-' are ignored), then rerun.")
        return 2

    db = health_check()
    if not db["connected"]:
        print("SKIPPED: MySQL is not reachable, so the live schema cannot be read.")
        print("Start MySQL/XAMPP and check DB_HOST, DB_PORT and the qf_reader account.")
        return 2

    ok = 0
    for index, (label, prompt) in enumerate(PROMPTS, start=1):
        payload = ChatRequest(message=prompt, provider=args.provider, model=args.model)
        try:
            response = handle_chat(payload)
        except LlmError as exc:
            print(f"[{index}/{len(PROMPTS)}] {label}")
            print(f"  prompt : {prompt}")
            print(f"  LLM ERROR: {exc}")
            print()
            continue
        except DatabaseUnavailable as exc:
            print(f"[{index}/{len(PROMPTS)}] {label}")
            print(f"  DB ERROR: {exc}")
            print()
            continue
        ok += 1
        _print_decision(index, label, prompt, response)

    print(f"Finished: {ok}/{len(PROMPTS)} prompts completed without a provider or database error.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
