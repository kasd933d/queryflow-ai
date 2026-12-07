"""Create (or align) the qf_auth account on an existing database.

`scripts/cloud_setup.ps1` is the full setup path for a new deployment. On an
existing one it would also re-run `create_user.py`, which resets the operator's
password — this script does only the sign-up part:

  * CREATE USER IF NOT EXISTS '<prefix>.qf_auth'@'%'
  * ALTER USER ... IDENTIFIED BY ... (so the stored password matches the env)
  * GRANT SELECT, INSERT ON <db>.app_users
  * verify the grants and that the account cannot read the data tables

Safe to re-run. Reads deploy-secrets/admin.env (host, port, admin, CA) and
deploy-secrets/render-env.txt (DB_AUTH_USER, DB_AUTH_PASSWORD) and never prints
a password.

    cd backend && python scripts/apply_signup_grants.py --dry-run
    cd backend && python scripts/apply_signup_grants.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pymysql  # noqa: E402

from cloud_admin import (  # noqa: E402
    DEFAULT_ADMIN_ENV,
    DEFAULT_RENDER_ENV,
    connect_kwargs,
    read_env,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--admin-env", default=str(DEFAULT_ADMIN_ENV))
    parser.add_argument("--render-env", default=str(DEFAULT_RENDER_ENV))
    parser.add_argument("--database", default="queryflow")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    render = read_env(Path(args.render_env))
    user = render.get("DB_AUTH_USER", "")
    password = render.get("DB_AUTH_PASSWORD", "")
    if not user or not password:
        print(
            f"{args.render_env} is missing DB_AUTH_USER / DB_AUTH_PASSWORD",
            file=sys.stderr,
        )
        return 1

    database = args.database
    statements = [
        f"CREATE USER IF NOT EXISTS '{user}'@'%' IDENTIFIED BY '{password}'",
        f"ALTER USER '{user}'@'%' IDENTIFIED BY '{password}'",
        f"GRANT SELECT, INSERT ON `{database}`.`app_users` TO '{user}'@'%'",
    ]

    if args.dry_run:
        for statement in statements:
            print(statement.replace(password, "***"))
        return 0

    try:
        admin_kwargs = connect_kwargs(args.admin_env, database)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    admin_connection = pymysql.connect(**admin_kwargs)
    try:
        with admin_connection.cursor() as cursor:
            for statement in statements:
                cursor.execute(statement)
            cursor.execute(f"SHOW GRANTS FOR '{user}'@'%'")
            grants = [str(row[0]) for row in cursor.fetchall()]
    finally:
        admin_connection.close()

    print(f"account ready: {user}")
    for grant in grants:
        print(f"  {grant}")

    auth_kwargs = dict(admin_kwargs)
    auth_kwargs.update(user=user, password=password)
    auth_connection = pymysql.connect(**auth_kwargs)
    try:
        with auth_connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM app_users")
            print(f"  qf_auth can read app_users: {int(cursor.fetchone()[0])} rows")
            try:
                cursor.execute("SELECT COUNT(*) FROM customers")
                print(
                    "  ERROR: qf_auth can read customers — the grant is too broad",
                    file=sys.stderr,
                )
                return 1
            except pymysql.MySQLError:
                print("  qf_auth cannot read customers (correct)")
    finally:
        auth_connection.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
