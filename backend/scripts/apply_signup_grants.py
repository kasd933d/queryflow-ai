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

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
SECRETS = REPO_ROOT / "deploy-secrets"


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--admin-env", default=str(SECRETS / "admin.env"))
    parser.add_argument("--render-env", default=str(SECRETS / "render-env.txt"))
    parser.add_argument("--database", default="queryflow")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    admin = read_env(Path(args.admin_env))
    render = read_env(Path(args.render_env))

    missing = [
        name
        for name, value in (
            ("admin.env: DB_HOST", admin.get("DB_HOST")),
            ("admin.env: DB_PORT", admin.get("DB_PORT")),
            ("admin.env: DB_ADMIN_USER", admin.get("DB_ADMIN_USER")),
            ("admin.env: DB_ADMIN_PASSWORD", admin.get("DB_ADMIN_PASSWORD")),
            ("render-env.txt: DB_AUTH_USER", render.get("DB_AUTH_USER")),
            ("render-env.txt: DB_AUTH_PASSWORD", render.get("DB_AUTH_PASSWORD")),
        )
        if not value
    ]
    if missing:
        print("missing values:\n  " + "\n  ".join(missing), file=sys.stderr)
        return 1

    user = render["DB_AUTH_USER"]
    password = render["DB_AUTH_PASSWORD"]
    database = args.database

    ca_rel = admin.get("CA_CERT_FILE", "")
    ca_path = (REPO_ROOT / ca_rel) if ca_rel else None
    if ca_rel and not ca_path.is_file():  # type: ignore[union-attr]
        print(f"missing CA certificate: {ca_path}", file=sys.stderr)
        return 1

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
        import pymysql
    except ImportError:
        print(
            "pymysql is not installed; run this with backend/.venv/Scripts/python.exe",
            file=sys.stderr,
        )
        return 1

    connect_kwargs: dict = {
        "host": admin["DB_HOST"],
        "port": int(admin["DB_PORT"]),
        "user": admin["DB_ADMIN_USER"],
        "password": admin["DB_ADMIN_PASSWORD"],
        "database": database,
        "charset": "utf8mb4",
        "connect_timeout": 20,
        "autocommit": True,
    }
    if ca_path is not None:
        connect_kwargs["ssl"] = {"ca": str(ca_path), "check_hostname": True}

    admin_connection = pymysql.connect(**connect_kwargs)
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

    auth_kwargs = dict(connect_kwargs)
    auth_kwargs.update(user=user, password=password)
    auth_connection = pymysql.connect(**auth_kwargs)
    try:
        with auth_connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM app_users")
            print(f"  qf_auth can read app_users: {int(cursor.fetchone()[0])} rows")
            try:
                cursor.execute("SELECT COUNT(*) FROM customers")
                print("  ERROR: qf_auth can read customers — the grant is too broad", file=sys.stderr)
                return 1
            except pymysql.MySQLError:
                print("  qf_auth cannot read customers (correct)")
    finally:
        auth_connection.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
