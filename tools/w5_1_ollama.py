"""W5.1 local Ollama component check against the locked FastAPI release snapshot."""

from __future__ import annotations

import argparse
import errno
import http.client
import ipaddress
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from releases import BASE, SNAP, read, select, verify

ROOT = SNAP.parents[2]
HOST = "127.0.0.1"
MODEL = "llama3.2:1b"
FIELDS = ("tag_name", "published_at", "html_url")
OPTIONS = {"temperature": 0, "seed": 42, "num_ctx": 2048, "num_predict": 160}
SCHEMA = {
    "type": "object",
    "properties": {key: {"type": "string"} for key in FIELDS},
    "required": list(FIELDS),
    "additionalProperties": False,
}
MAX_BODY = 2_000_000
BLOCKED_ENV_EXIT = 2


class EnvironmentBlocked(RuntimeError):
    """A known runtime prerequisite is unavailable."""

    def __init__(self, reason_code: str, phase: str, detail: str, **context: Any):
        super().__init__(detail)
        self.reason_code = reason_code
        self.phase = phase
        self.context = context


def require_port_available(port: int) -> None:
    with socket.socket() as probe:
        if os.name == "nt":
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            probe.bind((HOST, port))
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE and getattr(exc, "winerror", None) != 10048:
                raise
            raise EnvironmentBlocked(
                "PORT_IN_USE",
                "port_preflight",
                f"Ollama test port {HOST}:{port} is already in use",
                port=port,
            ) from exc


def save(path: Path, value: Any) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)
        out.write("\n")


def sha_file(path: Path) -> str:
    with path.open("rb") as inp:
        from hashlib import file_digest

        return file_digest(inp, "sha256").hexdigest()


def local_json(port: int, path: str, data: dict | None = None, *, timeout: float = 90) -> tuple[dict, bytes]:
    # A direct connection to the fixed loopback destination. No redirects, proxy or fallback.
    client = http.client.HTTPConnection(HOST, port, timeout=timeout)
    try:
        if data is None:
            client.request("GET", path)
        else:
            client.request("POST", path, json.dumps(data).encode(), {"Content-Type": "application/json"})
        with client.getresponse() as response:
            body = response.read(MAX_BODY + 1)
            if len(body) > MAX_BODY:
                raise ValueError("Ollama response exceeds limits")
            if response.status != 200:
                raise RuntimeError(f"Ollama HTTP {response.status} at {path}")
        value = json.loads(body)
        if not isinstance(value, dict):
            raise ValueError("Expected an Ollama JSON object")
        return value, body
    finally:
        client.close()


def start_server(ollama: str, env: dict[str, str], folder: Path, label: str, port: int):
    require_port_available(port)
    with (folder / (label + "-ollama.log")).open("xb") as log:
        try:
            return subprocess.Popen(
                [ollama, "serve"],
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except FileNotFoundError as exc:
            raise EnvironmentBlocked(
                "OLLAMA_CLI_MISSING", "ollama_preflight", "Ollama executable is missing"
            ) from exc


def stop_server(process: subprocess.Popen) -> int:
    if process.poll() is None:
        if os.name == "nt":
            # Stop the isolated server and runner it launched, by the PID we own.
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                check=True,
                capture_output=True,
                timeout=15,
            )
        else:
            process.terminate()
    return process.wait(timeout=15)


def wait_ready(process: subprocess.Popen, port: int) -> dict:
    deadline = time.monotonic() + 25
    while process.poll() is None and time.monotonic() < deadline:
        try:
            version = local_json(port, "/api/version", timeout=1)[0]
            if process.poll() is None:
                return version
        except OSError:
            time.sleep(0.25)
    if process.poll() is not None:
        # A different listener can take the port between the preflight bind and launch.
        require_port_available(port)
    raise RuntimeError("Isolated Ollama did not become ready")


