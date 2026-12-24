"""W1.4 E2E CLI tests against real uvicorn, real agentos CLI, real PG 17, and locked snapshot."""

from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import Engine, create_engine, text
from tests.runtime import child_env, guard

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
LOCKED_SNAPSHOT_SHA256 = "198c8f2110a49ae19ad5852c9b40c34fc9c3b4e62f989fc515f74be4c2d95cb0"
PUBLIC_SOURCE_NOTICE = "Truy vấn trực tiếp từ nguồn công khai (chưa dùng AI)"
RELEASE_PRIMARY_ID = 491347874  # 0.168.4
RELEASE_DISCONNECT_ID = 487069212  # 0.168.3

pytestmark = pytest.mark.integration


def _get_admin_url() -> str:
    url = os.environ.get("AGENTOS_DATABASE_ADMIN_URL", "").strip()
    if not url:
        raise RuntimeError("AGENTOS_DATABASE_ADMIN_URL must be set for CLI E2E tests.")
    return url


def _get_app_url() -> str:
    url = os.environ.get("AGENTOS_DATABASE_APP_URL", "").strip()
    if not url:
        raise RuntimeError("AGENTOS_DATABASE_APP_URL must be set for CLI E2E tests.")
    return url


def _get_worker_url() -> str:
    url = os.environ.get("AGENTOS_DATABASE_WORKER_URL", "").strip()
    if not url:
        raise RuntimeError("AGENTOS_DATABASE_WORKER_URL must be set for CLI E2E tests.")
    return url


def _get_snapshot_path() -> Path:
    raw = os.environ.get("AGENTOS_SNAPSHOT_PATH")
    return Path(raw) if raw else REPO_ROOT / "data" / "public" / "fastapi-releases.json"


def _get_plan_path() -> Path:
    raw = os.environ.get("AGENTOS_PLAN_PATH")
    return Path(raw) if raw else REPO_ROOT / "docs" / "plan.json"


def _load_locked_snapshot() -> tuple[dict[str, Any], str]:
    plan_path = _get_plan_path()
    snapshot_path = _get_snapshot_path()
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
        raise RuntimeError(f"Snapshot SHA-256 mismatch: {actual_sha256} != {expected_sha256}")

    return json.loads(raw_bytes.decode("utf-8")), actual_sha256


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return int(sock.getsockname()[1])


def _subprocess_env(role: str = "cli") -> dict[str, str]:
    env = child_env()
    if role == "api":
        env["AGENTOS_DATABASE_APP_URL"] = _get_app_url()
    if role == "worker":
        env["AGENTOS_DATABASE_WORKER_URL"] = _get_worker_url()
    env["AGENTOS_SNAPSHOT_PATH"] = str(_get_snapshot_path())
    env["AGENTOS_PLAN_PATH"] = str(_get_plan_path())
    env["PYTHONPATH"] = str(BACKEND_DIR)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


class _UvicornProcess:
    def __init__(self, port: int) -> None:
        self.port = port
        self._proc: subprocess.Popen[bytes] | None = None
        self._log_dir = tempfile.TemporaryDirectory(prefix="agentos_cli_uvicorn_")
        self._log_path = Path(self._log_dir.name) / "server.log"
        self._log_file: Any | None = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def _read_logs(self) -> str:
        if not self._log_path.is_file():
            return ""
        return self._log_path.read_text(encoding="utf-8", errors="replace")

    def start(self) -> None:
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
            "127.0.0.1",
            "--port",
            str(self.port),
            "--log-level",
            "warning",
        ]
        self._proc = subprocess.Popen(
            cmd,
            cwd=str(BACKEND_DIR),
            env=_subprocess_env("api"),
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + 25.0
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                raise RuntimeError(
                    f"uvicorn exited prematurely ({self._proc.returncode}):\n{self._read_logs()}"
                )
            try:
                resp = httpx.get(f"{self.base_url}/ready", timeout=3.0)
                if resp.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.25)
        raise RuntimeError(f"uvicorn /ready did not return 200 in 25s:\n{self._read_logs()}")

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
                if sock.connect_ex(("127.0.0.1", self.port)) != 0:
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

    def close(self) -> None:
        self.stop()
        self._log_dir.cleanup()


