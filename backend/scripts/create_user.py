"""Create (or reset the password of) an app user.

Usage:
    cd backend && python scripts/create_user.py --username sara

The password is read with getpass so it never lands in shell history. Uses the
admin credentials (DB_ADMIN_USER / DB_ADMIN_PASSWORD from .env, default
root with an empty password — the local XAMPP default) because no app account may
write app_users.

Resetting an existing password signs that user out everywhere (the session epoch
is bumped); use scripts/revoke_sessions.py to sign out without changing it.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine  # noqa: E402

from app.config import settings  # noqa: E402
from app.services.auth import hash_password  # noqa: E402


def admin_engine():
    return create_engine(
        settings.admin_database_url,
        pool_pre_ping=True,
        # TLS when the database is hosted (DB_SSL_CA); empty for local MySQL.
        connect_args={"connect_timeout": 10, **settings.ssl_connect_args},
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--username", required=True, help="login name (max 64 chars)")
    parser.add_argument(
        "--password",
        help="password (omit to be prompted; --password is visible in shell history)",
    )
    parser.add_argument("--inactive", action="store_true", help="create the user disabled")
    parser.add_argument(
        "--admin",
        action="store_true",
        help="make this the operator's account (inserts + the larger daily quota)",
    )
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
        "INSERT INTO app_users (username, password_hash, is_active, is_admin)"
        " VALUES (%s, %s, %s, %s)"
        " ON DUPLICATE KEY UPDATE password_hash = VALUES(password_hash),"
        # GREATEST keeps an existing admin an admin when only the password is reset.
        " is_active = VALUES(is_active), is_admin = GREATEST(is_admin, VALUES(is_admin)),"
        " session_epoch = session_epoch + 1"
    )
    params = (
        username,
        hash_password(password),
        0 if args.inactive else 1,
        1 if args.admin else 0,
    )
    action = "disabled" if args.inactive else "created or updated"

    with admin_engine().begin() as connection:
        connection.exec_driver_sql(statement, params)

    print(f"User '{username}' {action}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
