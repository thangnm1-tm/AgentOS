"""AgentOS 2.1 Typer CLI channel (W1.4)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, NoReturn
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
import typer

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_TIMEOUT_SECONDS = 15.0
PUBLIC_SOURCE_NOTICE = "Truy vấn trực tiếp từ nguồn công khai (chưa dùng AI)"
STATE_DIR_NAME_WINDOWS = "AgentOS"
STATE_FILENAME = "cli_session.json"
MAX_ERROR_DETAIL_LEN = 500

app = typer.Typer(
    name="agentos",
    no_args_is_help=True,
    help="AgentOS 2.1 command-line client.",
)
session_app = typer.Typer(
    name="session",
    no_args_is_help=True,
    help="Create and inspect workspace sessions.",
)
turn_app = typer.Typer(
    name="turn",
    no_args_is_help=True,
    help="Create, inspect, and cancel workspace turns.",
)
app.add_typer(session_app, name="session")
app.add_typer(turn_app, name="turn")


@dataclass(frozen=True)
class CliSession:
    """Persisted authenticated CLI session state (stored outside the repository)."""

    api_url: str
    access_token: str
    identity_id: str
    expires_at: str


def default_state_file() -> Path:
    """Return the default OS-specific session state file path outside the repository."""
    if os.name == "nt":
        base_dir = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base_dir / STATE_DIR_NAME_WINDOWS / STATE_FILENAME
    return Path.home() / ".config" / "agentos" / STATE_FILENAME


def _fail(message: str, *, code: int = 2) -> NoReturn:
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(code=code)


def _sanitize_text(text: str, secrets: tuple[str, ...] = ()) -> str:
    sanitized = text
    for secret in secrets:
        if secret:
            sanitized = sanitized.replace(secret, "[REDACTED]")
    return sanitized


def _sanitize_json_value(value: Any, secrets: tuple[str, ...] = ()) -> Any:
    if isinstance(value, str):
        return _sanitize_text(value, secrets)
    if isinstance(value, list):
        return [_sanitize_json_value(item, secrets) for item in value]
    if isinstance(value, Mapping):
        sanitized_map: dict[str, Any] = {}
        for key, item in value.items():
            key_str = str(key)
            if key_str.lower() in {"access_token", "password", "authorization"}:
                sanitized_map[key_str] = "[REDACTED]"
            else:
                sanitized_map[key_str] = _sanitize_json_value(item, secrets)
        return sanitized_map
    return value


def _print_json(payload: Any, secrets: tuple[str, ...] = ()) -> None:
    sanitized = _sanitize_json_value(payload, secrets)
    typer.echo(json.dumps(sanitized, ensure_ascii=False, indent=2))


def _resolve_state_file(state_file: Path | None) -> Path:
    raw = state_file if state_file is not None else default_state_file()
    target = raw.expanduser().resolve()
    repo_root = REPO_ROOT.resolve()
    if target.is_relative_to(repo_root):
        _fail("Refusing to store or read CLI session state inside the repository root.")
    return target


def _normalize_api_url(api_url: str) -> str:
    cleaned = api_url.strip().rstrip("/")
    parsed = urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        _fail("Invalid --api-url: must be an http:// or https:// URL.")
    if parsed.username is not None or parsed.password is not None:
        _fail("Invalid --api-url: credentials must not be embedded in the URL.")
    if parsed.query or parsed.fragment:
        _fail("Invalid --api-url: query strings and fragments are not allowed.")
    return cleaned


def _parse_uuid(value: str, field_name: str) -> str:
    try:
        return str(UUID(value.strip()))
    except ValueError:
        _fail(f"Invalid {field_name}: expected a valid UUID.")


def _restrict_file_permissions(path: Path) -> None:
    if os.name != "nt":
        os.chmod(path, 0o600)
        return

    username = os.environ.get("USERNAME", "").strip()
    if not username:
        return
    domain = os.environ.get("USERDOMAIN", "").strip()
    principal = f"{domain}\\{username}" if domain else username
    try:
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{principal}:(F)"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        # Best-effort ACL tightening on Windows; never fail session save in restricted temp dirs.
        pass


def _save_session(path: Path, session: CliSession) -> None:
    parent = path.parent
    parent_existed = parent.exists()
    parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt" and not parent_existed:
        try:
            os.chmod(parent, 0o700)
        except OSError:
            pass

    payload = {
        "api_url": session.api_url,
        "access_token": session.access_token,
        "identity_id": session.identity_id,
        "expires_at": session.expires_at,
    }
    encoded = json.dumps(payload, indent=2).encode("utf-8")

    fd, tmp_name = tempfile.mkstemp(prefix=".cli_session.", suffix=".tmp", dir=parent)
    tmp_path = Path(tmp_name)
    try:
        if os.name != "nt":
            os.chmod(tmp_path, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    _restrict_file_permissions(path)


def _load_session(path: Path) -> CliSession:
    if not path.is_file():
        _fail(f"Session state file not found: {path}. Run `agentos login` first.")

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        _fail(f"Unable to read valid JSON session state from: {path}. Run `agentos login` again.")

    if not isinstance(raw, dict):
        _fail(f"Invalid session state format in: {path}. Run `agentos login` again.")

    fields: dict[str, str] = {}
    for key in ("api_url", "access_token", "identity_id", "expires_at"):
        value = raw.get(key)
        if not isinstance(value, str) or not value.strip():
            _fail(f"Session state missing required field '{key}'. Run `agentos login` again.")
        fields[key] = value.strip()

    normalized_url = _normalize_api_url(fields["api_url"])
    return CliSession(
        api_url=normalized_url,
        access_token=fields["access_token"],
        identity_id=fields["identity_id"],
        expires_at=fields["expires_at"],
    )


def _read_password(password_stdin: bool) -> str:
    if password_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
        if not password:
            _fail("No password received on stdin.")
        return password

    env_password = os.environ.get("AGENTOS_PASSWORD")
    if env_password:
        return env_password

    return str(typer.prompt("Password", hide_input=True))


def _build_headers(
    *,
    access_token: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, str]:
    headers = {"Accept": "application/json"}
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def _format_detail(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if isinstance(item, Mapping) and "msg" in item:
                parts.append(str(item["msg"]))
            else:
                parts.append(str(item))
        return "; ".join(parts)
    if isinstance(value, Mapping):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _extract_error_summary(response: httpx.Response, secrets: tuple[str, ...]) -> str:
    try:
        body = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"

    if not isinstance(body, Mapping):
        return f"HTTP {response.status_code}"

    parts: list[str] = []
    error_code = body.get("error_code")
    if error_code is not None and str(error_code).strip():
        parts.append(f"error_code={error_code}")

    detail = body.get("detail")
    if detail is None:
        detail = body.get("message")
    if detail is not None:
        detail_text = _format_detail(detail).strip()
        if detail_text:
            parts.append(f"detail={detail_text}")

    if not parts:
        return f"HTTP {response.status_code}"

    combined = _sanitize_text(f"HTTP {response.status_code} ({', '.join(parts)})", secrets)
    if len(combined) > MAX_ERROR_DETAIL_LEN:
        return combined[: MAX_ERROR_DETAIL_LEN - 3] + "..."
    return combined


def _request_json(
    method: str,
    url: str,
    *,
    expected_statuses: tuple[int, ...],
    timeout: float,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
    secrets: tuple[str, ...] = (),
) -> tuple[int, dict[str, Any]]:
    key_suffix = (
        f" idempotency_key={idempotency_key} (retry safely with --idempotency-key {idempotency_key})"
        if idempotency_key
        else ""
    )

    try:
        with httpx.Client(timeout=timeout, follow_redirects=False) as client:
            response = client.request(
                method,
                url,
                headers=headers,
                json=json_body,
            )
    except httpx.TimeoutException as exc:
        detail = _sanitize_text(str(exc), secrets) or "request timed out"
        _fail(f"Request timed out ({detail}).{key_suffix}")
    except httpx.RequestError as exc:
        detail = _sanitize_text(str(exc), secrets) or "connection failed"
        _fail(f"API unreachable or disconnected ({detail}).{key_suffix}")

    if response.status_code not in expected_statuses:
        summary = _extract_error_summary(response, secrets)
        if idempotency_key:
            _fail(f"API request failed: {summary} idempotency_key={idempotency_key}")
        _fail(f"API request failed: {summary}")

    try:
        data = response.json()
    except ValueError:
        _fail(f"API returned invalid JSON (HTTP {response.status_code}).{key_suffix}")

    if not isinstance(data, dict):
        _fail(
            f"API returned unexpected JSON type (expected object, HTTP {response.status_code}).{key_suffix}"
        )

    return response.status_code, data


def _display_value(value: Any) -> str:
    if value is None or value == "":
        return "N/A"
    return str(value)


def _display_notice(data: Mapping[str, Any]) -> str:
    notice = data.get("notice")
    if isinstance(notice, str) and notice.strip():
        cleaned = notice.strip()
        if PUBLIC_SOURCE_NOTICE in cleaned:
            return cleaned
        return f"{PUBLIC_SOURCE_NOTICE} | {cleaned}"
    return PUBLIC_SOURCE_NOTICE


StateFileOption = Annotated[
    Path | None,
    typer.Option(
        "--state-file",
        help="Path to CLI session state JSON (must be outside repository root).",
    ),
]
TimeoutOption = Annotated[
    float,
    typer.Option(
        "--timeout",
        min=0.1,
        help="HTTP request timeout in seconds.",
    ),
]
JsonOption = Annotated[
    bool,
    typer.Option("--json", help="Print sanitized JSON output."),
]


@app.command("login")
def login(
    api_url: Annotated[str, typer.Option("--api-url", help="AgentOS API base URL (http/https).")],
    username: Annotated[str, typer.Option("--username", help="Operator username.")],
    password_stdin: Annotated[
        bool,
        typer.Option(
            "--password-stdin",
            help="Read password from stdin (overrides AGENTOS_PASSWORD and prompt).",
        ),
    ] = False,
    timeout: TimeoutOption = DEFAULT_TIMEOUT_SECONDS,
    state_file: StateFileOption = None,
    as_json: JsonOption = False,
) -> None:
    """Authenticate against AgentOS API and persist session state outside the repo."""
    normalized_url = _normalize_api_url(api_url)
    target_state = _resolve_state_file(state_file)
    clean_username = username.strip()
    if not clean_username:
        _fail("--username must not be empty.")

    password = _read_password(password_stdin)
    _, data = _request_json(
        "POST",
        f"{normalized_url}/api/v1/auth/login",
        expected_statuses=(200,),
        timeout=timeout,
        headers=_build_headers(),
        json_body={"username": clean_username, "password": password},
        secrets=(password,),
    )

    access_token = data.get("access_token")
    identity_id = data.get("identity_id")
    expires_at = data.get("expires_at")
    if not isinstance(access_token, str) or not access_token.strip():
        _fail("Login response missing required field 'access_token'.")
    if not isinstance(identity_id, str) or not identity_id.strip():
        _fail("Login response missing required field 'identity_id'.")
    if not isinstance(expires_at, str) or not expires_at.strip():
        _fail("Login response missing required field 'expires_at'.")

    session = CliSession(
        api_url=normalized_url,
        access_token=access_token.strip(),
        identity_id=identity_id.strip(),
        expires_at=expires_at.strip(),
    )
    try:
        _save_session(target_state, session)
    except OSError as exc:
        safe_err = _sanitize_text(str(exc), (password, session.access_token))
        _fail(f"Failed to save session state file: {safe_err}")

    summary = {
        "api_url": session.api_url,
        "identity_id": session.identity_id,
        "expires_at": session.expires_at,
        "state_file": str(target_state),
    }
    if as_json:
        _print_json(summary, secrets=(password, session.access_token))
        return

    typer.echo(f"api_url: {summary['api_url']}")
    typer.echo(f"identity_id: {summary['identity_id']}")
    typer.echo(f"expires_at: {summary['expires_at']}")
    typer.echo(f"state_file: {summary['state_file']}")


@session_app.command("create")
def session_create(
    workspace_id: Annotated[str, typer.Option("--workspace-id", help="Workspace UUID.")],
    title: Annotated[str, typer.Option("--title", help="Session title.")],
    timeout: TimeoutOption = DEFAULT_TIMEOUT_SECONDS,
    state_file: StateFileOption = None,
    as_json: JsonOption = False,
) -> None:
    """Create a new session in the given workspace."""
    wid = _parse_uuid(workspace_id, "--workspace-id")
    clean_title = title.strip()
    if not clean_title:
        _fail("--title must not be empty.")

    target_state = _resolve_state_file(state_file)
    session = _load_session(target_state)
    secrets = (session.access_token,)

    _, data = _request_json(
        "POST",
        f"{session.api_url}/api/v1/workspaces/{wid}/sessions",
        expected_statuses=(201,),
        timeout=timeout,
        headers=_build_headers(access_token=session.access_token),
        json_body={"title": clean_title},
        secrets=secrets,
    )

    if as_json:
        _print_json(data, secrets=secrets)
        return

    session_id = data.get("id") or data.get("session_id")
    typer.echo(f"session_id: {_sanitize_text(_display_value(session_id), secrets)}")
    typer.echo(f"workspace_id: {_sanitize_text(_display_value(data.get('workspace_id') or wid), secrets)}")
    typer.echo(f"title: {_sanitize_text(_display_value(data.get('title')), secrets)}")
    typer.echo(f"created_at: {_sanitize_text(_display_value(data.get('created_at')), secrets)}")


@session_app.command("get")
def session_get(
    workspace_id: Annotated[str, typer.Option("--workspace-id", help="Workspace UUID.")],
    session_id: Annotated[str, typer.Option("--session-id", help="Session UUID.")],
    timeout: TimeoutOption = DEFAULT_TIMEOUT_SECONDS,
    state_file: StateFileOption = None,
    as_json: JsonOption = False,
) -> None:
    """Fetch a session along with its turns and messages."""
    wid = _parse_uuid(workspace_id, "--workspace-id")
    sid = _parse_uuid(session_id, "--session-id")
    target_state = _resolve_state_file(state_file)
    session = _load_session(target_state)
    secrets = (session.access_token,)

    _, data = _request_json(
        "GET",
        f"{session.api_url}/api/v1/workspaces/{wid}/sessions/{sid}",
        expected_statuses=(200,),
        timeout=timeout,
        headers=_build_headers(access_token=session.access_token),
        secrets=secrets,
    )

    if as_json:
        _print_json(data, secrets=secrets)
        return

    resolved_sid = data.get("id") or data.get("session_id") or sid
    typer.echo(f"session_id: {_sanitize_text(_display_value(resolved_sid), secrets)}")
    typer.echo(f"workspace_id: {_sanitize_text(_display_value(data.get('workspace_id') or wid), secrets)}")
    typer.echo(f"title: {_sanitize_text(_display_value(data.get('title')), secrets)}")
    typer.echo(f"created_at: {_sanitize_text(_display_value(data.get('created_at')), secrets)}")
    typer.echo(f"updated_at: {_sanitize_text(_display_value(data.get('updated_at')), secrets)}")

    raw_turns = data.get("turns")
    turns: list[Any] = raw_turns if isinstance(raw_turns, list) else []
    typer.echo(f"turns ({len(turns)}):")
    for turn in turns:
        if not isinstance(turn, Mapping):
            continue
        turn_id = turn.get("turn_id") or turn.get("id")
        line = (
            f"  - turn_id={_display_value(turn_id)} "
            f"status={_display_value(turn.get('status'))} "
            f"mode={_display_value(turn.get('mode'))} "
            f"source_release_id={_display_value(turn.get('source_release_id'))} "
            f"snapshot_sha256={_display_value(turn.get('snapshot_sha256'))}"
        )
        typer.echo(_sanitize_text(line, secrets))

    raw_messages = data.get("messages")
    messages: list[Any] = raw_messages if isinstance(raw_messages, list) else []
    typer.echo(f"messages ({len(messages)}):")
    for msg in messages:
        if not isinstance(msg, Mapping):
            continue
        role = _display_value(msg.get("role"))
        content = _display_value(msg.get("content"))
        typer.echo(_sanitize_text(f"  - [{role}] {content}", secrets))


@turn_app.command("create")
def turn_create(
    workspace_id: Annotated[str, typer.Option("--workspace-id", help="Workspace UUID.")],
    session_id: Annotated[str, typer.Option("--session-id", help="Session UUID.")],
    release_id: Annotated[int, typer.Option("--release-id", min=1, help="GitHub release ID to query.")],
    prompt: Annotated[str, typer.Option("--prompt", help="Turn prompt text.")],
    idempotency_key: Annotated[
        str | None,
        typer.Option(
            "--idempotency-key",
            help="Optional Idempotency-Key header (auto-generated UUIDv4 if omitted).",
        ),
    ] = None,
    wait: Annotated[
        bool,
        typer.Option(
            "--wait",
            help="Poll turn status until it leaves queued/running or --wait-timeout expires.",
        ),
    ] = False,
    wait_timeout: Annotated[
        float,
        typer.Option(
            "--wait-timeout",
            min=0.1,
            help="Maximum seconds to wait for turn completion when --wait is set.",
        ),
    ] = 30.0,
    timeout: TimeoutOption = DEFAULT_TIMEOUT_SECONDS,
    state_file: StateFileOption = None,
    as_json: JsonOption = False,
) -> None:
    """Submit a turn to a session with an idempotency key."""
    wid = _parse_uuid(workspace_id, "--workspace-id")
    sid = _parse_uuid(session_id, "--session-id")
    clean_prompt = prompt.strip()
    if not clean_prompt:
        _fail("--prompt must not be empty.")

    if idempotency_key is None:
        key = str(uuid4())
    else:
        key = idempotency_key.strip()
        if not key:
            _fail("--idempotency-key must not be empty.")

    target_state = _resolve_state_file(state_file)
    session = _load_session(target_state)
    secrets = (session.access_token,)

    _, data = _request_json(
        "POST",
        f"{session.api_url}/api/v1/workspaces/{wid}/sessions/{sid}/turns",
        expected_statuses=(202,),
        timeout=timeout,
        headers=_build_headers(access_token=session.access_token, idempotency_key=key),
        json_body={"prompt": clean_prompt, "release_id": release_id},
        idempotency_key=key,
        secrets=secrets,
    )

    resolved_turn_id = data.get("turn_id") or data.get("id")
    resolved_key = data.get("idempotency_key") or key
    output_data: dict[str, Any] = dict(data)

    if wait:
        if not isinstance(resolved_turn_id, str) or not resolved_turn_id.strip():
            _fail("Turn create response missing turn_id required for --wait.")
        deadline = time.monotonic() + wait_timeout
        current_status = str(data.get("status") or "")
        while current_status in ("queued", "running"):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _fail(
                    f"Timed out waiting for turn {resolved_turn_id} "
                    f"(last status={current_status}). idempotency_key={resolved_key}"
                )
            time.sleep(min(0.25, remaining))
            _, polled = _request_json(
                "GET",
                f"{session.api_url}/api/v1/workspaces/{wid}/turns/{resolved_turn_id}",
                expected_statuses=(200,),
                timeout=timeout,
                headers=_build_headers(access_token=session.access_token),
                idempotency_key=str(resolved_key),
                secrets=secrets,
            )
            output_data = dict(polled)
            output_data.setdefault("turn_id", resolved_turn_id)
            output_data.setdefault("idempotency_key", resolved_key)
            current_status = str(polled.get("status") or "")

    if as_json:
        _print_json(output_data, secrets=secrets)
        return

    turn_id = output_data.get("turn_id") or output_data.get("id")
    final_key = output_data.get("idempotency_key") or resolved_key
    typer.echo(f"label: {_sanitize_text(_display_notice(output_data), secrets)}")
    typer.echo(f"turn_id: {_sanitize_text(_display_value(turn_id), secrets)}")
    typer.echo(f"idempotency_key: {_sanitize_text(_display_value(final_key), secrets)}")
    typer.echo(f"status: {_sanitize_text(_display_value(output_data.get('status')), secrets)}")
    if "revision" in output_data:
        typer.echo(f"revision: {_sanitize_text(_display_value(output_data.get('revision')), secrets)}")
    typer.echo(f"mode: {_sanitize_text(_display_value(output_data.get('mode')), secrets)}")
    typer.echo(
        f"source_release_id: {_sanitize_text(_display_value(output_data.get('source_release_id')), secrets)}"
    )
    typer.echo(
        f"snapshot_sha256: {_sanitize_text(_display_value(output_data.get('snapshot_sha256')), secrets)}"
    )


@turn_app.command("get")
def turn_get(
    workspace_id: Annotated[str, typer.Option("--workspace-id", help="Workspace UUID.")],
    turn_id: Annotated[str, typer.Option("--turn-id", help="Turn UUID.")],
    timeout: TimeoutOption = DEFAULT_TIMEOUT_SECONDS,
    state_file: StateFileOption = None,
    as_json: JsonOption = False,
) -> None:
    """Fetch a turn and display verified public release metadata."""
    wid = _parse_uuid(workspace_id, "--workspace-id")
    tid = _parse_uuid(turn_id, "--turn-id")
    target_state = _resolve_state_file(state_file)
    session = _load_session(target_state)
    secrets = (session.access_token,)

    _, data = _request_json(
        "GET",
        f"{session.api_url}/api/v1/workspaces/{wid}/turns/{tid}",
        expected_statuses=(200,),
        timeout=timeout,
        headers=_build_headers(access_token=session.access_token),
        secrets=secrets,
    )

    if as_json:
        _print_json(data, secrets=secrets)
        return

    raw_result = data.get("result_json")
    result_json: Mapping[str, Any] = raw_result if isinstance(raw_result, Mapping) else {}
    raw_release = result_json.get("release")
    release: Mapping[str, Any] = raw_release if isinstance(raw_release, Mapping) else {}

    resolved_turn_id = data.get("turn_id") or data.get("id") or tid
    resolved_release_id = release.get("id")
    if resolved_release_id is None:
        resolved_release_id = data.get("source_release_id")
    snapshot_sha256 = data.get("snapshot_sha256") or result_json.get("snapshot_sha256")
    notice_source = result_json if result_json.get("notice") else data

    typer.echo(f"label: {_sanitize_text(_display_notice(notice_source), secrets)}")
    typer.echo(f"turn_id: {_sanitize_text(_display_value(resolved_turn_id), secrets)}")
    typer.echo(f"status: {_sanitize_text(_display_value(data.get('status')), secrets)}")
    typer.echo(f"revision: {_sanitize_text(_display_value(data.get('revision')), secrets)}")
    typer.echo(f"cancel_requested: {_sanitize_text(_display_value(data.get('cancel_requested')), secrets)}")
    typer.echo(f"mode: {_sanitize_text(_display_value(data.get('mode')), secrets)}")
    typer.echo(f"id: {_sanitize_text(_display_value(resolved_release_id), secrets)}")
    typer.echo(f"tag_name: {_sanitize_text(_display_value(release.get('tag_name')), secrets)}")
    typer.echo(f"published_at: {_sanitize_text(_display_value(release.get('published_at')), secrets)}")
    typer.echo(f"html_url: {_sanitize_text(_display_value(release.get('html_url')), secrets)}")
    typer.echo(f"snapshot_sha256: {_sanitize_text(_display_value(snapshot_sha256), secrets)}")


@turn_app.command("cancel")
def turn_cancel(
    workspace_id: Annotated[str, typer.Option("--workspace-id", help="Workspace UUID.")],
    turn_id: Annotated[str, typer.Option("--turn-id", help="Turn UUID.")],
    timeout: TimeoutOption = DEFAULT_TIMEOUT_SECONDS,
    state_file: StateFileOption = None,
    as_json: JsonOption = False,
) -> None:
    """Cancel a queued turn or request cooperative cancellation on a running turn."""
    wid = _parse_uuid(workspace_id, "--workspace-id")
    tid = _parse_uuid(turn_id, "--turn-id")
    target_state = _resolve_state_file(state_file)
    session = _load_session(target_state)
    secrets = (session.access_token,)

    _, data = _request_json(
        "POST",
        f"{session.api_url}/api/v1/workspaces/{wid}/turns/{tid}/cancel",
        expected_statuses=(200, 202),
        timeout=timeout,
        headers=_build_headers(access_token=session.access_token),
        secrets=secrets,
    )

    if as_json:
        _print_json(data, secrets=secrets)
        return

    resolved_turn_id = data.get("turn_id") or data.get("id") or tid
    typer.echo(f"turn_id: {_sanitize_text(_display_value(resolved_turn_id), secrets)}")
    typer.echo(f"workspace_id: {_sanitize_text(_display_value(data.get('workspace_id') or wid), secrets)}")
    typer.echo(f"status: {_sanitize_text(_display_value(data.get('status')), secrets)}")
    typer.echo(f"revision: {_sanitize_text(_display_value(data.get('revision')), secrets)}")
    typer.echo(f"lease_epoch: {_sanitize_text(_display_value(data.get('lease_epoch')), secrets)}")
    typer.echo(f"cancel_requested: {_sanitize_text(_display_value(data.get('cancel_requested')), secrets)}")
    typer.echo(
        f"cancel_requested_at: {_sanitize_text(_display_value(data.get('cancel_requested_at')), secrets)}"
    )
    typer.echo(f"last_event_seq: {_sanitize_text(_display_value(data.get('last_event_seq')), secrets)}")


if __name__ == "__main__":
    app()
