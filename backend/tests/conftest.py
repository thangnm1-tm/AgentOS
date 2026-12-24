"""Shared pytest fixtures and real-process helpers for W1/W2 tests."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import socket
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import Engine, create_engine, text
from tests.runtime import child_env, guard

from app.db.bootstrap import hash_password

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

LOCKED_SNAPSHOT_SHA256 = "198c8f2110a49ae19ad5852c9b40c34fc9c3b4e62f989fc515f74be4c2d95cb0"


def get_admin_url() -> str:
    """Return the admin PostgreSQL URL from environment."""
    url = os.environ.get("AGENTOS_DATABASE_ADMIN_URL", "").strip()
    if not url:
        raise RuntimeError("AGENTOS_DATABASE_ADMIN_URL must be set for integration tests.")
    return url


def get_app_url() -> str:
    """Return the least-privilege app PostgreSQL URL from environment."""
    url = os.environ.get("AGENTOS_DATABASE_APP_URL", "").strip()
    if not url:
        raise RuntimeError("AGENTOS_DATABASE_APP_URL must be set for integration tests.")
    return url


def get_worker_url() -> str:
    """Return the least-privilege worker PostgreSQL URL from environment."""
    url = os.environ.get("AGENTOS_DATABASE_WORKER_URL", "").strip()
    if not url:
        raise RuntimeError("AGENTOS_DATABASE_WORKER_URL must be set for integration tests.")
    return url


def get_snapshot_path() -> Path:
    """Return the locked public release snapshot path."""
    raw = os.environ.get("AGENTOS_SNAPSHOT_PATH")
    return Path(raw) if raw else REPO_ROOT / "data" / "public" / "fastapi-releases.json"


def get_plan_path() -> Path:
    """Return the docs/plan.json metadata path."""
    raw = os.environ.get("AGENTOS_PLAN_PATH")
    return Path(raw) if raw else REPO_ROOT / "docs" / "plan.json"


def get_compose_file() -> Path:
    """Return the Docker Compose file path used for real PostgreSQL 17."""
    raw = os.environ.get("AGENTOS_COMPOSE_FILE")
    return Path(raw) if raw else REPO_ROOT / "compose.yaml"


def get_olist_source_dir() -> Path:
    """Return the host-local Olist source directory outside Git."""
    raw = os.environ.get("AGENTOS_OLIST_SOURCE_DIR", "").strip()
    if raw:
        return Path(raw)
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return (base / "AgentOS" / "sources" / "olist-20211001").resolve()
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return (base / "agentos" / "sources" / "olist-20211001").resolve()


def _unlink_readonly_safe(path: Path) -> None:
    """Unlink a file after clearing read-only attributes on Windows/POSIX."""
    try:
        if path.exists() or path.is_symlink():
            if not path.is_symlink():
                os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            path.unlink(missing_ok=True)
    except OSError:
        pass


def remove_tree_readonly_safe(root: Path) -> None:
    """Recursively remove a directory tree, clearing read-only bits before unlink."""
    if not root.exists():
        return
    for current_root, dir_names, file_names in os.walk(root, topdown=False):
        current_path = Path(current_root)
        for fname in file_names:
            _unlink_readonly_safe(current_path / fname)
        for dname in dir_names:
            sub = current_path / dname
            try:
                os.chmod(sub, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
                sub.rmdir()
            except OSError:
                pass
    try:
        os.chmod(root, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
        root.rmdir()
    except OSError:
        pass


def create_temp_artifact_dir() -> Path:
    """Create a fresh artifact storage directory strictly outside REPO_ROOT."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        parent = base / "AgentOS" / "test-artifacts"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
        parent = base / "agentos" / "test-artifacts"
    target = (parent / str(uuid.uuid4())).resolve()
    if target.is_relative_to(REPO_ROOT.resolve()):
        raise RuntimeError(f"Test artifact directory must be outside repository root: {target}")
    target.mkdir(parents=True, exist_ok=True)
    return target


