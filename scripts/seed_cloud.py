"""Import db/seed.sql into the hosted MySQL with the admin account.

Same inputs as scripts/cloud_setup.ps1, and the same guarantee: it is safe to
run twice. Nothing is printed that is not already in the repository — the admin
password is read from deploy-secrets/admin.env and never echoed.

    python scripts/seed_cloud.py [--database queryflow] [--dry-run]

The SQL comes from db/seed.sql, which is written to be idempotent (see the
header of that file). This script only splits it into single statements,
executes them in one transaction and reports the row counts afterwards.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ADMIN_ENV = REPO_ROOT / "deploy-secrets" / "admin.env"
DEFAULT_SEED = REPO_ROOT / "db" / "seed.sql"

# The seed must never touch these, and a guard here means a future edit to the
# SQL file cannot quietly start writing sign-in accounts or audit history.
FORBIDDEN_TABLES = ("app_users", "ai_audit_logs", "llm_daily_usage", "insert_idempotency")
COUNTED_TABLES = ("customers", "products", "orders")


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


def statements(sql: str) -> list[str]:
    """Split a SQL file into single statements, skipping comments and quotes."""
    out: list[str] = []
    current: list[str] = []
    quote: str | None = None
    index = 0
    length = len(sql)
    while index < length:
        char = sql[index]
        if quote is not None:
            current.append(char)
            if char == "\\" and index + 1 < length:
                current.append(sql[index + 1])
                index += 2
                continue
            if char == quote:
                if index + 1 < length and sql[index + 1] == quote:
                    current.append(sql[index + 1])
                    index += 2
                    continue
                quote = None
            index += 1
            continue
        if char in ("'", '"', "`"):
            quote = char
            current.append(char)
            index += 1
            continue
        if char == "-" and sql[index : index + 2] == "--":
            newline = sql.find("\n", index)
            index = length if newline == -1 else newline + 1
            continue
        if char == ";":
            statement = "".join(current).strip()
            if statement:
                out.append(statement)
            current = []
            index += 1
            continue
        current.append(char)
        index += 1
    tail = "".join(current).strip()
    if tail:
        out.append(tail)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--admin-env", default=str(DEFAULT_ADMIN_ENV))
    parser.add_argument("--seed", default=str(DEFAULT_SEED))
    parser.add_argument("--database", default="queryflow")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    admin_env = Path(args.admin_env)
    seed_path = Path(args.seed)
    for path in (admin_env, seed_path):
        if not path.is_file():
            print(f"missing file: {path}", file=sys.stderr)
            return 1

    admin = read_env(admin_env)
    required = ("DB_HOST", "DB_PORT", "DB_ADMIN_USER", "DB_ADMIN_PASSWORD")
    missing = [key for key in required if not admin.get(key)]
    if missing:
        print(f"{admin_env} is missing: {', '.join(missing)}", file=sys.stderr)
        return 1

    ca_rel = admin.get("CA_CERT_FILE", "")
    ca_path = REPO_ROOT / ca_rel if ca_rel else None
    if ca_rel and not ca_path.is_file():  # type: ignore[union-attr]
        print(f"missing CA certificate: {ca_path}", file=sys.stderr)
        return 1

    batch = statements(seed_path.read_text(encoding="utf-8"))
    # Checked after the comments are stripped, so the file may still explain
    # which tables it leaves alone.
    executable = "\n".join(batch).lower()
    for table in FORBIDDEN_TABLES:
        if table in executable:
            print(f"refusing to run: {seed_path.name} writes to {table}", file=sys.stderr)
            return 1
    if args.dry_run:
        print(f"{len(batch)} statements in {seed_path.name}; nothing executed.")
        return 0

    try:
        import pymysql
    except ImportError:
        print("pymysql is not installed; run this with backend/.venv/Scripts/python.exe", file=sys.stderr)
        return 1

    connect_kwargs: dict = {
        "host": admin["DB_HOST"],
        "port": int(admin["DB_PORT"]),
        "user": admin["DB_ADMIN_USER"],
        "password": admin["DB_ADMIN_PASSWORD"],
        "database": args.database,
        "charset": "utf8mb4",
        "connect_timeout": 20,
        "autocommit": False,
    }
    if ca_path is not None:
        connect_kwargs["ssl"] = {"ca": str(ca_path), "check_hostname": True}

    connection = pymysql.connect(**connect_kwargs)
    try:
        with connection.cursor() as cursor:
            print(f"seeding `{args.database}` with {seed_path.name} ...")
            for statement in batch:
                if statement.upper().startswith("USE "):
                    continue
                cursor.execute(statement)
            connection.commit()

            counts = {}
            for table in COUNTED_TABLES:
                cursor.execute(f"SELECT COUNT(*) FROM `{table}`")
                counts[table] = int(cursor.fetchone()[0])
    finally:
        connection.close()

    print("row counts after import:")
    for table, count in counts.items():
        print(f"  {table:<10} {count:>4}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
