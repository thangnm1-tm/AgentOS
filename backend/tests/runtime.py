"""W1.5 Prevent integration fixtures from targeting an existing database."""

import os
import re

from sqlalchemy import text
from sqlalchemy.engine import Engine, make_url

from app.api.health import SCHEMA_HEAD


def child_env() -> dict[str, str]:
    keys = {
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "TMPDIR",
        "PATH",
        "PATHEXT",
        "LANG",
        "HOME",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "COMSPEC",
        "SYSTEMDRIVE",
    }
    return {k: v for k, v in os.environ.items() if k.upper() in keys}


def guard(engine: Engine) -> None:
    name = os.getenv("COMPOSE_PROJECT_NAME", "")
    if not re.fullmatch(r"agentos-g3-\d{8}t\d{6}z-[a-f0-9]{12}", name):
        raise RuntimeError("Use the isolated G1-G3 pipeline")
    expected = "agentos_test_" + name.split("-")[-1]
    for key, user in (("APP", "agentos_app"), ("WORKER", "agentos_worker"), ("ADMIN", "agentos_owner")):
        url = make_url(os.environ[f"AGENTOS_DATABASE_{key}_URL"])
        if (url.host, url.port, url.database, url.username) != (
            "127.0.0.1",
            int(os.environ["AGENTOS_PG_PORT"]),
            expected,
            user,
        ) or url.query:
            raise RuntimeError("Unverified test endpoint")
    if engine.url != make_url(os.environ["AGENTOS_DATABASE_ADMIN_URL"]):
        raise RuntimeError("Unexpected cleanup target")
    with engine.connect() as conn:
        if conn.scalar(text("select current_database()")) != expected:
            raise RuntimeError("Wrong database")
        if conn.scalars(text("select version_num from alembic_version")).all() != [SCHEMA_HEAD]:
            raise RuntimeError("Wrong test schema")


def approved_requests(case: str, count: int) -> list[bytes]:
    """Only replay explicitly selected, approved, byte-for-byte private inputs."""
    import hashlib
    import json
    from datetime import UTC, datetime
    from pathlib import Path

    import pytest

    path = os.environ.get("AGENTOS_REPLAY_MANIFEST")
    if not path:
        pytest.skip("BLOCKED_DATA " + case)
    f = Path(path).resolve(strict=True)
    if f.is_relative_to(Path(__file__).resolve().parents[2]):
        raise RuntimeError("Private input must be external")
    item = json.loads(f.read_bytes()).get(case)
    if item is None:
        pytest.skip("BLOCKED_DATA " + case)
    if not all(item.get(k) for k in ("permission_ref", "origin", "collected_at", "expires_at", "actor_ref")):
        raise ValueError("Missing provenance")
    if (
        not datetime.fromisoformat(item["collected_at"])
        <= datetime.now(UTC)
        < datetime.fromisoformat(item["expires_at"])
    ):
        raise ValueError("Input outside approved lifetime")
    result = []
    for src in item["requests"]:
        file = (f.parent / src["path"]).resolve(strict=True)
        if not file.is_relative_to(f.parent):
            raise ValueError("Unexpected source location")
        raw = file.read_bytes()
        if hashlib.sha256(raw).hexdigest() != src["sha256"]:
            raise ValueError("Source integrity failure")
        result.append(raw)
    if len(set(result)) != count or len(result) != count:
        raise ValueError("Unexpected input count")
    return result


def record(scope: str, **measurements) -> None:
    """Write only counts, statuses and digests selected by the calling assertion."""
    import json
    from datetime import UTC, datetime
    from pathlib import Path

    inventory = os.environ.get("AGENTOS_INVENTORY")
    if inventory:
        with Path(inventory).with_name("observations.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(dict(scope=scope, utc=datetime.now(UTC).isoformat(), **measurements)) + "\n")


# Share one isolated set across API and CLI tests. Never rotate credentials on an existing DB.
_run_accounts: dict[str, dict[str, str]] | None = None
_run_database: str | None = None


def run_accounts(db_admin_engine: Engine) -> dict[str, dict[str, str]]:
    global _run_accounts, _run_database
    guard(db_admin_engine)
    if _run_accounts is not None:
        if _run_database != db_admin_engine.url.database:
            raise RuntimeError("Different integration database")
        return _run_accounts
    _run_database = db_admin_engine.url.database
    _run_accounts = _create_accounts(db_admin_engine)
    return _run_accounts


def _create_accounts(db_admin_engine: Engine) -> dict[str, dict[str, str]]:
    import secrets

    from app.db.bootstrap import bootstrap_test_principals

    with db_admin_engine.connect() as conn:
        if conn.scalar(text("SELECT count(*) FROM identities")):
            raise RuntimeError("Integration suite needs an empty one-use database")
    pw_a = secrets.token_urlsafe(24)
    pw_b = secrets.token_urlsafe(24)
    seeded = bootstrap_test_principals(
        admin_url=os.environ["AGENTOS_DATABASE_ADMIN_URL"],
        password_a=pw_a,
        password_b=pw_b,
        update_passwords=False,
    )
    identities = seeded["identities"]
    return {
        "operator_a": {
            "username": "operator_a",
            "password": pw_a,
            "identity_id": str(identities["operator_a"]["identity_id"]),
            "workspace_id": str(identities["operator_a"]["workspace_id"]),
            "workspace_slug": str(identities["operator_a"]["workspace_slug"]),
        },
        "operator_b": {
            "username": "operator_b",
            "password": pw_b,
            "identity_id": str(identities["operator_b"]["identity_id"]),
            "workspace_id": str(identities["operator_b"]["workspace_id"]),
            "workspace_slug": str(identities["operator_b"]["workspace_slug"]),
        },
    }