def load_locked_snapshot() -> tuple[dict[str, Any], str]:
    """Independently load and hash-verify the locked FastAPI releases snapshot."""
    plan_path = get_plan_path()
    snapshot_path = get_snapshot_path()

    if not plan_path.is_file():
        raise RuntimeError(f"Missing plan metadata file: {plan_path}")
    if not snapshot_path.is_file():
        raise RuntimeError(f"Missing locked snapshot file: {snapshot_path}")

    plan_data = json.loads(plan_path.read_text(encoding="utf-8"))
    expected_sha256 = plan_data.get("public_sha256")
    if expected_sha256 != LOCKED_SNAPSHOT_SHA256:
        raise RuntimeError(
            f"Unexpected plan public_sha256: {expected_sha256!r} != {LOCKED_SNAPSHOT_SHA256!r}"
        )

    raw_bytes = snapshot_path.read_bytes()
    actual_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    if actual_sha256 != expected_sha256:
        raise RuntimeError(f"Snapshot SHA-256 mismatch: actual={actual_sha256} expected={expected_sha256}")

    payload = json.loads(raw_bytes.decode("utf-8"))
    return payload, actual_sha256


def find_free_port() -> int:
    """Find an available localhost TCP port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return int(sock.getsockname()[1])


class UvicornServer:
    """Manage a real uvicorn subprocess backed by PostgreSQL 17."""

    def __init__(
        self,
        *,
        port: int | None = None,
        extra_env: dict[str, str] | None = None,
        wait_ready: bool = True,
        artifact_storage_dir: Path | None = None,
        artifact_max_bytes: int | None = None,
        tool_max_output_bytes: int | None = None,
    ) -> None:
        self.host = "127.0.0.1"
        self.port = port if port is not None else find_free_port()
        self.extra_env = dict(extra_env) if extra_env else {}
        self.wait_ready = wait_ready
        self.artifact_storage_dir = artifact_storage_dir
        self.artifact_max_bytes = artifact_max_bytes
        self.tool_max_output_bytes = tool_max_output_bytes
        self._proc: subprocess.Popen[bytes] | None = None
        self._log_dir = tempfile.TemporaryDirectory(prefix="agentos_uvicorn_")
        self._log_path = Path(self._log_dir.name) / "server.log"
        self._log_file: Any | None = None

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def _build_env(self) -> dict[str, str]:
        env = child_env()
        env["AGENTOS_DATABASE_APP_URL"] = get_app_url()
        env["AGENTOS_SNAPSHOT_PATH"] = str(get_snapshot_path())
        env["AGENTOS_PLAN_PATH"] = str(get_plan_path())
        if self.artifact_storage_dir is not None:
            env["AGENTOS_ARTIFACT_STORAGE_DIR"] = str(self.artifact_storage_dir.resolve())
        if self.artifact_max_bytes is not None:
            env["AGENTOS_ARTIFACT_MAX_BYTES"] = str(self.artifact_max_bytes)
        if self.tool_max_output_bytes is not None:
            env["AGENTOS_TOOL_MAX_OUTPUT_BYTES"] = str(self.tool_max_output_bytes)
        env["PYTHONPATH"] = str(BACKEND_DIR)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env.update(self.extra_env)
        return env

    def read_logs(self) -> str:
        if not self._log_path.is_file():
            return ""
        return self._log_path.read_text(encoding="utf-8", errors="replace")

    def start(self, *, wait_ready: bool | None = None) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        self._log_file = self._log_path.open("ab")
        cmd = [
            sys.executable,
            "-X",
            "utf8",
            "-B",
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            self.host,
            "--port",
            str(self.port),
            "--log-level",
            "warning",
        ]
        self._proc = subprocess.Popen(
            cmd,
            cwd=str(BACKEND_DIR),
            env=self._build_env(),
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
        )
        check_ready = self.wait_ready if wait_ready is None else wait_ready
        self.wait_for_live()
        if check_ready:
            self.wait_for_ready()

    def wait_for_live(self, timeout: float = 20.0) -> None:
        deadline = time.monotonic() + timeout
        last_err: Exception | None = None
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                raise RuntimeError(
                    f"uvicorn exited prematurely with code {self._proc.returncode}:\n{self.read_logs()}"
                )
            try:
                resp = httpx.get(f"{self.base_url}/live", timeout=2.0)
                if resp.status_code == 200:
                    return
            except httpx.HTTPError as exc:
                last_err = exc
            time.sleep(0.15)
        raise RuntimeError(
            f"uvicorn /live did not become ready in {timeout}s (last_err={last_err}):\n{self.read_logs()}"
        )

    def wait_for_ready(self, timeout: float = 25.0) -> None:
        deadline = time.monotonic() + timeout
        last_status: int | None = None
        last_err: Exception | None = None
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                raise RuntimeError(
                    f"uvicorn exited prematurely with code {self._proc.returncode}:\n{self.read_logs()}"
                )
            try:
                resp = httpx.get(f"{self.base_url}/ready", timeout=3.0)
                last_status = resp.status_code
                if resp.status_code == 200:
                    return
            except httpx.HTTPError as exc:
                last_err = exc
            time.sleep(0.25)
        raise RuntimeError(
            f"uvicorn /ready did not return 200 in {timeout}s "
            f"(last_status={last_status}, last_err={last_err}):\n{self.read_logs()}"
        )

    def _terminate_proc(self, proc: subprocess.Popen[bytes]) -> None:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=10,
                check=False,
            )
            try:
                proc.wait(timeout=10.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5.0)
            return

        proc.terminate()
        try:
            proc.wait(timeout=10.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5.0)

    def _wait_port_closed(self, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.25)
                if sock.connect_ex((self.host, self.port)) != 0:
                    return
            time.sleep(0.1)

    def stop(self) -> None:
        if self._proc is not None:
            if self._proc.poll() is None:
                self._terminate_proc(self._proc)
            self._proc = None
        if self._log_file is not None:
            self._log_file.close()
            self._log_file = None
        self._wait_port_closed()

    def restart(self, *, wait_ready: bool | None = None) -> None:
        self.stop()
        time.sleep(0.25)
        self.start(wait_ready=wait_ready)

    def __enter__(self) -> UvicornServer:
        self.start()
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        self.stop()
        self._log_dir.cleanup()


class WorkerProcess:
    """Manage a real OS TurnWorker subprocess backed by PostgreSQL 17."""

    def __init__(self, *, extra_env: dict[str, str] | None = None) -> None:
        self.extra_env = dict(extra_env) if extra_env else {}
        self._proc: subprocess.Popen[bytes] | None = None
        self._log_dir = tempfile.TemporaryDirectory(prefix="agentos_worker_")
        self._log_path = Path(self._log_dir.name) / "worker.log"
        self._log_file: Any | None = None
        self._last_returncode: int | None = None

    @property
    def returncode(self) -> int | None:
        if self._proc is not None:
            rc = self._proc.poll()
            if rc is not None:
                self._last_returncode = rc
            return rc
        return self._last_returncode

    def _build_env(self) -> dict[str, str]:
        env = child_env()
        env["AGENTOS_DATABASE_WORKER_URL"] = get_worker_url()
        env["AGENTOS_SNAPSHOT_PATH"] = str(get_snapshot_path())
        env["AGENTOS_PLAN_PATH"] = str(get_plan_path())
        env["PYTHONPATH"] = str(BACKEND_DIR)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env.update(self.extra_env)
        return env

    def read_logs(self) -> str:
        if not self._log_path.is_file():
            return ""
        return self._log_path.read_text(encoding="utf-8", errors="replace")

    def start(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        self._last_returncode = None
        self._log_file = self._log_path.open("ab")
        cmd = [
            sys.executable,
            "-X",
            "utf8",
            "-B",
            "-m",
            "tests.process_worker",
        ]
        self._proc = subprocess.Popen(
            cmd,
            cwd=str(BACKEND_DIR),
            env=self._build_env(),
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
        )

    def wait(self, timeout: float = 20.0) -> int:
        if self._proc is None:
            if self._last_returncode is not None:
                return self._last_returncode
            raise RuntimeError("WorkerProcess has not been started.")
        rc = self._proc.wait(timeout=timeout)
        self._last_returncode = rc
        return rc

    def _terminate_proc(self, proc: subprocess.Popen[bytes]) -> None:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=10,
                check=False,
            )
            try:
                proc.wait(timeout=10.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5.0)
            return

        proc.terminate()
        try:
            proc.wait(timeout=10.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5.0)

    def stop(self) -> None:
        if self._proc is not None:
            if self._proc.poll() is None:
                self._terminate_proc(self._proc)
            self._last_returncode = self._proc.returncode
            self._proc = None
        if self._log_file is not None:
            self._log_file.close()
            self._log_file = None

    def __enter__(self) -> WorkerProcess:
        self.start()
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        self.stop()
        self._log_dir.cleanup()


def wait_for_turn_status(
    base_url: str,
    token: str,
    workspace_id: str,
    turn_id: str,
    target_statuses: set[str] | frozenset[str],
    timeout: float = 25.0,
) -> dict[str, Any]:
    """Poll GET turn endpoint until status reaches one of ``target_statuses``."""
    deadline = time.monotonic() + timeout
    last_body: dict[str, Any] | None = None
    with httpx.Client(base_url=base_url, timeout=10.0) as client:
        while time.monotonic() < deadline:
            resp = client.get(
                f"/api/v1/workspaces/{workspace_id}/turns/{turn_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp.status_code == 200, f"GET turn failed: HTTP {resp.status_code} {resp.text}"
            body: dict[str, Any] = resp.json()
            last_body = body
            if body.get("status") in target_statuses:
                return body
            time.sleep(0.15)
    raise AssertionError(
        f"Turn {turn_id} did not reach {sorted(target_statuses)} within {timeout}s; last={last_body}"
    )


def login_operator(base_url: str, username: str, password: str) -> dict[str, Any]:
    """Authenticate an operator via the real HTTP login endpoint."""
    with httpx.Client(base_url=base_url, timeout=10.0) as client:
        resp = client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": password},
        )
    assert resp.status_code == 200, f"Login failed for {username}: HTTP {resp.status_code} {resp.text}"
    data: dict[str, Any] = resp.json()
    return data


def create_temp_member(
    admin_engine: Engine,
    *,
    workspace_id: str,
    role: str,
    username_prefix: str = "tmp_member",
) -> dict[str, str]:
    """Create a temporary identity + membership for test fixture setup (admin only)."""
    username = f"{username_prefix}_{uuid.uuid4().hex[:12]}"
    password = secrets.token_urlsafe(24)
    identity_id = str(uuid.uuid4())
    pw_hash = hash_password(password)
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO public.identities (id, username, password_hash, is_active) "
                "VALUES (:id, :username, :pw_hash, true)"
            ),
            {"id": identity_id, "username": username, "pw_hash": pw_hash},
        )
        conn.execute(
            text(
                "INSERT INTO public.memberships (workspace_id, identity_id, role) VALUES (:ws_id, :id, :role)"
            ),
            {"ws_id": workspace_id, "id": identity_id, "role": role},
        )
    return {
        "identity_id": identity_id,
        "username": username,
        "password": password,
        "workspace_id": workspace_id,
        "role": role,
    }


def _unlink_artifact_relpaths(storage_dir: Path | None, relpaths: list[str]) -> None:
    if storage_dir is None or not relpaths:
        return
    root = storage_dir.resolve()
    for rel in relpaths:
        if not rel or rel.startswith(("/", "\\")) or "\\" in rel:
            continue
        candidate = (root / rel).resolve()
        if candidate != root and candidate.is_relative_to(root):
            _unlink_readonly_safe(candidate)


def cleanup_sessions_and_tokens(
    admin_engine: Engine,
    *,
    session_ids: list[str] | None = None,
    identity_ids: list[str] | None = None,
    temp_identity_ids: list[str] | None = None,
    artifact_ids: list[str] | None = None,
    audit_ids: list[int] | None = None,
    storage_dir: Path | None = None,
) -> None:
    """Delete test-created rows strictly in FK order using the admin engine."""
    guard(admin_engine)
    relpaths: list[str] = []
    with admin_engine.begin() as conn:
        # 1. tool_audit_logs BEFORE artifacts, turns, memberships, workspaces.
        if audit_ids:
            for aid in audit_ids:
                conn.execute(text("DELETE FROM public.tool_audit_logs WHERE id = :aid"), {"aid": aid})
        if artifact_ids:
            for art_id in artifact_ids:
                conn.execute(
                    text("DELETE FROM public.tool_audit_logs WHERE spillover_artifact_id = :art_id"),
                    {"art_id": art_id},
                )
        if session_ids:
            for sid in session_ids:
                conn.execute(
                    text(
                        "DELETE FROM public.tool_audit_logs "
                        "WHERE turn_id IN (SELECT id FROM public.turns WHERE session_id = :sid)"
                    ),
                    {"sid": sid},
                )
        if temp_identity_ids:
            for iid in temp_identity_ids:
                conn.execute(
                    text("DELETE FROM public.tool_audit_logs WHERE identity_id = :iid"),
                    {"iid": iid},
                )
        # 2. artifacts BEFORE memberships/workspaces/temp identities.
        if artifact_ids:
            for art_id in artifact_ids:
                rows = conn.execute(
                    text("SELECT storage_relpath FROM public.artifacts WHERE id = :art_id"),
                    {"art_id": art_id},
                ).all()
                relpaths.extend(str(r[0]) for r in rows if r[0])
                conn.execute(text("DELETE FROM public.artifacts WHERE id = :art_id"), {"art_id": art_id})
        if temp_identity_ids:
            for iid in temp_identity_ids:
                rows = conn.execute(
                    text("SELECT storage_relpath FROM public.artifacts WHERE created_by_identity_id = :iid"),
                    {"iid": iid},
                ).all()
                relpaths.extend(str(r[0]) for r in rows if r[0])
                conn.execute(
                    text("DELETE FROM public.artifacts WHERE created_by_identity_id = :iid"),
                    {"iid": iid},
                )
        # 3. session/turn graph.
        if session_ids:
            for sid in session_ids:
                conn.execute(
                    text(
                        "DELETE FROM public.idempotency_requests "
                        "WHERE turn_id IN (SELECT id FROM public.turns WHERE session_id = :sid)"
                    ),
                    {"sid": sid},
                )
                conn.execute(text("DELETE FROM public.messages WHERE session_id = :sid"), {"sid": sid})
                conn.execute(
                    text(
                        "DELETE FROM public.turn_events "
                        "WHERE turn_id IN (SELECT id FROM public.turns WHERE session_id = :sid)"
                    ),
                    {"sid": sid},
                )
                conn.execute(
                    text(
                        "DELETE FROM public.turn_step_results "
                        "WHERE turn_id IN (SELECT id FROM public.turns WHERE session_id = :sid)"
                    ),
                    {"sid": sid},
                )
                conn.execute(text("DELETE FROM public.turns WHERE session_id = :sid"), {"sid": sid})
                conn.execute(text("DELETE FROM public.sessions WHERE id = :sid"), {"sid": sid})

        # 4. auth_tokens.
        all_token_ids = list(identity_ids or []) + list(temp_identity_ids or [])
        for iid in all_token_ids:
            conn.execute(
                text("DELETE FROM public.auth_tokens WHERE identity_id = :iid"),
                {"iid": iid},
            )

        # 5. temporary memberships/identities/workspaces if explicitly requested.
        if temp_identity_ids:
            for iid in temp_identity_ids:
                conn.execute(text("DELETE FROM public.memberships WHERE identity_id = :iid"), {"iid": iid})
                conn.execute(text("DELETE FROM public.identities WHERE id = :iid"), {"iid": iid})
    _unlink_artifact_relpaths(storage_dir, relpaths)


@pytest.fixture
def artifact_storage_dir() -> Iterator[Path]:
    """Provide a fresh isolated artifact storage directory outside REPO_ROOT."""
    path = create_temp_artifact_dir()
    try:
        yield path
    finally:
        remove_tree_readonly_safe(path)


@pytest.fixture(scope="session")
def db_admin_engine() -> Iterator[Engine]:
    """Provide an admin SQLAlchemy engine after verifying real PostgreSQL 17 is reachable."""
    engine = create_engine(get_admin_url(), pool_pre_ping=True, future=True)
    guard(engine)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            version_row = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).first()
    except Exception as exc:
        engine.dispose()
        pytest.fail(f"Real PostgreSQL 17 database is required and unreachable or unmigrated: {exc}")

    if version_row is None or not version_row[0]:
        engine.dispose()
        pytest.fail("alembic_version table is empty; run `alembic upgrade head` before tests.")

    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def principals(db_admin_engine: Engine) -> dict[str, dict[str, str]]:
    """Seed real test principals (operator_a/ws-alpha, operator_b/ws-beta) with ephemeral passwords."""
    from tests.runtime import run_accounts

    return run_accounts(db_admin_engine)


def release_url(release_id: int) -> str:
    payload, _ = load_locked_snapshot()
    return str(next(row["html_url"] for row in payload["rows"] if row["id"] == release_id))


def source_title() -> str:
    return str(load_locked_snapshot()[0]["source"])