def tcp_endpoints(pid: int) -> list[dict]:
    if os.name != "nt":
        return []
    process_tree = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId "
            "| ConvertTo-Json -Compress",
        ],
        capture_output=True,
        check=True,
        timeout=12,
    )
    owned = {pid}
    found = json.loads(process_tree.stdout)
    while True:
        expanded = owned | {int(p["ProcessId"]) for p in found if int(p["ParentProcessId"]) in owned}
        if owned == expanded:
            break
        owned = expanded
    proc = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, check=True, timeout=10)
    return [
        {"local": cols[1], "remote": cols[2], "state": cols[3]}
        for line in proc.stdout.decode("ascii", errors="ignore").splitlines()
        if len(cols := line.split()) == 5
        and cols[0] == "TCP"
        and cols[-1].isdigit()
        and int(cols[-1]) in owned
    ]


def unavailable(port: int, request: dict) -> dict:
    try:
        local_json(port, "/api/generate", request, timeout=4)
    except OSError as exc:
        return {
            "status": "MODEL_UNAVAILABLE",
            "response": None,
            "error_type": type(exc).__name__,
            "errno": exc.errno,
            "winerror": getattr(exc, "winerror", None),
            "target": f"{HOST}:{port}",
        }
    raise AssertionError("Expected a failed connection to the stopped isolated server")


def measure(port: int, request: dict, expected: dict, evidence: Path, label: str) -> dict:
    started_at = datetime.now(UTC).isoformat()
    started = time.perf_counter_ns()
    value, body = local_json(port, "/api/generate", request)
    wall_ns = time.perf_counter_ns() - started
    with (evidence / (label + "-response.json")).open("xb") as out:
        out.write(body)
    result = json.loads(value["response"])
    if not isinstance(result, dict):
        raise ValueError("Structured response is not an object")
    running = local_json(port, "/api/ps")[0]["models"]
    matching = next((item for item in running if item["name"] == MODEL), None)
    return {
        "started_utc": started_at,
        "wall_ns": wall_ns,
        "response_bytes": len(body),
        "observed": result,
        "field_matches": {field: result.get(field) == expected[field] for field in FIELDS},
        "matches_exactly": result == expected and value.get("done") is True and value.get("model") == MODEL,
        "usage": {
            field: value.get(field)
            for field in (
                "total_duration",
                "load_duration",
                "prompt_eval_count",
                "prompt_eval_duration",
                "eval_count",
                "eval_duration",
                "done_reason",
            )
        },
        "resident": {
            field: matching.get(field) for field in ("size", "size_vram", "digest", "context_length")
        }
        if matching
        else None,
    }


def verify_model_files(models: Path) -> tuple[str, int, int]:
    relative_manifest = Path("manifests/registry.ollama.ai/library/llama3.2/1b")
    try:
        manifest_bytes = (models / relative_manifest).read_bytes()
    except FileNotFoundError as exc:
        raise EnvironmentBlocked(
            "MODEL_MANIFEST_MISSING",
            "model_preflight",
            f"Missing Ollama model file: {relative_manifest.as_posix()}",
            missing_file=relative_manifest.as_posix(),
        ) from exc

    manifest = json.loads(manifest_bytes)
    blobs = [manifest["config"], *manifest["layers"]]
    for blob in blobs:
        algorithm, digest = blob["digest"].split(":")
        if algorithm != "sha256" or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("Invalid Ollama blob digest")
        relative_blob = Path("blobs") / f"{algorithm}-{digest}"
        file = models / relative_blob
        try:
            if file.stat().st_size != blob["size"] or sha_file(file) != digest:
                raise ValueError("Ollama blob failed integrity check")
        except FileNotFoundError as exc:
            raise EnvironmentBlocked(
                "MODEL_BLOB_MISSING",
                "model_preflight",
                f"Missing Ollama model file: {relative_blob.as_posix()}",
                missing_file=relative_blob.as_posix(),
            ) from exc
    return sha256(manifest_bytes).hexdigest(), len(blobs), sum(blob["size"] for blob in blobs)


