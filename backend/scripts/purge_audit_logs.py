"""Delete `ai_audit_logs` rows older than the retention window (admin only).

The app accounts are deliberately denied DELETE on the audit table, so this
script connects with `DB_ADMIN_USER` / `DB_ADMIN_PASSWORD` (defaults: `root`
with an empty password, as XAMPP ships) and reuses `DB_HOST`, `DB_PORT` and
`DB_NAME` from `.env`. The window defaults to `AUDIT_RETENTION_DAYS` (90).

Usage (from `backend/`):
    .venv/Scripts/python.exe scripts/purge_audit_logs.py --dry-run
    .venv/Scripts/python.exe scripts/purge_audit_logs.py
    .venv/Scripts/python.exe scripts/purge_audit_logs.py --days 30
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import quote_plus

from sqlalchemy import create_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings  # noqa: E402
from app.services.audit import purge_old_logs  # noqa: E402


def admin_database_url() -> str:
    user = os.environ.get("DB_ADMIN_USER", "root")
    password = os.environ.get("DB_ADMIN_PASSWORD", "")
    return (
        "mysql+pymysql://"
        f"{quote_plus(user)}:{quote_plus(password)}"
        f"@{settings.db_host}:{settings.db_port}/{settings.db_name}?charset=utf8mb4"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Delete audit rows older than the retention window."
    )
    parser.add_argument(
        "--days",
        type=int,
        default=settings.audit_retention_days,
        help="retention window in days (default: AUDIT_RETENTION_DAYS)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="count the rows that would be deleted without deleting them",
    )
    args = parser.parse_args(argv)

    if args.days < 1:
        print("FAILED: --days must be at least 1.")
        return 2

    user = os.environ.get("DB_ADMIN_USER", "root")
    print("QueryFlow AI - audit retention purge")
    print(f"  database: {settings.db_name} @ {settings.db_host}:{settings.db_port}")
    print(f"  account : {user} (admin; app accounts cannot DELETE)")
    print(f"  window  : older than {args.days} day(s)")
    print(f"  mode    : {'dry run' if args.dry_run else 'delete'}")
    print()

    engine = create_engine(admin_database_url(), pool_pre_ping=True)
    try:
        with engine.begin() as connection:
            affected = purge_old_logs(connection, args.days, dry_run=args.dry_run)
    except Exception as exc:  # noqa: BLE001 - report, never traceback at the operator
        print(f"FAILED: {exc}")
        print("Check that MySQL is running and DB_ADMIN_USER / DB_ADMIN_PASSWORD can DELETE.")
        return 1
    finally:
        engine.dispose()

    action = "would delete" if args.dry_run else "deleted"
    print(f"{action} {affected} audit row(s) older than {args.days} day(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
