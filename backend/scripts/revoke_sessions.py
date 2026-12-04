"""Sign a user out of every existing session by bumping their session epoch.

Session tokens are stateless, so nothing can delete them; each token carries the
`session_epoch` it was minted with and is rejected once that no longer matches
`app_users`. This script bumps it, so every token issued so far stops working
while the password, the account and the sign-in flow stay exactly as they are.

Uses `DB_ADMIN_USER` / `DB_ADMIN_PASSWORD` (defaults: `root` with an empty
password, as XAMPP ships) because no app account may write `app_users`.

Usage (from `backend/`):
    .venv/Scripts/python.exe scripts/revoke_sessions.py --username sara
    .venv/Scripts/python.exe scripts/revoke_sessions.py --all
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
        description="Invalidate every existing session token for a user."
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--username", help="sign out this user everywhere")
    target.add_argument("--all", action="store_true", help="sign out every user")
    args = parser.parse_args(argv)

    username = (args.username or "").strip()
    if args.username is not None and not username:
        print("FAILED: --username must not be empty.")
        return 2

    if args.all:
        statement = "UPDATE app_users SET session_epoch = session_epoch + 1"
        params = ()
        scope = "all users"
    else:
        statement = "UPDATE app_users SET session_epoch = session_epoch + 1 WHERE username = %s"
        params = (username,)
        scope = f"user '{username}'"

    print("QueryFlow AI - revoke sessions")
    print(f"  database: {settings.db_name} @ {settings.db_host}:{settings.db_port}")
    print(f"  scope   : {scope}")
    print()

    engine = create_engine(admin_database_url(), pool_pre_ping=True)
    try:
        with engine.begin() as connection:
            affected = connection.exec_driver_sql(statement, params).rowcount
    except Exception as exc:  # noqa: BLE001 - report, never traceback at the operator
        print(f"FAILED: {exc}")
        print("Check that MySQL is running, the column exists (see README) and")
        print("DB_ADMIN_USER / DB_ADMIN_PASSWORD can update app_users.")
        return 1
    finally:
        engine.dispose()

    if affected == 0:
        print(f"No account matched {scope}; nothing to revoke.")
        return 1

    print(f"Revoked the issued sessions of {scope}. Signing in again works as before.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
