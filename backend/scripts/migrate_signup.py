"""Add the public sign-up columns to an existing database (idempotent).

Usage:
    cd backend && python scripts/migrate_signup.py
    cd backend && python scripts/migrate_signup.py --promote-admin my_account

`app_users` gains an optional unique `email` and an `is_admin` flag. It uses the
admin credentials (DB_ADMIN_USER / DB_ADMIN_PASSWORD) because no app account may
ALTER a table. Safe to run twice: every step is skipped when it is already done.

Existing accounts keep working. Nothing is promoted to administrator unless you
ask for it with --promote-admin, so a public deployment can never widen an old
account by accident.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine  # noqa: E402

from app.config import settings  # noqa: E402

EMAIL_INDEX = "uq_app_users_email"


def admin_engine():
    return create_engine(
        settings.admin_database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 10, **settings.ssl_connect_args},
    )


def _columns(connection) -> set[str]:
    rows = connection.exec_driver_sql(
        "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS"
        " WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'app_users'"
    ).scalars()
    return {str(name).lower() for name in rows}


def _indexes(connection) -> set[str]:
    rows = connection.exec_driver_sql(
        "SELECT DISTINCT INDEX_NAME FROM INFORMATION_SCHEMA.STATISTICS"
        " WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'app_users'"
    ).scalars()
    return {str(name).lower() for name in rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--promote-admin",
        action="append",
        default=[],
        metavar="USERNAME",
        help="mark an existing account as the operator's (repeatable)",
    )
    args = parser.parse_args()

    engine = admin_engine()
    with engine.begin() as connection:
        columns = _columns(connection)
        if not columns:
            print("app_users is missing; run db/schema.sql first.", file=sys.stderr)
            return 1

        if "email" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE app_users ADD COLUMN email VARCHAR(150) NULL AFTER username"
            )
            print("added app_users.email")
        else:
            print("app_users.email already present")

        if "is_admin" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE app_users ADD COLUMN is_admin TINYINT(1) NOT NULL DEFAULT 0"
                " AFTER is_active"
            )
            print("added app_users.is_admin")
        else:
            print("app_users.is_admin already present")

        if EMAIL_INDEX not in _indexes(connection):
            connection.exec_driver_sql(
                f"ALTER TABLE app_users ADD UNIQUE KEY {EMAIL_INDEX} (email)"
            )
            print("added app_users unique email index")
        else:
            print("app_users unique email index already present")

        for username in args.promote_admin:
            result = connection.exec_driver_sql(
                "UPDATE app_users SET is_admin = 1 WHERE username = %s", (username,)
            )
            if int(result.rowcount or 0) == 0:
                print(f"warning: no account named {username!r}; nothing promoted", file=sys.stderr)
            else:
                print(f"promoted {username!r} to administrator")

    print("sign-up migration complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
