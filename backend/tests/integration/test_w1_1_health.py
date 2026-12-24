"""W1.1 integration tests: /live and /ready against real PostgreSQL 17 and Docker Compose."""

from __future__ import annotations

import os
import subprocess
import time
from urllib.parse import urlsplit

import httpx
import pytest
from sqlalchemy import Engine, text
from tests.conftest import UvicornServer, get_admin_url, get_app_url, get_compose_file

pytestmark = pytest.mark.integration

BASE_FORBIDDEN_SUBSTRINGS = (
    "agentos_owner",
    "agentos_app",
    "postgresql",
    "psycopg",
    "127.0.0.1",
    "5432",
    "password",
)


def _forbidden_leak_tokens() -> tuple[str, ...]:
    tokens = list(BASE_FORBIDDEN_SUBSTRINGS)
    for env_key in ("POSTGRES_PASSWORD", "AGENTOS_APP_PASSWORD"):
        val = os.environ.get(env_key, "").strip()
        if val:
            tokens.append(val.lower())
    for url in (get_admin_url(), get_app_url()):
        parsed = urlsplit(url)
        if parsed.username:
            tokens.append(parsed.username.lower())
        if parsed.password:
            tokens.append(parsed.password.lower())
    return tuple(dict.fromkeys(tokens))


def _assert_no_secrets_leaked(body_text: str) -> None:
    lowered = body_text.lower()
    for token in _forbidden_leak_tokens():
        assert token not in lowered, f"Response leaked sensitive token (len={len(token)})"


def _run_compose(*args: str) -> None:
    compose_file = get_compose_file()
    cmd = ["docker", "compose", "-f", str(compose_file), *args]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 0, (
        f"Command failed ({result.returncode}): {' '.join(cmd)}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


def test_w1_1_health_live_ready_and_db_outage_recovery(db_admin_engine: Engine) -> None:
    with db_admin_engine.connect() as conn:
        expected_schema = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one()

    with UvicornServer(wait_ready=True) as server:
        # Positive: both /live and /ready return 200 and match real DB schema revision.
        with httpx.Client(base_url=server.base_url, timeout=5.0) as client:
            live_resp = client.get("/live")
            ready_resp = client.get("/ready")

        assert live_resp.status_code == 200
        assert live_resp.json() == {"status": "live"}
        _assert_no_secrets_leaked(live_resp.text)

        assert ready_resp.status_code == 200
        ready_body = ready_resp.json()
        assert ready_body["status"] == "ready"
        assert ready_body["db_connected"] is True
        assert ready_body["schema_version"] == expected_schema
        _assert_no_secrets_leaked(ready_resp.text)

        # Negative: stop only the isolated test PostgreSQL container; /live stays 200, /ready -> 503.
        _run_compose("stop", "postgres")
        try:
            with httpx.Client(base_url=server.base_url, timeout=10.0) as client:
                live_down = client.get("/live")
                ready_down = client.get("/ready")

            assert live_down.status_code == 200
            assert live_down.json() == {"status": "live"}
            _assert_no_secrets_leaked(live_down.text)

            assert ready_down.status_code == 503
            ready_down_body = ready_down.json()
            assert ready_down_body["status"] == "not_ready"
            assert ready_down_body["error_code"] == "DB_UNAVAILABLE"
            _assert_no_secrets_leaked(ready_down.text)
        finally:
            _run_compose("start", "postgres")

        # Recovery: poll /ready until real PostgreSQL 17 is healthy again and schema matches.
        deadline = time.monotonic() + 45.0
        recovered: httpx.Response | None = None
        while time.monotonic() < deadline:
            try:
                resp = httpx.get(f"{server.base_url}/ready", timeout=5.0)
                if resp.status_code == 200:
                    recovered = resp
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.5)

        assert recovered is not None, "/ready did not recover to 200 after starting postgres"
        recovered_body = recovered.json()
        assert recovered_body["status"] == "ready"
        assert recovered_body["db_connected"] is True
        assert recovered_body["schema_version"] == expected_schema
        _assert_no_secrets_leaked(recovered.text)


def test_guard_refuses_other_role(db_admin_engine):
    from sqlalchemy import create_engine
    from tests.conftest import get_app_url
    from tests.runtime import guard

    engine = create_engine(get_app_url())
    try:
        with pytest.raises(RuntimeError, match="Unexpected cleanup target"):
            guard(engine)
    finally:
        engine.dispose()
