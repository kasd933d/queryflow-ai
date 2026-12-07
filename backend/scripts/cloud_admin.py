"""Cloud admin connection settings, read from the untracked deploy-secrets files.

The backend's `settings.admin_database_url` comes from `.env`, which points at
the local MySQL. The operator scripts that change the *hosted* database need
`deploy-secrets/admin.env` instead, and the CA certificate next to it. No value
read here is ever printed.
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SECRETS = REPO_ROOT / "deploy-secrets"
DEFAULT_ADMIN_ENV = SECRETS / "admin.env"
DEFAULT_RENDER_ENV = SECRETS / "render-env.txt"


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


def admin_settings(admin_env: Path | str = DEFAULT_ADMIN_ENV) -> dict[str, str]:
    """Return the admin connection fields, or raise ValueError naming what is missing."""
    admin = read_env(Path(admin_env))
    required = ("DB_HOST", "DB_PORT", "DB_ADMIN_USER", "DB_ADMIN_PASSWORD")
    missing = [key for key in required if not admin.get(key)]
    if missing:
        raise ValueError(f"{admin_env} is missing: {', '.join(missing)}")

    ca_rel = admin.get("CA_CERT_FILE", "")
    ca_path = None
    if ca_rel:
        ca_path = REPO_ROOT / ca_rel
        if not ca_path.is_file():
            raise ValueError(f"missing CA certificate: {ca_path}")

    return {
        "host": admin["DB_HOST"],
        "port": admin["DB_PORT"],
        "user": admin["DB_ADMIN_USER"],
        "password": admin["DB_ADMIN_PASSWORD"],
        "ca": str(ca_path) if ca_path else "",
    }


def connect_kwargs(admin_env: Path | str, database: str) -> dict:
    """PyMySQL connection arguments for the admin account (TLS when a CA is set)."""
    fields = admin_settings(admin_env)
    kwargs: dict = {
        "host": fields["host"],
        "port": int(fields["port"]),
        "user": fields["user"],
        "password": fields["password"],
        "database": database,
        "charset": "utf8mb4",
        "connect_timeout": 20,
        "autocommit": True,
    }
    if fields["ca"]:
        kwargs["ssl"] = {"ca": fields["ca"], "check_hostname": True}
    return kwargs
