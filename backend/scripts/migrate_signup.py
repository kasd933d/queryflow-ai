"""Add the public sign-up columns to a database (idempotent).

Usage:
    cd backend && python scripts/migrate_signup.py
    cd backend && python scripts/migrate_signup.py --promote-admin my_account

`app_users` gains an optional unique `email` and an `is_admin` flag. It connects
as the admin account from `deploy-secrets/admin.env` (the hosted database) —
pass `--admin-env .env` for a local MySQL where the admin credentials live in
the project `.env` instead. No app account may ALTER a table, so the app
accounts cannot do this.

Safe to run twice: every step is skipped when it is already done. Nothing is
promoted to administrator unless you ask with --promote-admin, so a public
deployment can never widen an old account by accident.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pymysql  # noqa: E402

from cloud_admin import DEFAULT_ADMIN_ENV, connect_kwargs  # noqa: E402

EMAIL_INDEX = "uq_app_users_email"


def _columns(cursor, database: str) -> set[str]:
    cursor.execute(
        "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS"
        " WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'app_users'",
        (database,),
    )
    return {str(row[0]).lower() for row in cursor.fetchall()}


def _indexes(cursor, database: str) -> set[str]:
    cursor.execute(
        "SELECT DISTINCT INDEX_NAME FROM INFORMATION_SCHEMA.STATISTICS"
        " WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'app_users'",
        (database,),
    )
    return {str(row[0]).lower() for row in cursor.fetchall()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--admin-env", default=str(DEFAULT_ADMIN_ENV))
    parser.add_argument("--database", default="queryflow")
    parser.add_argument(
        "--promote-admin",
        action="append",
        default=[],
        metavar="USERNAME",
        help="mark an existing account as the operator's (repeatable)",
    )
    args = parser.parse_args()

    try:
        connection = pymysql.connect(**connect_kwargs(args.admin_env, args.database))
    except (ValueError, pymysql.MySQLError) as exc:
        print(f"could not connect as the admin account: {exc}", file=sys.stderr)
        return 1

    try:
        with connection.cursor() as cursor:
            columns = _columns(cursor, args.database)
            if not columns:
                print("app_users is missing; run db/schema.sql first.", file=sys.stderr)
                return 1

            if "email" not in columns:
                cursor.execute(
                    "ALTER TABLE app_users ADD COLUMN email VARCHAR(150) NULL AFTER username"
                )
                print("added app_users.email")
            else:
                print("app_users.email already present")

            if "is_admin" not in columns:
                cursor.execute(
                    "ALTER TABLE app_users ADD COLUMN is_admin TINYINT(1) NOT NULL DEFAULT 0"
                    " AFTER is_active"
                )
                print("added app_users.is_admin")
            else:
                print("app_users.is_admin already present")

            if EMAIL_INDEX not in _indexes(cursor, args.database):
                cursor.execute(
                    f"ALTER TABLE app_users ADD UNIQUE KEY {EMAIL_INDEX} (email)"
                )
                print("added app_users unique email index")
            else:
                print("app_users unique email index already present")

            for username in args.promote_admin:
                cursor.execute(
                    "UPDATE app_users SET is_admin = 1 WHERE username = %s", (username,)
                )
                if int(cursor.rowcount or 0) == 0:
                    print(
                        f"warning: no account named {username!r}; nothing promoted",
                        file=sys.stderr,
                    )
                else:
                    print(f"promoted {username!r} to administrator")

            cursor.execute("SELECT username, is_admin FROM app_users ORDER BY id")
            rows = cursor.fetchall()
    finally:
        connection.close()

    print("accounts:")
    for username, is_admin in rows:
        print(f"  {'admin' if int(is_admin) else 'user ':<5} {username}")
    print("sign-up migration complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
