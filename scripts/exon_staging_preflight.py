"""Read-only Exon staging configuration preflight (no network, no deployment).

Run with Karel's virtualenv. Output contains only check names/booleans, never
.env values, credentials, database rows or absolute filesystem paths.
A green result does not prove runtime database isolation or a successful release.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values
from sqlalchemy.engine import make_url


def separate_paths(a: Path, b: Path) -> bool:
    a, b = a.resolve(), b.resolve()
    return a != b and a not in b.parents and b not in a.parents


def https_origin(value: str | None) -> tuple | None:
    try:
        p = urlsplit(value or "")
        if (p.scheme != "https" or not p.hostname or p.username or p.password
                or p.path not in ("", "/") or p.query or p.fragment):
            return None
        return p.hostname.lower().rstrip("."), p.port or 443
    except (ValueError, TypeError):
        return None


def db_target(value: str | None, root: Path) -> tuple | None:
    try:
        if not value or "${" in value:
            return None
        url = make_url(value)
        backend = url.get_backend_name()
        if backend == "sqlite":
            if (not url.database or url.database == ":memory:" or url.query
                    or url.database.startswith("file:")):
                return None
            return "sqlite", (root / url.database).resolve()
        if backend in ("mysql", "mariadb") and url.database:
            # Pilot requires a different DB name even on different hosts:
            # DNS aliases and proxies cannot be proven isolated offline.
            return "mysql", url.database.casefold()
    except Exception:
        pass
    return None


def read_config(root: Path) -> dict:
    file = root / ".env"
    if not file.is_file() or file.is_symlink():
        return {}
    try:
        return dict(dotenv_values(file, interpolate=False))
    except (OSError, UnicodeError):
        return {}


def preflight(production: Path, staging: Path) -> dict:
    production, staging = production.resolve(), staging.resolve()
    checks = {
        "separate_application_roots": separate_paths(production, staging),
        "production_root_exists": production.is_dir(),
        "staging_root_exists": staging.is_dir(),
    }
    if not all(checks.values()):
        return {"configuration_checks_passed": False, "checks": checks,
                "runtime_verified": False}
    prod, stage = read_config(production), read_config(staging)
    p_origin, s_origin = https_origin(prod.get("APP_URL")), https_origin(stage.get("APP_URL"))
    p_db, s_db = db_target(prod.get("DATABASE_URL"), production), db_target(stage.get("DATABASE_URL"), staging)
    p_secret, s_secret = prod.get("APP_SECRET"), stage.get("APP_SECRET")
    p_storage, s_storage = production / "storage", staging / "storage"
    db_separate = bool(p_db and s_db and p_db != s_db)
    if db_separate and p_db[0] == s_db[0] == "sqlite":
        try:
            if p_db[1].exists() and s_db[1].exists() and p_db[1].samefile(s_db[1]):
                db_separate = False
        except OSError:
            db_separate = False
    checks.update({
        "production_env_readable": bool(prod),
        "staging_env_readable": bool(stage),
        "separate_https_origins": bool(p_origin and s_origin and p_origin != s_origin),
        "separate_database_configuration": db_separate,
        "separate_session_secrets": bool(p_secret and s_secret and len(s_secret) >= 32
            and s_secret != p_secret and not s_secret.startswith("CHANGE_ME") and "${" not in s_secret),
        "staging_secure_mode": stage.get("KAREL_ENV") == "production"
            and str(stage.get("SESSION_HTTPS_ONLY", "")).lower() in ("1", "true", "yes", "on"),
        "separate_storage_paths": (p_storage.is_dir() and s_storage.is_dir()
            and not p_storage.is_symlink() and not s_storage.is_symlink()
            and separate_paths(p_storage, s_storage)),
    })
    return {"configuration_checks_passed": all(checks.values()), "checks": checks,
            "runtime_verified": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--production", required=True, type=Path)
    parser.add_argument("--staging", required=True, type=Path)
    args = parser.parse_args()
    result = preflight(args.production, args.staging)
    print(json.dumps(result, indent=2))
    return 0 if result["configuration_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