def run(args: argparse.Namespace, evidence: Path) -> dict:
    ollama = shutil.which("ollama")
    if ollama is None:
        raise EnvironmentBlocked(
            "OLLAMA_CLI_MISSING", "ollama_preflight", "Ollama executable absent from PATH"
        )
    if not args.question_file.resolve().is_relative_to(evidence):
        raise ValueError("Copy the real user question into this private run directory")
    question = args.question_file.read_text(encoding="utf-8").strip()
    source = json.loads(SNAP.read_bytes())
    source_hash = sha_file(SNAP)
    if source_hash != json.loads((ROOT / "docs/plan.json").read_bytes())["public_sha256"]:
        raise ValueError("Locked FastAPI snapshot hash mismatch")
    verify(source)
    chosen = next(row for row in source["rows"] if row["tag_name"] == args.tag)
    require_port_available(args.port)
    manifest_hash, blob_count, model_bytes = verify_model_files(args.models)
    record_url = f"{BASE}/{chosen['id']}"
    live, live_sha, server_date = read(record_url)
    if select(live) != chosen:
        raise ValueError("GitHub release differs from the locked snapshot")
    expected = {field: chosen[field] for field in FIELDS}
    save(
        evidence / "source.json",
        {
            "snapshot_sha256": source_hash,
            "release_id": chosen["id"],
            "snapshot_utc": source["observed_utc"],
            "origin": record_url,
            "github_response_sha256": live_sha,
            "github_response_date": server_date,
            "collected_utc": datetime.now(UTC).isoformat(),
            "expected": expected,
            "selection": "Public release by tag, three fields projected from five source rows",
            "permission": "User-authorized local W5.1 check using public GitHub release metadata",
            "retention": "Private review evidence. Follow the source owner's retention decision.",
        },
    )
    shutil.copyfile(SNAP, evidence / SNAP.name)

    host = f"{HOST}:{args.port}"
    env = {
        **os.environ,
        "OLLAMA_HOST": host,
        "OLLAMA_MODELS": str(args.models),
        "OLLAMA_NO_CLOUD": "1",
        "OLLAMA_NOPRUNE": "1",
        "OLLAMA_NUM_PARALLEL": "1",
        "OLLAMA_MAX_LOADED_MODELS": "1",
    }

    prompt = (
        "Dùng đúng các bản ghi FastAPI từ nguồn GitHub đã xác minh dưới đây. "
        "Chọn bản phát hành được hỏi. Trả JSON gồm tag_name, published_at (chuỗi UTC nguyên bản) "
        "và html_url (liên kết chính thức).\n"
        + json.dumps([{field: row[field] for field in FIELDS} for row in source["rows"]], ensure_ascii=False)
        + "\nCâu hỏi của người dùng: "
        + question
    )
    request = {
        "model": MODEL,
        "prompt": prompt,
        "stream": False,
        "format": SCHEMA,
        "options": OPTIONS,
        "keep_alive": "5m",
    }
    save(evidence / "request.json", request)
    out: dict[str, Any] = {
        "model": MODEL,
        "model_manifest_sha256": manifest_hash,
        "verified_blobs": blob_count,
        "model_bytes": model_bytes,
        "options": OPTIONS,
        "endpoint": f"http://{host}",
        "cloud_disabled": True,
        "disk_free_bytes": shutil.disk_usage(args.models).free,
        "question_sha256": sha_file(args.question_file),
        "source_revision": source_hash,
        "plan_sha256": sha_file(ROOT / "docs/plan.json"),
        "script_sha256": sha_file(Path(__file__)),
        "started_utc": datetime.now(UTC).isoformat(),
        "runs": {},
        "network_observations": {},
    }
    try:
        out["original_service"] = local_json(11434, "/api/version", timeout=2)[0]
    except OSError as exc:
        out["original_service"] = {"status": "unavailable", "reason": type(exc).__name__}
    process = start_server(ollama, env, evidence, "initial", args.port)
    try:
        out["server"] = wait_ready(process, args.port)
        model = next(
            item for item in local_json(args.port, "/api/tags")[0]["models"] if item["name"] == MODEL
        )
        if model["digest"].removeprefix("sha256:") != manifest_hash:
            raise ValueError("Served model digest differs from the local manifest")
        out["model_details"] = model["details"]
        out["network_observations"]["ready"] = tcp_endpoints(process.pid)
        out["resident_before_cold"] = local_json(args.port, "/api/ps")[0]["models"]
        if out["resident_before_cold"]:
            raise RuntimeError("Expected a cold start without a resident model")
        out["runs"]["cold"] = measure(args.port, request, expected, evidence, "cold")
        out["runs"]["warm"] = measure(args.port, request, expected, evidence, "warm")
        out["network_observations"]["warm"] = tcp_endpoints(process.pid)
    finally:
        out["first_server_exit"] = stop_server(process)
    out["outage"] = unavailable(args.port, request)
    process = start_server(ollama, env, evidence, "recovery", args.port)
    try:
        if wait_ready(process, args.port) != out["server"]:
            raise ValueError("Ollama version changed during recovery")
        out["runs"]["recovered"] = measure(args.port, request, expected, evidence, "recovered")
        out["network_observations"]["recovered"] = tcp_endpoints(process.pid)
    finally:
        out["recovery_server_exit"] = stop_server(process)
    out["post_cleanup"] = unavailable(args.port, request)
    out["finished_utc"] = datetime.now(UTC).isoformat()
    out["snapshot_unchanged"] = sha_file(SNAP) == source_hash
    out["matches_all"] = all(item["matches_exactly"] for item in out["runs"].values())
    out["verified_model_during_runs"] = all(
        item["resident"] is not None and item["resident"]["digest"].removeprefix("sha256:") == manifest_hash
        for item in out["runs"].values()
    )
    out["loopback_only_at_samples"] = None
    if os.name == "nt":
        samples = out["network_observations"]
        checks = [
            ipaddress.ip_address(entry[side].rsplit(":", 1)[0].strip("[]")).is_loopback
            for rows in samples.values()
            for entry in rows
            for side in ("local", "remote")
            if side == "local" or entry["state"] != "LISTENING"
        ]
        out["loopback_only_at_samples"] = all(checks) and all(
            any(entry["local"] == host and entry["state"] == "LISTENING" for entry in rows)
            for rows in samples.values()
        )
    out["checks_ok"] = (
        out["matches_all"]
        and out["snapshot_unchanged"]
        and out["verified_model_during_runs"]
        and out["loopback_only_at_samples"] is not False
    )
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--question-file", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument(
        "--models", type=Path, default=Path(os.getenv("OLLAMA_MODELS") or Path.home() / ".ollama/models")
    )
    parser.add_argument("--port", type=int, default=11541)
    args = parser.parse_args()
    evidence = args.evidence.resolve()
    if evidence.is_relative_to(ROOT) or args.port <= 1024 or args.port > 65535 or args.port == 11434:
        parser.error("Use a private run folder outside Git and an isolated port other than 11434")
    evidence.mkdir(parents=True, exist_ok=True, mode=0o700)
    if {path.name for path in evidence.iterdir()} - {args.question_file.name}:
        parser.error("Use a new folder containing only the user question")
    started_at = datetime.now(UTC).isoformat()
    try:
        result = run(args, evidence)
    except EnvironmentBlocked as exc:
        cause = exc.__cause__
        result = {
            "status": "BLOCKED_ENV",
            "checks_ok": False,
            "exit_code": BLOCKED_ENV_EXIT,
            "phase": exc.phase,
            "reason_code": exc.reason_code,
            "model": MODEL,
            **exc.context,
            "error_type": type(cause).__name__ if cause is not None else type(exc).__name__,
            "errno": getattr(cause, "errno", None),
            "winerror": getattr(cause, "winerror", None),
            "detail": str(exc),
            "runs": {},
            "script_sha256": sha_file(Path(__file__)),
            "started_utc": started_at,
            "finished_utc": datetime.now(UTC).isoformat(),
        }
        save(evidence / "summary.json", result)
        print(f"BLOCKED_ENV [{exc.reason_code}] {exc}", file=sys.stderr)
        return BLOCKED_ENV_EXIT
    except Exception as exc:
        save(
            evidence / "error.json",
            {"utc": datetime.now(UTC).isoformat(), "type": type(exc).__name__, "detail": str(exc)},
        )
        raise
    save(evidence / "summary.json", result)
    return 0 if result["checks_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
