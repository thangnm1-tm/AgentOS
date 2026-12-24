"""W3 clean-copy local verification pipeline and evidence collector (GĐ1 + GĐ2 + GĐ3).

Runs:
- Locked source & Olist presence gates (without reading/printing raw review text or order IDs)
- Negative missing-source gate check against an isolated copy missing the snapshot
- tools/check.py and tools/releases.py check
- ruff format --check, ruff check, and mypy app/
- Dedicated isolated 4-service Docker Compose stack (postgres, migrate, api, worker)
  with fresh ephemeral passwords (redacted from all logs)
- Non-root UID 10001 and /app/var/artifacts writeability checks on Compose api
- Empty-DB Alembic roundtrip (0001+0002+0003+0004: upgrade head -> downgrade base -> upgrade head),
  verifying 13 tables, 8 FORCE RLS tables, policy role scoping, and immutable W3 grants
- Full pytest suite (unit + integration GĐ1/GĐ2/GĐ3 + E2E CLI) with Compose worker paused
- Snapshot integrity re-check after run
- Secret-leak scan across all generated evidence JSON files

Always executes locally and labels runs as ``local_execution`` (never remote CI)
with ``review_status: "REVIEW"``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlsplit

SNAPSHOT_REL = Path("data/public/fastapi-releases.json")
PLAN_REL = Path("docs/plan.json")
COMPOSE_REL = Path("compose.yaml")
D02_REL = Path("docs/D02.md")
TRUNCATION_MARKER = "\n...[TRUNCATED]"

OLIST_REQUIRED_FILES = (
    "metadata.json",
    "references.json",
    "brazilian-ecommerce.zip",
)

EXCLUDED_DIR_NAMES = frozenset(
    {
        ".git",
        ".venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "node_modules",
        "private",
        "evidence",
        "artifacts",
        "outputs",
        "backups",
        "secrets",
    }
)
EXCLUDED_REL_PREFIXES = (
    Path("pilot/data"),
    Path("pilot/examples"),
)
EXCLUDED_REL_FILES = frozenset(
    {
        Path("pilot/answers.json"),
        Path("pilot/test_reconcile.py"),
        Path("AgentOS-Eval-Pack.json"),
        Path("AgentOS-2.0.zip"),
    }
)
EXCLUDED_SUFFIXES = frozenset(
    {".pyc", ".pyo", ".pyd", ".log", ".dump", ".bak", ".key", ".pem", ".pfx", ".sqlite", ".db", ".xlsx"}
)

RUFF_TARGETS = (
    "backend/app",
    "backend/alembic",
    "backend/tests",
    "tests/e2e",
    "tools/w3_pipeline.py",
    "tools/w2_pipeline.py",
)
PYTEST_TARGETS = (
    "backend/tests/unit",
    "backend/tests/integration",
    "tests/e2e",
)

SECRET_REDACTION_PATTERNS = (re.compile(r"postgresql(?:\+\w+)?://[^\s\"']+", re.IGNORECASE),)


def utc_now() -> datetime:
    return datetime.now(UTC)


def iso_utc(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def stamp_utc(dt: datetime) -> str:
    return dt.strftime("%Y%m%dT%H%M%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def repo_root_from_script() -> Path:
    return Path(__file__).resolve().parents[1]


def venv_python(repo_root: Path) -> Path:
    candidates = [
        repo_root / "backend" / ".venv" / "Scripts" / "python.exe",
        repo_root / "backend" / ".venv" / "bin" / "python",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    raise RuntimeError("Could not locate backend/.venv Python interpreter.")


def resolve_olist_source_dir() -> Path:
    raw = os.environ.get("AGENTOS_OLIST_SOURCE_DIR", "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return (base / "AgentOS" / "sources" / "olist-20211001").resolve()
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return (base / "agentos" / "sources" / "olist-20211001").resolve()


def resolve_evidence_dir(repo_root: Path, requested: Path | None) -> Path:
    if requested is not None:
        ev_dir = requested.expanduser().resolve()
    else:
        if os.name == "nt":
            base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        else:
            base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
        ev_dir = (base / "AgentOS" / "evidence" / f"G3-{stamp_utc(utc_now())}").resolve()

    if ev_dir.is_relative_to(repo_root.resolve()):
        raise RuntimeError(f"Evidence directory must be outside repository root: {ev_dir}")
    ev_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    return ev_dir


class SecretRedactor:
    """Dynamically redact ephemeral DB passwords and connection URLs from all logs."""

    def __init__(self) -> None:
        self._literals: set[str] = set()

    def register(self, secret: str) -> None:
        if secret:
            self._literals.add(secret)
            encoded = quote(secret, safe="")
            if encoded:
                self._literals.add(encoded)
            decoded = unquote(secret)
            if decoded:
                self._literals.add(decoded)

    def register_from_env(self, env: dict[str, str]) -> None:
        for key in ("POSTGRES_PASSWORD", "AGENTOS_APP_PASSWORD", "AGENTOS_WORKER_PASSWORD"):
            val = env.get(key, "").strip()
            if val:
                self.register(val)
        for key in (
            "AGENTOS_DATABASE_ADMIN_URL",
            "AGENTOS_DATABASE_APP_URL",
            "AGENTOS_DATABASE_WORKER_URL",
        ):
            raw = env.get(key, "").strip()
            if raw:
                pw = urlsplit(raw).password
                if pw:
                    self.register(pw)

    def sanitize(self, text: str) -> str:
        out = text
        for pattern in SECRET_REDACTION_PATTERNS:
            out = pattern.sub("[REDACTED]", out)
        for literal in sorted(self._literals, key=len, reverse=True):
            if literal:
                out = out.replace(literal, "[REDACTED]")
        return out

    def scan_evidence_dir(self, evidence_dir: Path) -> dict[str, Any]:
        leaked_files: list[str] = []
        scanned = 0
        literals = [lit for lit in self._literals if len(lit) >= 6]
        for json_path in sorted(evidence_dir.glob("*.json")):
            scanned += 1
            content = json_path.read_text(encoding="utf-8", errors="replace")
            if any(lit in content for lit in literals):
                leaked_files.append(json_path.name)
        return {
            "files_scanned": scanned,
            "secret_leak": bool(leaked_files),
            "leaked_files": leaked_files,
        }


def compute_t09_boundary_info(repo_root: Path) -> dict[str, Any]:
    """Compute real UTF-8 multibyte truncation boundary metadata for docs/D02.md."""
    d02_path = repo_root / D02_REL
    if not d02_path.is_file():
        return {"ok": False, "detail": f"Missing {D02_REL.as_posix()}"}
    raw = d02_path.read_bytes()
    marker_len = len(TRUNCATION_MARKER.encode("utf-8"))
    budget_512 = 512 - marker_len
    crosses_at_512 = 0 <= budget_512 < len(raw) and 0x80 <= raw[budget_512] < 0xC0

    chosen_max_bytes: int | None = None
    chosen_budget: int | None = None
    boundary_byte_hex: str | None = None
    for candidate in range(512, len(raw)):
        budget = candidate - marker_len
        if budget >= 0 and 0x80 <= raw[budget] < 0xC0:
            chosen_max_bytes = candidate
            chosen_budget = budget
            boundary_byte_hex = f"0x{raw[budget]:02x}"
            break

    return {
        "ok": chosen_max_bytes is not None,
        "source_file": D02_REL.as_posix(),
        "source_bytes": len(raw),
        "source_sha256": sha256_bytes(raw),
        "marker_bytes": marker_len,
        "threshold_512_budget": budget_512,
        "threshold_512_crosses_multibyte": crosses_at_512,
        "chosen_max_bytes": chosen_max_bytes,
        "chosen_budget_bytes": chosen_budget,
        "boundary_byte_hex": boundary_byte_hex,
    }


def verify_source_gate(target_dir: Path) -> dict[str, Any]:
    plan_path = target_dir / PLAN_REL
    snapshot_path = target_dir / SNAPSHOT_REL

    if not plan_path.is_file():
        return {
            "ok": False,
            "error_code": "MISSING_PLAN",
            "detail": f"Missing required plan metadata file: {PLAN_REL.as_posix()}",
            "snapshot_exists": snapshot_path.is_file(),
        }

    try:
        plan_data = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "error_code": "INVALID_PLAN",
            "detail": f"Failed to parse {PLAN_REL.as_posix()}: {exc}",
            "snapshot_exists": snapshot_path.is_file(),
        }

    expected_sha256 = plan_data.get("public_sha256")
    if (
        not isinstance(expected_sha256, str)
        or len(expected_sha256) != 64
        or not all(ch in "0123456789abcdef" for ch in expected_sha256)
    ):
        return {
            "ok": False,
            "error_code": "INVALID_PLAN_HASH",
            "detail": "docs/plan.json missing valid public_sha256",
            "snapshot_exists": snapshot_path.is_file(),
        }

    if not snapshot_path.is_file():
        return {
            "ok": False,
            "error_code": "MISSING_SOURCE",
            "detail": f"Missing locked public snapshot: {SNAPSHOT_REL.as_posix()}",
            "expected_sha256": expected_sha256,
            "snapshot_exists": False,
        }

    actual_sha256 = sha256_file(snapshot_path)
    if actual_sha256 != expected_sha256:
        return {
            "ok": False,
            "error_code": "SOURCE_HASH_MISMATCH",
            "detail": (
                f"Snapshot SHA-256 mismatch for {SNAPSHOT_REL.as_posix()}: "
                f"actual={actual_sha256} expected={expected_sha256}"
            ),
            "expected_sha256": expected_sha256,
            "actual_sha256": actual_sha256,
            "snapshot_exists": True,
        }

    return {
        "ok": True,
        "error_code": None,
        "expected_sha256": expected_sha256,
        "actual_sha256": actual_sha256,
        "plan_sha256": sha256_file(plan_path),
        "snapshot_exists": True,
    }


def verify_olist_sources(olist_dir: Path) -> dict[str, Any]:
    """Check Olist source file existence and byte sizes without reading review text or order IDs."""
    files_info: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    lock = json.loads((repo_root_from_script() / "verification" / "d02-olist.json").read_bytes())
    expected = {
        "metadata.json": lock["metadata_sha256"],
        "references.json": lock["local_sha256"]["references.json"],
        "brazilian-ecommerce.zip": lock["sha256"],
    }
    for name in OLIST_REQUIRED_FILES:
        candidate = olist_dir / name
        if candidate.is_file():
            digest = sha256_file(candidate)
            if digest != expected[name]:
                missing.append(name)
            files_info[name] = {
                "sha256": digest,
                "exists": True,
                "size_bytes": candidate.stat().st_size,
            }
        else:
            files_info[name] = {"exists": False, "size_bytes": None}
            missing.append(name)

    return {
        "ok": len(missing) == 0,
        "error_code": None if not missing else "MISSING_OR_UNVERIFIED_OLIST_SOURCE",
        "olist_dir": str(olist_dir),
        "missing_files": missing,
        "files": files_info,
    }


def _should_exclude_rel(rel: Path, *, include_snapshot: bool) -> bool:
    if not rel.parts:
        return False
    if any(part in EXCLUDED_DIR_NAMES for part in rel.parts):
        return True
    for prefix in EXCLUDED_REL_PREFIXES:
        if rel == prefix or rel.is_relative_to(prefix):
            return True
    if rel in EXCLUDED_REL_FILES:
        return True
    if rel == SNAPSHOT_REL:
        return not include_snapshot
    name = rel.name
    if (name == ".env" or name.startswith(".env.")) and name != ".env.example":
        return True
    if rel.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    return False


def create_clean_copy(repo_root: Path, dest_dir: Path, *, include_snapshot: bool) -> dict[str, Any]:
    copied_rels: list[str] = []
    forbidden_found: list[str] = []

    for current_root, dir_names, file_names in os.walk(repo_root):
        current_path = Path(current_root)
        rel_dir = current_path.relative_to(repo_root)

        kept_dirs: list[str] = []
        for dname in sorted(dir_names):
            rel_sub = rel_dir / dname if rel_dir != Path(".") else Path(dname)
            if not _should_exclude_rel(rel_sub, include_snapshot=include_snapshot):
                kept_dirs.append(dname)
        dir_names[:] = kept_dirs

        for fname in sorted(file_names):
            rel_file = rel_dir / fname if rel_dir != Path(".") else Path(fname)
            if _should_exclude_rel(rel_file, include_snapshot=include_snapshot):
                continue
            src = repo_root / rel_file
            dst = dest_dir / rel_file
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied_rels.append(rel_file.as_posix())

            lower_name = fname.lower()
            if (lower_name == ".env" or lower_name.startswith(".env.")) and lower_name != ".env.example":
                forbidden_found.append(rel_file.as_posix())

    if forbidden_found:
        raise RuntimeError(f"Secret files leaked into clean copy: {forbidden_found}")

    copied_rels.sort()
    manifest = {name: sha256_file(dest_dir / name) for name in copied_rels}
    manifest_sha256 = sha256_bytes(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode())
    return {
        "copied_files": len(copied_rels),
        "include_snapshot": include_snapshot,
        "manifest_sha256": manifest_sha256,
        "files": manifest,
    }


def build_base_env(clean_dir: Path, olist_dir: Path) -> dict[str, str]:
    env = {
        k: v for k, v in os.environ.items() if not k.startswith("AGENTOS_") or k == "AGENTOS_REPLAY_MANIFEST"
    }
    env["AGENTOS_SNAPSHOT_PATH"] = str(clean_dir / SNAPSHOT_REL)
    env["AGENTOS_PLAN_PATH"] = str(clean_dir / PLAN_REL)
    env["AGENTOS_COMPOSE_FILE"] = str(clean_dir / COMPOSE_REL)
    env["AGENTOS_OLIST_SOURCE_DIR"] = str(olist_dir)
    env["PYTHONPATH"] = str(clean_dir / "backend")
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def run_step(
    *,
    name: str,
    cmd: list[str],
    cwd: Path,
    env: dict[str, str],
    evidence_dir: Path,
    step_index: int,
    redactor: SecretRedactor,
    timeout: float = 300.0,
) -> dict[str, Any]:
    started = utc_now()
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        returncode = proc.returncode
        stdout = redactor.sanitize(proc.stdout)
        stderr = redactor.sanitize(proc.stderr)
    except subprocess.TimeoutExpired as exc:
        returncode = 124
        stdout = redactor.sanitize((exc.stdout or "") if isinstance(exc.stdout, str) else "")
        stderr = redactor.sanitize(f"Command timed out after {timeout}s")
    except OSError as exc:
        returncode = 127
        stdout = ""
        stderr = redactor.sanitize(f"Failed to execute command: {exc}")

    duration_s = round(time.monotonic() - t0, 3)
    finished = utc_now()

    record: dict[str, Any] = {
        "step": name,
        "command": [redactor.sanitize(part) for part in cmd],
        "cwd": str(cwd),
        "started_utc": iso_utc(started),
        "finished_utc": iso_utc(finished),
        "duration_s": duration_s,
        "exit_code": returncode,
        "stdout": stdout,
        "stderr": stderr,
    }
    log_bytes = json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8")
    log_filename = f"{step_index:02d}_{name}.json"
    (evidence_dir / log_filename).write_bytes(log_bytes)
    record["log_file"] = log_filename
    record["log_sha256"] = sha256_bytes(log_bytes)
    return record


def write_gate_record(
    *,
    name: str,
    payload: dict[str, Any],
    exit_code: int,
    evidence_dir: Path,
    step_index: int,
) -> dict[str, Any]:
    now = iso_utc(utc_now())
    record: dict[str, Any] = {
        "step": name,
        "started_utc": now,
        "finished_utc": now,
        "duration_s": 0.0,
        "exit_code": exit_code,
        **payload,
    }
    log_bytes = json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8")
    log_filename = f"{step_index:02d}_{name}.json"
    (evidence_dir / log_filename).write_bytes(log_bytes)
    record["log_file"] = log_filename
    record["log_sha256"] = sha256_bytes(log_bytes)
    return record


def assess_suite(inventory: Path, required_file: Path) -> dict[str, Any]:
    required = required_file.read_text(encoding="utf-8").splitlines()
    if not required or len(required) != len(set(required)):
        raise ValueError("Required test inventory must be nonempty and unique")
    data = json.loads(inventory.read_bytes()) if inventory.is_file() else {}
    selected = data.get("selected", [])
    deselected = data.get("deselected", [])
    results = data.get("results", {})
    expected = {"setup": "passed", "call": "passed", "teardown": "passed"}
    passed = sum(r == expected for r in results.values())
    failed = sum(r.get("call") == "failed" for r in results.values())
    skipped = sum("skipped" in r.values() for r in results.values())
    errors = sum(any(r.get(k) == "failed" for k in ("setup", "teardown")) for r in results.values())
    full = (
        bool(data)
        and sorted(selected) == sorted(required)
        and not deselected
        and set(results) == set(required)
    )
    return dict(
        collected=len(selected) + len(deselected),
        selected=len(selected),
        deselected=len(deselected),
        passed=passed,
        failed=failed,
        skipped=skipped,
        errors=errors,
        blocked=data.get("blocked", {}),
        missing=sorted(set(required) - set(results)),
        unexpected=sorted(set(selected) - set(required)),
        required=len(required),
        complete=full,
        strict_ok=full and passed == len(required) and data.get("exit_code") == 0,
    )


def get_git_revision(repo_root: Path) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def wait_for_compose_api_ready(base_url: str, timeout: float = 60.0) -> dict[str, Any]:
    from urllib.request import urlopen

    deadline = time.monotonic() + timeout
    last_status: int | None = None
    last_err: str | None = None
    while time.monotonic() < deadline:
        try:
            with (
                urlopen(f"{base_url}/live", timeout=3.0) as live,
                urlopen(f"{base_url}/ready", timeout=3.0) as ready,
            ):
                last_status = ready.status
                body = json.load(ready)
                if live.status == ready.status == 200 and body.get("db_connected") is True:
                    return {"live_status": 200, "ready_status": 200, "ready_body": body}
        except (OSError, ValueError) as exc:
            last_err = type(exc).__name__
        time.sleep(0.5)
    raise RuntimeError(
        f"Compose API /ready did not return 200 within {timeout}s "
        f"(last_status={last_status}, last_err={last_err})"
    )


def _run_compose_health_and_runtime_checks(
    *,
    clean_dir: Path,
    compose_env: dict[str, str],
    evidence_dir: Path,
    step_index: int,
    redactor: SecretRedactor,
    py_exe: Path,
) -> dict[str, Any]:
    api_port = compose_env["AGENTOS_API_PORT"]
    compose_file = str(clean_dir / COMPOSE_REL)
    compose_project = compose_env["COMPOSE_PROJECT_NAME"]
    base_url = f"http://127.0.0.1:{api_port}"

    wait_info = wait_for_compose_api_ready(base_url, timeout=60.0)

    probe_code = f"""
