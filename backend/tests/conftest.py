"""Shared pytest setup: environment and import path for the backend package."""

from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Secrets must exist before app.config is imported (it caches settings).
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("APP_SECRET_KEY", "test-secret-key-0123456789abcdef0123456789abcdef")
os.environ.setdefault("DB_NAME", "queryflow")
# APP_ENV=test exempts the suite from the required DB passwords, so no test
# credentials exist here at all. The opt-in live database test uses the real
# accounts from .env (process env overrides .env, so do not fake them here).
os.environ.setdefault("MAX_ROWS", "500")
os.environ.setdefault("PREVIEW_TTL_MINUTES", "15")
os.environ.setdefault("CLARIFICATION_MAX_ROUNDS", "2")
os.environ.setdefault("HISTORY_MAX_MESSAGES", "10")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "600")
os.environ.setdefault("RATE_LIMIT_PER_IP_PER_MINUTE", "600")
# The API tests never touch MySQL, so the daily counter is off unless a test
# enables it on purpose — including the global cap, which would otherwise read
# the counter table.
os.environ.setdefault("LLM_DAILY_LIMIT_PER_USER", "0")
os.environ.setdefault("SIGNUP_LLM_DAILY_LIMIT", "0")
os.environ.setdefault("GLOBAL_LLM_DAILY_LIMIT", "0")
os.environ.setdefault("SIGNUP_DAILY_LIMIT", "0")
os.environ.setdefault("SIGNUP_ENABLED", "true")
os.environ.setdefault("TURNSTILE_SECRET", "")
os.environ.setdefault("GEMINI_API_KEY", "test-gemini-key")
os.environ.setdefault("OPENAI_API_KEY", "")
os.environ.setdefault("GROQ_API_KEY", "")
os.environ.setdefault("DEFAULT_PROVIDER", "gemini")
os.environ.setdefault("DEFAULT_MODEL", "gemini-2.5-flash")