class _WorkerProcess:
    def __init__(self) -> None:
        self._proc: subprocess.Popen[bytes] | None = None
        self._log_dir = tempfile.TemporaryDirectory(prefix="agentos_cli_worker_")
        self._log_path = Path(self._log_dir.name) / "worker.log"
        self._log_file: Any | None = None

    def start(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        self._log_file = self._log_path.open("ab")
        cmd = [sys.executable, "-X", "utf8", "-B", "-m", "app.core.worker"]
        self._proc = subprocess.Popen(
            cmd,
            cwd=str(BACKEND_DIR),
            env=_subprocess_env("worker"),
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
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

    def stop(self) -> None:
        if self._proc is not None:
            if self._proc.poll() is None:
                self._terminate_proc(self._proc)
            self._proc = None
        if self._log_file is not None:
            self._log_file.close()
            self._log_file = None

    def close(self) -> None:
        self.stop()
        self._log_dir.cleanup()


class _PostCommitDropProxy:
    """Real localhost TCP proxy forwarding one HTTP request, confirming upstream 202, then dropping."""

    def __init__(self, target_host: str, target_port: int) -> None:
        self.target_host = target_host
        self.target_port = target_port
        self.listen_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listen_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listen_sock.bind(("127.0.0.1", 0))
        self.listen_sock.listen(1)
        self.port = int(self.listen_sock.getsockname()[1])
        self.upstream_status_line = ""
        self.upstream_response_bytes = b""
        self.dropped = threading.Event()
        self._thread = threading.Thread(target=self._serve_once, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> None:
        self._thread.start()

    def _serve_once(self) -> None:
        try:
            client_sock, _ = self.listen_sock.accept()
            with client_sock:
                client_sock.settimeout(10.0)
                request_data = bytearray()
                header_end = -1
                content_length = 0
                while True:
                    chunk = client_sock.recv(4096)
                    if not chunk:
                        break
                    request_data.extend(chunk)
                    if header_end == -1:
                        idx = request_data.find(b"\r\n\r\n")
                        if idx != -1:
                            header_end = idx + 4
                            headers_text = request_data[:idx].decode("latin1")
                            for line in headers_text.split("\r\n")[1:]:
                                if line.lower().startswith("content-length:"):
                                    content_length = int(line.split(":", 1)[1].strip())
                    if header_end != -1 and len(request_data) >= header_end + content_length:
                        break

                with socket.create_connection((self.target_host, self.target_port), timeout=10.0) as upstream:
                    upstream.settimeout(10.0)
                    upstream.sendall(bytes(request_data))
                    response_data = bytearray()
                    while True:
                        chunk = upstream.recv(4096)
                        if not chunk:
                            break
                        response_data.extend(chunk)
                        resp_hdr_end = response_data.find(b"\r\n\r\n")
                        if resp_hdr_end != -1:
                            first_line = response_data.split(b"\r\n", 1)[0]
                            self.upstream_status_line = first_line.decode("latin1", errors="replace")
                            hdrs = response_data[:resp_hdr_end].decode("latin1", errors="replace")
                            body_len = 0
                            for line in hdrs.split("\r\n")[1:]:
                                if line.lower().startswith("content-length:"):
                                    body_len = int(line.split(":", 1)[1].strip())
                            if body_len and len(response_data) >= resp_hdr_end + 4 + body_len:
                                break
                    self.upstream_response_bytes = bytes(response_data)

                # Drop the client socket abruptly without forwarding response bytes.
                try:
                    client_sock.setsockopt(
                        socket.SOL_SOCKET,
                        socket.SO_LINGER,
                        b"\x01\x00\x00\x00\x00\x00\x00\x00",
                    )
                except OSError:
                    pass
                self.dropped.set()
        finally:
            self.listen_sock.close()

    def join(self, timeout: float = 15.0) -> None:
        self._thread.join(timeout=timeout)


def _run_cli(args: list[str], *, stdin_text: str | None = None) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-X", "utf8", "-B", "-m", "app.channels.cli", *args]
    result = subprocess.run(
        cmd,
        cwd=str(BACKEND_DIR),
        env=_subprocess_env(),
        input=stdin_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )

    import hashlib

    from tests.runtime import record

    record(
        "W1.4",
        action=[a for a in args if a in {"login", "session", "turn", "get", "create", "cancel"}],
        exit_code=result.returncode,
        stdout_bytes=len(result.stdout.encode()),
        stdout_sha256=hashlib.sha256(result.stdout.encode()).hexdigest(),
    )
    return result


def _cleanup_rows(admin_engine: Engine, *, session_id: str | None, identity_id: str) -> None:
    guard(admin_engine)
    with admin_engine.begin() as conn:
        if session_id:
            conn.execute(
                text(
                    "DELETE FROM public.idempotency_requests "
                    "WHERE turn_id IN (SELECT id FROM public.turns WHERE session_id = :sid)"
                ),
                {"sid": session_id},
            )
            conn.execute(
                text("DELETE FROM public.messages WHERE session_id = :sid"),
                {"sid": session_id},
            )
            conn.execute(
                text(
                    "DELETE FROM public.turn_events "
                    "WHERE turn_id IN (SELECT id FROM public.turns WHERE session_id = :sid)"
                ),
                {"sid": session_id},
            )
            conn.execute(
                text(
                    "DELETE FROM public.turn_step_results "
                    "WHERE turn_id IN (SELECT id FROM public.turns WHERE session_id = :sid)"
                ),
                {"sid": session_id},
            )
            conn.execute(
                text("DELETE FROM public.turns WHERE session_id = :sid"),
                {"sid": session_id},
            )
            conn.execute(text("DELETE FROM public.sessions WHERE id = :sid"), {"sid": session_id})
        conn.execute(
            text("DELETE FROM public.auth_tokens WHERE identity_id = :iid"),
            {"iid": identity_id},
        )


def test_w1_4_cli_e2e_and_disconnect_reconnect(tmp_path: Path) -> None:
    snapshot_payload, expected_sha256 = _load_locked_snapshot()
    expected_primary = next(row for row in snapshot_payload["rows"] if row["id"] == RELEASE_PRIMARY_ID)
    expected_secondary = next(row for row in snapshot_payload["rows"] if row["id"] == RELEASE_DISCONNECT_ID)

    state_file = tmp_path / "cli_session.json"
    assert not state_file.resolve().is_relative_to(REPO_ROOT.resolve())

    admin_engine = create_engine(_get_admin_url(), pool_pre_ping=True, future=True)
    from tests.runtime import run_accounts

    op_a = run_accounts(admin_engine)["operator_a"]
    pw_a = op_a["password"]
    ws_alpha = str(op_a["workspace_id"])
    identity_id = str(op_a["identity_id"])

    server = _UvicornProcess(port=_find_free_port())
    worker = _WorkerProcess()
    session_id: str | None = None
    try:
        server.start()
        worker.start()

        # 1. Login via CLI with password on stdin; verify token and password are never printed.
        login_res = _run_cli(
            [
                "login",
                "--api-url",
                server.base_url,
                "--username",
                "operator_a",
                "--password-stdin",
                "--state-file",
                str(state_file),
                "--json",
            ],
            stdin_text=f"{pw_a}\n",
        )
        assert login_res.returncode == 0, (
            f"login failed:\nstdout={login_res.stdout}\nstderr={login_res.stderr}"
        )
        assert state_file.is_file()
        saved_state = json.loads(state_file.read_text(encoding="utf-8"))
        access_token = str(saved_state["access_token"])
        assert access_token
        assert access_token not in login_res.stdout
        assert access_token not in login_res.stderr
        assert pw_a not in login_res.stdout
        assert pw_a not in login_res.stderr

        # 2. Session create --json.
        sess_res = _run_cli(
            [
                "session",
                "create",
                "--workspace-id",
                ws_alpha,
                "--title",
                snapshot_payload["source"],
                "--state-file",
                str(state_file),
                "--json",
            ]
        )
        assert sess_res.returncode == 0, f"session create failed:\n{sess_res.stdout}\n{sess_res.stderr}"
        session_id = str(json.loads(sess_res.stdout)["id"])

        # 3. Turn create --wait --json with explicit idempotency key and locked release 491347874.
        key_1 = f"cli-e2e-k1-{uuid4()}"
        turn_create_res = _run_cli(
            [
                "turn",
                "create",
                "--workspace-id",
                ws_alpha,
                "--session-id",
                session_id,
                "--release-id",
                str(RELEASE_PRIMARY_ID),
                "--prompt",
                expected_primary["html_url"],
                "--idempotency-key",
                key_1,
                "--wait",
                "--wait-timeout",
                "25.0",
                "--state-file",
                str(state_file),
                "--json",
            ]
        )
        assert turn_create_res.returncode == 0, (
            f"turn create --wait failed:\n{turn_create_res.stdout}\n{turn_create_res.stderr}"
        )
        turn_created = json.loads(turn_create_res.stdout)
        turn_id_1 = str(turn_created["turn_id"])
        assert turn_created["status"] == "completed"
        assert turn_created["ai_used"] is False
        assert turn_created["snapshot_sha256"] == expected_sha256

        # 4. Turn get --json: byte-for-value match against locked snapshot.
        turn_get_json_res = _run_cli(
            [
                "turn",
                "get",
                "--workspace-id",
                ws_alpha,
                "--turn-id",
                turn_id_1,
                "--state-file",
                str(state_file),
                "--json",
            ]
        )
        assert turn_get_json_res.returncode == 0, (
            f"turn get --json failed:\n{turn_get_json_res.stdout}\n{turn_get_json_res.stderr}"
        )
        turn_data = json.loads(turn_get_json_res.stdout)
        assert turn_data["status"] == "completed"
        assert turn_data["result_json"]["release"] == expected_primary
        assert turn_data["snapshot_sha256"] == expected_sha256
        assert turn_data["ai_used"] is False
        assert isinstance(turn_data["revision"], int)
        assert turn_data["revision"] >= 4
        assert turn_data["cancel_requested"] is False

        # 5. Turn get (text mode): must show exact metadata, revision, cancel_requested, and notice.
        turn_get_txt_res = _run_cli(
            [
                "turn",
                "get",
                "--workspace-id",
                ws_alpha,
                "--turn-id",
                turn_id_1,
                "--state-file",
                str(state_file),
            ]
        )
        assert turn_get_txt_res.returncode == 0, (
            f"turn get text failed:\n{turn_get_txt_res.stdout}\n{turn_get_txt_res.stderr}"
        )
        txt = turn_get_txt_res.stdout
        assert PUBLIC_SOURCE_NOTICE in txt
        assert f"revision: {turn_data['revision']}" in txt
        assert "cancel_requested: False" in txt
        assert f"id: {expected_primary['id']}" in txt
        assert f"tag_name: {expected_primary['tag_name']}" in txt
        assert f"published_at: {expected_primary['published_at']}" in txt
        assert f"html_url: {expected_primary['html_url']}" in txt
        assert f"snapshot_sha256: {expected_sha256}" in txt

        # 5b. Turn cancel on completed turn must fail closed with exit code 2 (TURN_ALREADY_FINALIZED).
        cancel_final_res = _run_cli(
            [
                "turn",
                "cancel",
                "--workspace-id",
                ws_alpha,
                "--turn-id",
                turn_id_1,
                "--state-file",
                str(state_file),
            ]
        )
        assert cancel_final_res.returncode == 2, (
            f"expected exit 2 on finalized cancel, got {cancel_final_res.returncode}: "
            f"{cancel_final_res.stdout}\n{cancel_final_res.stderr}"
        )
        assert "TURN_ALREADY_FINALIZED" in cancel_final_res.stderr

        # 6. Restart real uvicorn and verify persistence via CLI turn get.
        server.stop()

        # Negative branch while API is stopped: turn create & turn get fail cleanly with no fabrication.
        key_2 = f"cli-e2e-k2-{uuid4()}"
        disc_create = _run_cli(
            [
                "turn",
                "create",
                "--workspace-id",
                ws_alpha,
                "--session-id",
                session_id,
                "--release-id",
                str(RELEASE_DISCONNECT_ID),
                "--prompt",
                expected_secondary["html_url"],
                "--idempotency-key",
                key_2,
                "--timeout",
                "2.0",
                "--state-file",
                str(state_file),
            ]
        )
        assert disc_create.returncode != 0
        assert f"idempotency_key={key_2}" in disc_create.stderr
        combined_disc_create = disc_create.stdout + disc_create.stderr
        assert str(expected_secondary["tag_name"]) not in combined_disc_create
        assert "https://github.com/fastapi/fastapi/releases/tag/" not in combined_disc_create

        disc_get = _run_cli(
            [
                "turn",
                "get",
                "--workspace-id",
                ws_alpha,
                "--turn-id",
                turn_id_1,
                "--timeout",
                "2.0",
                "--state-file",
                str(state_file),
            ]
        )
        assert disc_get.returncode != 0
        combined_disc_get = disc_get.stdout + disc_get.stderr
        assert str(expected_primary["tag_name"]) not in combined_disc_get
        assert "https://github.com/fastapi/fastapi/releases/tag/" not in combined_disc_get

        # Reconnect: start API back up.
        server.start()

        # Verify turn_1 still matches exactly after API restart.
        turn_get_after_restart = _run_cli(
            [
                "turn",
                "get",
                "--workspace-id",
                ws_alpha,
                "--turn-id",
                turn_id_1,
                "--state-file",
                str(state_file),
                "--json",
            ]
        )
        assert turn_get_after_restart.returncode == 0
        assert json.loads(turn_get_after_restart.stdout)["result_json"]["release"] == expected_primary

        # Retry turn create with key_2 twice -> creates exactly 1 turn with identical turn_id.
        retry_1 = _run_cli(
            [
                "turn",
                "create",
                "--workspace-id",
                ws_alpha,
                "--session-id",
                session_id,
                "--release-id",
                str(RELEASE_DISCONNECT_ID),
                "--prompt",
                expected_secondary["html_url"],
                "--idempotency-key",
                key_2,
                "--state-file",
                str(state_file),
                "--json",
            ]
        )
        assert retry_1.returncode == 0, f"retry_1 failed:\n{retry_1.stdout}\n{retry_1.stderr}"
        turn_id_2 = str(json.loads(retry_1.stdout)["turn_id"])

        retry_2 = _run_cli(
            [
                "turn",
                "create",
                "--workspace-id",
                ws_alpha,
                "--session-id",
                session_id,
                "--release-id",
                str(RELEASE_DISCONNECT_ID),
                "--prompt",
                expected_secondary["html_url"],
                "--idempotency-key",
                key_2,
                "--state-file",
                str(state_file),
                "--json",
            ]
        )
        assert retry_2.returncode == 0, f"retry_2 failed:\n{retry_2.stdout}\n{retry_2.stderr}"
        assert str(json.loads(retry_2.stdout)["turn_id"]) == turn_id_2

        # Independent DB count check: exactly 2 turns total, 1 for key_2, 2 messages total.
        with admin_engine.connect() as conn:
            turn_count = int(
                conn.execute(
                    text("SELECT count(*) FROM public.turns WHERE session_id = :sid"),
                    {"sid": session_id},
                ).scalar_one()
            )
            key_2_count = int(
                conn.execute(
                    text(
                        "SELECT count(*) FROM public.idempotency_requests "
                        "WHERE workspace_id = :wid AND idempotency_key = :key"
                    ),
                    {"wid": ws_alpha, "key": key_2},
                ).scalar_one()
            )
            msg_count = int(
                conn.execute(
                    text("SELECT count(*) FROM public.messages WHERE session_id = :sid"),
                    {"sid": session_id},
                ).scalar_one()
            )
        assert turn_count == 2
        assert key_2_count == 1
        assert msg_count == 2

        # 7. Real POST-COMMIT disconnect: CLI sends POST through a local TCP proxy that waits
        # until uvicorn returns full HTTP 202 (DB committed), then drops the socket before CLI reads it.
        proxy_state_file = tmp_path / "cli_proxy_session.json"
        proxy = _PostCommitDropProxy("127.0.0.1", server.port)
        proxy.start()
        proxy_state_data = dict(saved_state)
        proxy_state_data["api_url"] = proxy.base_url
        proxy_state_file.write_text(json.dumps(proxy_state_data), encoding="utf-8")

        key_3 = f"cli-e2e-k3-postcommit-{uuid4()}"
        post_commit_prompt = expected_primary["html_url"]
        drop_res = _run_cli(
            [
                "turn",
                "create",
                "--workspace-id",
                ws_alpha,
                "--session-id",
                session_id,
                "--release-id",
                str(RELEASE_PRIMARY_ID),
                "--prompt",
                post_commit_prompt,
                "--idempotency-key",
                key_3,
                "--timeout",
                "5.0",
                "--state-file",
                str(proxy_state_file),
            ]
        )
        proxy.join(timeout=15.0)
        assert proxy.dropped.is_set(), "TCP proxy did not drop connection after upstream response"
        assert " 202 " in proxy.upstream_status_line, (
            f"Expected upstream 202 before drop, got: {proxy.upstream_status_line!r}"
        )
        assert drop_res.returncode != 0
        assert f"idempotency_key={key_3}" in drop_res.stderr
        assert str(expected_primary["tag_name"]) not in drop_res.stdout + drop_res.stderr

        # Parse committed turn_id directly from upstream 202 response bytes (oracle).
        raw_hdr_end = proxy.upstream_response_bytes.find(b"\r\n\r\n")
        committed_body = json.loads(proxy.upstream_response_bytes[raw_hdr_end + 4 :].decode("utf-8"))
        committed_turn_id = str(committed_body["turn_id"])

        # Reconnect directly to uvicorn using the exact same idempotency key.
        reconnect_res = _run_cli(
            [
                "turn",
                "create",
                "--workspace-id",
                ws_alpha,
                "--session-id",
                session_id,
                "--release-id",
                str(RELEASE_PRIMARY_ID),
                "--prompt",
                post_commit_prompt,
                "--idempotency-key",
                key_3,
                "--state-file",
                str(state_file),
                "--json",
            ]
        )
        assert reconnect_res.returncode == 0, (
            f"reconnect after post-commit drop failed:\n{reconnect_res.stdout}\n{reconnect_res.stderr}"
        )
        assert str(json.loads(reconnect_res.stdout)["turn_id"]) == committed_turn_id

        with admin_engine.connect() as conn:
            turn_count_final = int(
                conn.execute(
                    text("SELECT count(*) FROM public.turns WHERE session_id = :sid"),
                    {"sid": session_id},
                ).scalar_one()
            )
            key_3_count = int(
                conn.execute(
                    text(
                        "SELECT count(*) FROM public.idempotency_requests "
                        "WHERE workspace_id = :wid AND idempotency_key = :key"
                    ),
                    {"wid": ws_alpha, "key": key_3},
                ).scalar_one()
            )
            msg_count_final = int(
                conn.execute(
                    text("SELECT count(*) FROM public.messages WHERE session_id = :sid"),
                    {"sid": session_id},
                ).scalar_one()
            )
        assert turn_count_final == 3
        assert key_3_count == 1
        assert msg_count_final == 3
    finally:
        worker.close()
        server.close()
        _cleanup_rows(admin_engine, session_id=session_id, identity_id=identity_id)
        admin_engine.dispose()