import json, subprocess

compose_file = {compose_file!r}
project = {compose_project!r}
base_url = {base_url!r}

def dc(*args):
    p = subprocess.run(
        ["docker", "compose", "-p", project, "-f", compose_file, *args],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if p.returncode != 0:
        raise RuntimeError(f"docker compose {{args}} failed ({{p.returncode}}): {{p.stderr}}")
    return p.stdout.strip()

raw_ps = dc("ps", "-a", "--format", "json")
services = json.loads(raw_ps) if raw_ps.startswith("[") else [
    json.loads(line) for line in raw_ps.splitlines() if line.strip()
]
by_service = {{str(s.get("Service")): s for s in services}}
for svc in ("postgres", "api", "worker"):
    assert svc in by_service, f"Missing service {{svc}}: {{sorted(by_service)}}"
    assert str(by_service[svc].get("State", "")).lower() == "running", (
        f"Service {{svc}} not running: {{by_service[svc].get('State')}}"
    )
assert "migrate" in by_service, "Missing migrate service"
assert str(by_service["migrate"].get("State", "")).lower() == "exited"
assert int(by_service["migrate"].get("ExitCode")) == 0

api_uid = dc("exec", "-T", "api", "id", "-u")
assert api_uid == "10001", f"Expected api UID 10001, got {{api_uid!r}}"

write_probe = dc(
    "exec", "-T", "api", "python", "-X", "utf8", "-B", "-c",
    "from pathlib import Path; p = Path('/app/var/artifacts/.write_probe'); "
    "p.write_text('ok', encoding='utf-8'); assert p.read_text(encoding='utf-8') == 'ok'; "
    "p.unlink(); print('writable')",
)
assert write_probe == "writable", f"Unexpected write probe output: {{write_probe!r}}"

print(json.dumps({{
    "compose_services": sorted(by_service.keys()),
    "migrate_exit_code": int(by_service["migrate"].get("ExitCode")),
    "api_uid": int(api_uid),
    "artifacts_dir_writable": True,
    "live_status": {wait_info["live_status"]},
    "ready_status": {wait_info["ready_status"]},
    "schema_version": {wait_info["ready_body"].get("schema_version")!r},
}}))
"""
    return run_step(
        name="compose_4svc_health_and_uid",
        cmd=[str(py_exe), "-X", "utf8", "-B", "-c", probe_code],
        cwd=clean_dir,
        env=compose_env,
        evidence_dir=evidence_dir,
        step_index=step_index,
        redactor=redactor,
        timeout=90.0,
    )


def _run_empty_db_alembic_roundtrip(
    *,
    py_exe: Path,
    clean_dir: Path,
    compose_env: dict[str, str],
    evidence_dir: Path,
    step_index: int,
    redactor: SecretRedactor,
) -> dict[str, Any]:
    stamp = stamp_utc(utc_now()).lower()
    empty_db_name = f"agentos_g3_empty_{stamp}"
    sub_env = dict(compose_env)
    sub_env["AGENTOS_EMPTY_DB_NAME"] = empty_db_name

    roundtrip_script = """
import json, os, subprocess, sys
from urllib.parse import urlsplit, urlunsplit
from sqlalchemy import create_engine, text

admin_url = os.environ["AGENTOS_DATABASE_ADMIN_URL"]
empty_db = os.environ["AGENTOS_EMPTY_DB_NAME"]
parsed = urlsplit(admin_url)
empty_url = urlunsplit((parsed.scheme, parsed.netloc, f"/{empty_db}", parsed.query, parsed.fragment))

eng = create_engine(admin_url, isolation_level="AUTOCOMMIT", future=True)
created = False
try:
    with eng.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{empty_db}"'))
    created = True

    sub_env = os.environ.copy()
    sub_env["AGENTOS_DATABASE_ADMIN_URL"] = empty_url

    def run_alembic(*args):
        p = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", "-m", "alembic", *args],
            env=sub_env,
            capture_output=True,
            text=True,
            check=False,
        )
        if p.returncode != 0:
            raise RuntimeError(f"alembic {args} failed ({p.returncode}): {p.stdout}\\n{p.stderr}")

    from sqlalchemy.orm import Session
    from app.api.health import ready
    app=urlsplit(os.environ["AGENTOS_DATABASE_APP_URL"])
    test_url=urlunsplit((app.scheme,app.netloc,f"/{empty_db}",app.query,app.fragment))
    check_app=create_engine(test_url)
    for old in ("0002_w2_runtime","0003_w3_artifacts_tools"):
        run_alembic("upgrade",old)
        with Session(check_app) as session:
            response=ready(session)
            assert response.status_code==503
            assert json.loads(response.body)["error_code"]=="SCHEMA_INCOMPATIBLE"
    run_alembic("upgrade", "head")
    with Session(check_app) as session:
        assert ready(session).status_code==200
    check_app.dispose()

    check_eng = create_engine(empty_url, future=True)
    try:
        with check_eng.connect() as conn:
            tables = sorted(
                r[0] for r in conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                ).all()
            )
            rls_rows = sorted(
                (str(r[0]), bool(r[1]), bool(r[2])) for r in conn.execute(
                    text(
                        "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity "
                        "FROM pg_class c "
                        "JOIN pg_namespace n ON n.oid = c.relnamespace "
                        "WHERE n.nspname = 'public' AND c.relkind = 'r' "
                        "AND (c.relrowsecurity OR c.relforcerowsecurity)"
                    )
                ).all()
            )
            policies = [
                {
                    "table": str(r[0]),
                    "policy": str(r[1]),
                    "roles": sorted(str(x) for x in r[2]),
                }
                for r in conn.execute(
                    text(
                        "SELECT tablename, policyname, roles "
                        "FROM pg_policies WHERE schemaname = 'public' "
                        "ORDER BY tablename, policyname"
                    )
                ).all()
            ]
            def priv(role, table, privilege):
                return bool(
                    conn.execute(
                        text("SELECT has_table_privilege(:r, :t, :p)"),
                        {"r": role, "t": f"public.{table}", "p": privilege},
                    ).scalar_one()
                )
            grants = {
                "app_artifacts_select": priv("agentos_app", "artifacts", "SELECT"),
                "app_artifacts_insert": priv("agentos_app", "artifacts", "INSERT"),
                "app_artifacts_update": priv("agentos_app", "artifacts", "UPDATE"),
                "app_artifacts_delete": priv("agentos_app", "artifacts", "DELETE"),
                "app_audit_select": priv("agentos_app", "tool_audit_logs", "SELECT"),
                "app_audit_insert": priv("agentos_app", "tool_audit_logs", "INSERT"),
                "app_audit_update": priv("agentos_app", "tool_audit_logs", "UPDATE"),
                "app_audit_delete": priv("agentos_app", "tool_audit_logs", "DELETE"),
                "worker_artifacts_select": priv("agentos_worker", "artifacts", "SELECT"),
                "worker_artifacts_insert": priv("agentos_worker", "artifacts", "INSERT"),
                "worker_artifacts_update": priv("agentos_worker", "artifacts", "UPDATE"),
                "worker_artifacts_delete": priv("agentos_worker", "artifacts", "DELETE"),
                "worker_audit_select": priv("agentos_worker", "tool_audit_logs", "SELECT"),
                "worker_audit_insert": priv("agentos_worker", "tool_audit_logs", "INSERT"),
                "worker_audit_update": priv("agentos_worker", "tool_audit_logs", "UPDATE"),
                "worker_audit_delete": priv("agentos_worker", "tool_audit_logs", "DELETE"),
            }
    finally:
        check_eng.dispose()

    expected_tables = [
        "alembic_version",
        "artifacts",
        "auth_tokens",
        "idempotency_requests",
        "identities",
        "memberships",
        "messages",
        "sessions",
        "tool_audit_logs",
        "turn_events",
        "turn_step_results",
        "turns",
        "workspaces",
    ]
    assert tables == expected_tables, f"Unexpected tables at head: {tables}"

    expected_rls_tables = [
        "artifacts",
        "idempotency_requests",
        "messages",
        "sessions",
        "tool_audit_logs",
        "turn_events",
        "turn_step_results",
        "turns",
    ]
    assert [r[0] for r in rls_rows] == expected_rls_tables, f"Unexpected RLS tables: {rls_rows}"
    assert all(r[1] and r[2] for r in rls_rows), f"Not all RLS tables have FORCE RLS: {rls_rows}"

    w2_w3_tables = {"turns", "turn_step_results", "turn_events", "artifacts", "tool_audit_logs"}
    w2_w3_public_policies = [
        p for p in policies if p["table"] in w2_w3_tables and "public" in p["roles"]
    ]
    assert w2_w3_public_policies == [], f"Unexpected PUBLIC policy on W2/W3 tables: {w2_w3_public_policies}"
    w1_public_policies = [
        {"table": p["table"], "policy": p["policy"], "roles": p["roles"]}
        for p in policies
        if p["table"] not in w2_w3_tables and "public" in p["roles"]
    ]

    expected_grants = {
        "app_artifacts_select": True,
        "app_artifacts_insert": True,
        "app_artifacts_update": False,
        "app_artifacts_delete": False,
        "app_audit_select": True,
        "app_audit_insert": True,
        "app_audit_update": False,
        "app_audit_delete": False,
        "worker_artifacts_select": False,
        "worker_artifacts_insert": False,
        "worker_artifacts_update": False,
        "worker_artifacts_delete": False,
        "worker_audit_select": False,
        "worker_audit_insert": False,
        "worker_audit_update": False,
        "worker_audit_delete": False,
    }
    assert grants == expected_grants, f"Least-privilege mismatch: {grants}"

    run_alembic("downgrade", "base")
    base_eng = create_engine(empty_url, future=True)
    try:
        with base_eng.connect() as conn:
            base_tables = sorted(
                r[0] for r in conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                ).all()
            )
    finally:
        base_eng.dispose()
    assert base_tables == ["alembic_version"], f"Expected only alembic_version at base: {base_tables}"

    run_alembic("upgrade", "head")
    final_eng = create_engine(empty_url, future=True)
    try:
        with final_eng.connect() as conn:
            final_tables = sorted(
                r[0] for r in conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                ).all()
            )
            final_rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    finally:
        final_eng.dispose()
    assert final_tables == expected_tables
    assert final_rev == "0004_active_membership"
    assert not w1_public_policies

    print(json.dumps({
        "empty_db_roundtrip": "ok",
        "head_revision": final_rev,
        "tables_head": len(tables),
        "tables_base": len(base_tables),
        "rls_forced_tables": len(rls_rows),
        "rls_table_names": expected_rls_tables,
        "policies": policies,
        "w2_w3_public_policies": w2_w3_public_policies,
        "w1_public_policies": w1_public_policies,
        "grants_verified": grants,
    }))
