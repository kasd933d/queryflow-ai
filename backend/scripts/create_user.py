"""Create (or reset the password of) an app user.

Usage:
    cd backend && python scripts/create_user.py --username sara

The password is read with getpass so it never lands in shell history. Uses the
admin credentials (DB_ADMIN_USER / DB_ADMIN_PASSWORD, default root / empty)
because no app account may write app_users.

Resetting an existing password signs that user out everywhere (the session epoch
is bumped); use scripts/revoke_sessions.py to sign out without changing it.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path
from urllib.parse import quote_plus

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine  # noqa: E402

from app.config import settings  # noqa: E402
from app.services.auth import hash_password  # noqa: E402


def admin_engine():
    user = os.getenv("DB_ADMIN_USER", "root")
    password = os.getenv("DB_ADMIN_PASSWORD", "")
    url = (
        "mysql+pymysql://"
        f"{quote_plus(user)}:{quote_plus(password)}"
        f"@{settings.db_host}:{settings.db_port}/{settings.db_name}?charset=utf8mb4"
    )
    return create_engine(url, pool_pre_ping=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--username", required=True, help="login name (max 64 chars)")
    parser.add_argument(
        "--password",
        help="password (omit to be prompted; --password is visible in shell history)",
    )
    parser.add_argument("--inactive", action="store_true", help="create the user disabled")
    args = parser.parse_args()

    username = args.username.strip()
    if not username or len(username) > 64:
        parser.error("--username must be 1-64 characters")

    password = args.password or getpass.getpass("Password: ")
    if len(password) < 8:
        parser.error("password must be at least 8 characters")

    # Resetting a password also bumps `session_epoch`, so tokens minted with the
    # old password stop working immediately.
    statement = (
        "INSERT INTO app_users (username, password_hash, is_active) VALUES (%s, %s, %s)"
        " ON DUPLICATE KEY UPDATE password_hash = VALUES(password_hash),"
        " is_active = VALUES(is_active), session_epoch = session_epoch + 1"
    )
    params = (username, hash_password(password), 0 if args.inactive else 1)
    action = "disabled" if args.inactive else "created or updated"

    with admin_engine().begin() as connection:
        connection.exec_driver_sql(statement, params)

    print(f"User '{username}' {action}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