finally:
    if created:
        with eng.connect() as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db AND pid <> pg_backend_pid()"
                ),
                {"db": empty_db},
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{empty_db}"'))
    eng.dispose()
"""
    return run_step(
        name="alembic_empty_db_roundtrip_0001_0004",
        cmd=[str(py_exe), "-X", "utf8", "-B", "-c", roundtrip_script],
        cwd=clean_dir / "backend",
        env=sub_env,
        evidence_dir=evidence_dir,
        step_index=step_index,
        redactor=redactor,
        timeout=120.0,
    )


def cmd_verify_clean_dir(target_dir: Path, *, source_gate_only: bool) -> int:
    gate = verify_source_gate(target_dir)
    if not gate["ok"]:
        sys.stderr.write(json.dumps(gate, ensure_ascii=False, indent=2) + "\n")
        return 2
    if source_gate_only:
        sys.stdout.write(json.dumps(gate, ensure_ascii=False, indent=2) + "\n")
    return 0


def run_pipeline(args: argparse.Namespace) -> int:
    repo_root = repo_root_from_script()
    olist_dir = resolve_olist_source_dir()
    evidence_dir = resolve_evidence_dir(repo_root, args.evidence_dir)
    run_started = utc_now()
    git_head = get_git_revision(repo_root)
    redactor = SecretRedactor()

    t09_boundary_info = compute_t09_boundary_info(repo_root)

    # Gate 0: verify locked public snapshot and Olist source files before starting.
    repo_gate_before = verify_source_gate(repo_root)
    olist_gate = verify_olist_sources(olist_dir)

    if not repo_gate_before["ok"] or not olist_gate["ok"]:
        blocked = repo_gate_before.get("error_code") or olist_gate.get("error_code")
        err_summary = {
            "pipeline": "W3",
            "execution_scope": "local_execution",
            "remote_ci": False,
            "review_status": "REVIEW",
            "reviewer": None,
            "blocked_reason": blocked,
            "repo_gate": repo_gate_before,
            "olist_gate": olist_gate,
            "git_head": git_head,
            "evidence_dir": str(evidence_dir),
            "started_utc": iso_utc(run_started),
            "finished_utc": iso_utc(utc_now()),
            "checks_ok": False,
            "missing_source_blocked": True,
        }
        (evidence_dir / "summary.json").write_text(
            json.dumps(err_summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(err_summary, ensure_ascii=False, indent=2))
        return 2

    snapshot_sha_before = str(repo_gate_before["actual_sha256"])
    plan_sha256 = str(repo_gate_before["plan_sha256"])
    steps: list[dict[str, Any]] = []
    step_idx = 0

    temp_root = Path(tempfile.mkdtemp(prefix="agentos_w3_pipeline_"))
    missing_dir = temp_root / "clean_missing_source"
    clean_dir = temp_root / "clean_with_source"

    stamp_lower = stamp_utc(run_started).lower()
    nonce = secrets.token_hex(6)
    compose_project = f"agentos-g3-{stamp_lower}-{nonce}"
    compose_started = False
    compose_down_exit: int | None = None
    compose_env: dict[str, str] | None = None

    try:
        # 1. Negative branch: isolated clean copy WITHOUT data/public/fastapi-releases.json.
        step_idx += 1
        missing_copy_info = create_clean_copy(repo_root, missing_dir, include_snapshot=False)
        neg_step = run_step(
            name="negative_missing_source_gate",
            cmd=[
                sys.executable,
                "-X",
                "utf8",
                "-B",
                str(missing_dir / "tools" / "w3_pipeline.py"),
                "--verify-clean-dir",
                str(missing_dir),
                "--source-gate-only",
            ],
            cwd=missing_dir,
            env=build_base_env(missing_dir, olist_dir),
            evidence_dir=evidence_dir,
            step_index=step_idx,
            redactor=redactor,
            timeout=30.0,
        )
        missing_source_blocked = (
            neg_step["exit_code"] == 2
            and "MISSING_SOURCE" in neg_step["stderr"]
            and not (missing_dir / SNAPSHOT_REL).exists()
        )
        neg_step["clean_copy"] = missing_copy_info
        neg_step["missing_source_blocked"] = missing_source_blocked
        steps.append(neg_step)
        if not missing_source_blocked:
            raise RuntimeError("Negative missing-source gate did not fail closed with exit 2.")

        # 2. Positive clean copy WITH locked snapshot.
        positive_copy_info = create_clean_copy(repo_root, clean_dir, include_snapshot=True)
        base_env = build_base_env(clean_dir, olist_dir)
        base_env.pop("VIRTUAL_ENV", None)
        base_env.pop("UV_PROJECT_ENVIRONMENT", None)
        base_env.pop("PYTEST_PLUGINS", None)
        base_env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        base_env["AGENTOS_INVENTORY"] = str(evidence_dir / "inventory.json")
        subprocess.run(
            ["uv", "sync", "--locked", "--project", "backend", "--python", "3.13"],
            cwd=clean_dir,
            env=base_env,
            check=True,
            timeout=180,
        )
        py_exe = venv_python(clean_dir)

        step_idx += 1
        clean_gate_before = verify_source_gate(clean_dir)
        steps.append(
            write_gate_record(
                name="source_gates_before",
                payload={
                    "clean_gate": clean_gate_before,
                    "olist_gate": olist_gate,
                    "clean_copy": positive_copy_info,
                    "t09_boundary_info": t09_boundary_info,
                },
                exit_code=0 if (clean_gate_before["ok"] and olist_gate["ok"]) else 2,
                evidence_dir=evidence_dir,
                step_index=step_idx,
            )
        )

        # 3. tools/check.py (run read-only against repo_root because clean copy excludes outputs/*.xlsx)
        step_idx += 1
        check_py_step = run_step(
            name="tools_check_py",
            cmd=[str(py_exe), "-X", "utf8", "-B", "tools/check.py"],
            cwd=repo_root,
            env=base_env,
            evidence_dir=evidence_dir,
            step_index=step_idx,
            redactor=redactor,
            timeout=60.0,
        )
        steps.append(check_py_step)

        # 4. tools/releases.py check
        step_idx += 1
        releases_check_step = run_step(
            name="tools_releases_check",
            cmd=[str(py_exe), "-X", "utf8", "-B", "tools/releases.py", "check"],
            cwd=clean_dir,
            env=base_env,
            evidence_dir=evidence_dir,
            step_index=step_idx,
            redactor=redactor,
            timeout=60.0,
        )
        steps.append(releases_check_step)

        # 5. ruff format --check
        step_idx += 1
        ruff_fmt = run_step(
            name="ruff_format_check",
            cmd=[
                str(py_exe),
                "-X",
                "utf8",
                "-B",
                "-m",
                "ruff",
                "format",
                "--config",
                str(clean_dir / "backend" / "pyproject.toml"),
                "--check",
                *RUFF_TARGETS,
            ],
            cwd=clean_dir,
            env=base_env,
            evidence_dir=evidence_dir,
            step_index=step_idx,
            redactor=redactor,
            timeout=120.0,
        )
        steps.append(ruff_fmt)

        # 6. ruff check
        step_idx += 1
        ruff_lint = run_step(
            name="ruff_check",
            cmd=[
                str(py_exe),
                "-X",
                "utf8",
                "-B",
                "-m",
                "ruff",
                "check",
                "--config",
                str(clean_dir / "backend" / "pyproject.toml"),
                *RUFF_TARGETS,
            ],
            cwd=clean_dir,
            env=base_env,
            evidence_dir=evidence_dir,
            step_index=step_idx,
            redactor=redactor,
            timeout=120.0,
        )
        steps.append(ruff_lint)

        # 7. mypy app/ (cwd backend/)
        step_idx += 1
        mypy_step = run_step(
            name="mypy_check",
            cmd=[str(py_exe), "-X", "utf8", "-B", "-m", "mypy", "app/"],
            cwd=clean_dir / "backend",
            env=base_env,
            evidence_dir=evidence_dir,
            step_index=step_idx,
            redactor=redactor,
            timeout=180.0,
        )
        steps.append(mypy_step)

        # 8. Docker daemon check
        step_idx += 1
        docker_ver = run_step(
            name="docker_daemon_check",
            cmd=["docker", "version", "--format", "{{.Server.Version}}"],
            cwd=clean_dir,
            env=base_env,
            evidence_dir=evidence_dir,
            step_index=step_idx,
            redactor=redactor,
            timeout=20.0,
        )
        steps.append(docker_ver)

        blocked_env = docker_ver["exit_code"] != 0
        compose_health_exit: int | None = None
        empty_db_exit: int | None = None
        pytest_exit: int | None = None
        pytest_ok = False
        pytest_counts = {"collected": 0, "passed": 0, "failed": 0, "errors": 0, "skipped": 0}
        roundtrip_metrics: dict[str, Any] = {}
        compose_metrics: dict[str, Any] = {}

        if not blocked_env:
            # Generate fresh ephemeral passwords for this isolated Compose project.
            pg_user = "agentos_owner"
            pg_db = "agentos_test_" + nonce
            owner_pw = secrets.token_urlsafe(24)
            app_pw = secrets.token_urlsafe(24)
            worker_pw = secrets.token_urlsafe(24)
            pg_port = args.pg_port
            api_port = args.api_port

            compose_env = dict(base_env)
            compose_env.update(
                {
                    "COMPOSE_PROJECT_NAME": compose_project,
                    "POSTGRES_USER": pg_user,
                    "POSTGRES_PASSWORD": owner_pw,
                    "POSTGRES_DB": pg_db,
                    "AGENTOS_APP_PASSWORD": app_pw,
                    "AGENTOS_WORKER_PASSWORD": worker_pw,
                    "AGENTOS_PG_PORT": str(pg_port),
                    "AGENTOS_API_PORT": str(api_port),
                    "AGENTOS_DATABASE_ADMIN_URL": (
                        f"postgresql+psycopg://{pg_user}:{owner_pw}@127.0.0.1:{pg_port}/{pg_db}"
                    ),
                    "AGENTOS_DATABASE_APP_URL": (
                        f"postgresql+psycopg://agentos_app:{app_pw}@127.0.0.1:{pg_port}/{pg_db}"
                    ),
                    "AGENTOS_DATABASE_WORKER_URL": (
                        f"postgresql+psycopg://agentos_worker:{worker_pw}@127.0.0.1:{pg_port}/{pg_db}"
                    ),
                }
            )
            redactor.register_from_env(compose_env)

            # 9. Bring up isolated 4-service Compose stack (postgres, migrate, api, worker).
            step_idx += 1
            compose_up = run_step(
                name="compose_up",
                cmd=[
                    "docker",
                    "compose",
                    "-p",
                    compose_project,
                    "-f",
                    str(clean_dir / COMPOSE_REL),
                    "up",
                    "-d",
                    "--build",
                ],
                cwd=clean_dir,
                env=compose_env,
                evidence_dir=evidence_dir,
                step_index=step_idx,
                redactor=redactor,
                timeout=360.0,
            )
            compose_started = True
            steps.append(compose_up)

            if compose_up["exit_code"] == 0:
                # 10. Verify 4-service Compose health, non-root UID 10001, and artifact dir writeability.
                step_idx += 1
                compose_health = _run_compose_health_and_runtime_checks(
                    clean_dir=clean_dir,
                    compose_env=compose_env,
                    evidence_dir=evidence_dir,
                    step_index=step_idx,
                    redactor=redactor,
                    py_exe=py_exe,
                )
                compose_health_exit = compose_health["exit_code"]
                if compose_health_exit == 0 and compose_health["stdout"].strip():
                    try:
                        compose_metrics = json.loads(compose_health["stdout"].strip().splitlines()[-1])
                    except json.JSONDecodeError:
                        pass
                steps.append(compose_health)

                # 11. Empty-DB Alembic roundtrip (0001+0002+0003+0004: head -> base -> head).
                step_idx += 1
                empty_db_step = _run_empty_db_alembic_roundtrip(
                    py_exe=py_exe,
                    clean_dir=clean_dir,
                    compose_env=compose_env,
                    evidence_dir=evidence_dir,
                    step_index=step_idx,
                    redactor=redactor,
                )
                empty_db_exit = empty_db_step["exit_code"]
                if empty_db_exit == 0 and empty_db_step["stdout"].strip():
                    try:
                        roundtrip_metrics = json.loads(empty_db_step["stdout"].strip().splitlines()[-1])
                    except json.JSONDecodeError:
                        pass
                steps.append(empty_db_step)

                # 12. Full isolated pytest suite (GĐ1 + GĐ2 + GĐ3) with Compose worker paused.
                if compose_health_exit == 0 and empty_db_exit == 0:
                    worker_paused = False
                    pause_res = subprocess.run(
                        [
                            "docker",
                            "compose",
                            "-p",
                            compose_project,
                            "-f",
                            str(clean_dir / COMPOSE_REL),
                            "stop",
                            "worker",
                        ],
                        cwd=str(clean_dir),
                        env=compose_env,
                        capture_output=True,
                        text=True,
                        timeout=30,
                        check=False,
                    )
                    if pause_res.returncode != 0:
                        raise RuntimeError(
                            f"Failed to pause Compose worker before pytest: "
                            f"{redactor.sanitize(pause_res.stderr)}"
                        )
                    worker_paused = True
                    try:
                        step_idx += 1
                        pytest_step = run_step(
                            name="pytest_suite_g1_g2_g3",
                            cmd=[
                                str(py_exe),
                                "-X",
                                "utf8",
                                "-B",
                                "-m",
                                "pytest",
                                "-p",
                                "tests.inventory",
                                "-c",
                                str(clean_dir / "backend" / "pyproject.toml"),
                                f"--rootdir={clean_dir}",
                                "-v",
                                "--tb=short",
                                *PYTEST_TARGETS,
                            ],
                            cwd=clean_dir,
                            env=compose_env,
                            evidence_dir=evidence_dir,
                            step_index=step_idx,
                            redactor=redactor,
                            timeout=900.0,
                        )
                        pytest_exit = pytest_step["exit_code"]
                        pytest_counts = assess_suite(
                            evidence_dir / "inventory.json", clean_dir / "backend/tests/required.txt"
                        )
                        pytest_step["counts"] = pytest_counts
                        pytest_ok = pytest_exit == 0 and pytest_counts["strict_ok"]
                        pytest_step["strict_ok"] = pytest_ok
                        steps.append(pytest_step)
                    finally:
                        if worker_paused:
                            subprocess.run(
                                [
                                    "docker",
                                    "compose",
                                    "-p",
                                    compose_project,
                                    "-f",
                                    str(clean_dir / COMPOSE_REL),
                                    "start",
                                    "worker",
                                ],
                                cwd=str(clean_dir),
                                env=compose_env,
                                capture_output=True,
                                text=True,
                                timeout=30,
                                check=False,
                            )

        # Always tear down the dedicated Compose stack before finishing.
        if compose_started and compose_env is not None:
            step_idx += 1
            compose_down_step = run_step(
                name="compose_down",
                cmd=[
                    "docker",
                    "compose",
                    "-p",
                    compose_project,
                    "-f",
                    str(clean_dir / COMPOSE_REL),
                    "down",
                    "-v",
                ],
                cwd=clean_dir,
                env=compose_env,
                evidence_dir=evidence_dir,
                step_index=step_idx,
                redactor=redactor,
                timeout=120.0,
            )
            compose_down_exit = compose_down_step["exit_code"]
            compose_started = False
            steps.append(compose_down_step)

        # 13. Recheck all source files and locked inputs after execution.
        observed = positive_copy_info["files"]
        code_unchanged = all(
            sha256_file(clean_dir / name) == digest == sha256_file(repo_root / name)
            for name, digest in observed.items()
        )
        olist_unchanged = verify_olist_sources(olist_dir)["ok"]
        step_idx += 1
        clean_gate_after = verify_source_gate(clean_dir)
        repo_gate_after = verify_source_gate(repo_root)
        snapshot_unchanged = (
            clean_gate_after.get("ok") is True
            and repo_gate_after.get("ok") is True
            and clean_gate_after.get("actual_sha256") == snapshot_sha_before
            and repo_gate_after.get("actual_sha256") == snapshot_sha_before
        )
        steps.append(
            write_gate_record(
                name="snapshot_check_after",
                payload={
                    "clean_gate_after": clean_gate_after,
                    "repo_gate_after": repo_gate_after,
                    "snapshot_unchanged": snapshot_unchanged,
                },
                exit_code=0 if snapshot_unchanged else 2,
                evidence_dir=evidence_dir,
                step_index=step_idx,
            )
        )

        # Pre-summary secret scan across all step JSON files.
        leak_scan = redactor.scan_evidence_dir(evidence_dir)

        checks_ok = (
            missing_source_blocked
            and not blocked_env
            and check_py_step["exit_code"] == 0
            and releases_check_step["exit_code"] == 0
            and ruff_fmt["exit_code"] == 0
            and ruff_lint["exit_code"] == 0
            and mypy_step["exit_code"] == 0
            and compose_health_exit == 0
            and empty_db_exit == 0
            and code_unchanged
            and olist_unchanged
            and pytest_ok
            and compose_down_exit == 0
            and snapshot_unchanged
            and not leak_scan["secret_leak"]
        )

        final_exit = 0 if checks_ok else (2 if blocked_env else 1)
        summary: dict[str, Any] = {
            "pipeline": "W3",
            "execution_scope": "local_execution",
            "remote_ci": False,
            "review_status": "REVIEW",
            "reviewer": None,
            "blocked_reason": "BLOCKED_ENV"
            if blocked_env
            else ("BLOCKED_DATA" if pytest_counts.get("blocked") else None),
            "checks_ok": checks_ok,
            "exit_code": final_exit,
            "git_head": git_head,
            "plan_sha256": plan_sha256,
            "snapshot_sha256_before": snapshot_sha_before,
            "snapshot_sha256_after": repo_gate_after.get("actual_sha256"),
            "snapshot_unchanged": snapshot_unchanged,
            "missing_source_blocked": missing_source_blocked,
            "olist_source_verified": olist_gate["ok"],
            "olist_files": olist_gate["files"],
            "t09_boundary_info": t09_boundary_info,
            "compose_project": compose_project,
            "compose_metrics": compose_metrics,
            "compose_down_exit": compose_down_exit,
            "alembic_roundtrip_metrics": roundtrip_metrics,
            "python_executable": str(py_exe),
            "suite": pytest_counts,
            "observations_sha256": sha256_file(evidence_dir / "observations.jsonl")
            if (evidence_dir / "observations.jsonl").exists()
            else None,
            "code_unchanged": code_unchanged,
            "olist_unchanged": olist_unchanged,
            "revision": positive_copy_info["manifest_sha256"],
            "inventory_sha256": sha256_file(evidence_dir / "inventory.json")
            if (evidence_dir / "inventory.json").exists()
            else None,
            "tests_collected": pytest_counts["collected"],
            "tests_passed": pytest_counts["passed"],
            "tests_failed": pytest_counts["failed"],
            "tests_errors": pytest_counts["errors"],
            "tests_skipped": pytest_counts["skipped"],
            "secret_leak": leak_scan["secret_leak"],
            "secret_scan_files": leak_scan["files_scanned"],
            "started_utc": iso_utc(run_started),
            "finished_utc": iso_utc(utc_now()),
            "evidence_dir": str(evidence_dir),
            "steps": [
                {
                    "step": s["step"],
                    "exit_code": s["exit_code"],
                    "duration_s": s["duration_s"],
                    "log_file": s["log_file"],
                    "log_sha256": s["log_sha256"],
                }
                for s in steps
            ],
        }
        summary_path = evidence_dir / "summary.json"
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

        # Final scan including summary.json itself.
        final_leak_scan = redactor.scan_evidence_dir(evidence_dir)
        if final_leak_scan["secret_leak"]:
            summary["secret_leak"] = True
            summary["checks_ok"] = False
            summary["exit_code"] = 1
            final_exit = 1
            summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

        print(f"COMPOSE_DOWN_EXIT={compose_down_exit}")
        print(f"EVIDENCE_SECRET_LEAK={'true' if final_leak_scan['secret_leak'] else 'false'}")
        print(
            json.dumps(
                {
                    "pipeline": summary["pipeline"],
                    "execution_scope": summary["execution_scope"],
                    "remote_ci": summary["remote_ci"],
                    "review_status": summary["review_status"],
                    "checks_ok": summary["checks_ok"],
                    "blocked_reason": summary["blocked_reason"],
                    "evidence_dir": summary["evidence_dir"],
                    "missing_source_blocked": summary["missing_source_blocked"],
                    "snapshot_unchanged": summary["snapshot_unchanged"],
                    "tests_collected": summary["tests_collected"],
                    "tests_passed": summary["tests_passed"],
                    "tests_failed": summary["tests_failed"],
                    "tests_errors": summary["tests_errors"],
                    "tests_skipped": summary["tests_skipped"],
                    "compose_down_exit": compose_down_exit,
                    "secret_leak": final_leak_scan["secret_leak"],
                    "exit_code": final_exit,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return final_exit
    finally:
        if compose_started and compose_env is not None:
            down_res = subprocess.run(
                [
                    "docker",
                    "compose",
                    "-p",
                    compose_project,
                    "-f",
                    str(clean_dir / COMPOSE_REL),
                    "down",
                    "-v",
                ],
                cwd=str(clean_dir),
                env=compose_env,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            print(f"COMPOSE_DOWN_EXIT={down_res.returncode}")
        shutil.rmtree(temp_root, ignore_errors=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AgentOS 2.1 W3 clean-copy local pipeline.")
    parser.add_argument(
        "--evidence-dir",
        type=Path,
        default=None,
        help="Optional evidence output directory (must be outside repo root).",
    )
    parser.add_argument(
        "--verify-clean-dir",
        type=Path,
        default=None,
        help="Internal mode: verify locked snapshot presence and SHA-256 inside the specified directory.",
    )
    parser.add_argument(
        "--source-gate-only",
        action="store_true",
        help="With --verify-clean-dir, exit 0 immediately if the source gate passes.",
    )
    parser.add_argument(
        "--pg-port",
        type=int,
        default=5432,
        help="Host localhost port for isolated PostgreSQL 17 Compose service.",
    )
    parser.add_argument(
        "--api-port",
        type=int,
        default=8000,
        help="Host localhost port for isolated FastAPI Compose service.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.verify_clean_dir is not None:
        return cmd_verify_clean_dir(
            args.verify_clean_dir.resolve(),
            source_gate_only=args.source_gate_only,
        )
    return run_pipeline(args)


if __name__ == "__main__":
    raise SystemExit(main())
