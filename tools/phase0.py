"""Giai đoạn 0 trên Windows. Chỉ kiểm đầu vào, không cấp PASS hoặc quyền nhập đơn."""

import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

import d02
import releases

ROOT = releases.ROOT
ALPINE = "alpine@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e"
ACL = r"""
$ErrorActionPreference = 'Stop'
$p = Get-Acl -LiteralPath $env:AGENTOS_RUN_DIR
$me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$allowed = @($me, 'S-1-5-32-544', 'S-1-5-18')
if ($p.GetOwner([Security.Principal.SecurityIdentifier]).Value -notin $allowed) {exit 2}
$allowed += 'S-1-3-4'  # OWNER RIGHTS, sau khi kiểm tra chủ sở hữu
$rules = $p.GetAccessRules($true,$true,[System.Security.Principal.SecurityIdentifier])
$extra = @($rules | Where-Object {$_.AccessControlType -eq 'Allow' -and $_.IdentityReference.Value -notin $allowed})
if ($extra.Count -or !$rules.Count -or !$p.AreAccessRulesProtected) {exit 2}
'ACL_PRIVATE'
"""
READ_ONLY = """
set -eu
test "$(id -u)" -eq 65534
cat /etc/alpine-release
sha256sum /source.json
if (exec 3>>/source.json) 2>/tmp/open-error; then exit 4; fi
grep -Ei 'read-only file system|permission denied' /tmp/open-error
sha256sum /source.json
"""


def now():
    return datetime.now(UTC).isoformat()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write(path, obj):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(obj, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def process(*args, **kwargs):
    return subprocess.run(
        args,
        check=False,
        cwd=ROOT,
        timeout=100,
        capture_output=True,
        encoding="utf8",
        errors="replace",
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **kwargs},
    )


def output(*args):
    proc = process(*args)
    proc.check_returncode()
    return proc.stdout.strip()


def local_tcp(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            return True
    except OSError:
        return False


class Audit:
    def __init__(self):
        require(
            os.name == "nt" and sys.version_info >= (3, 13) and sys.prefix != sys.base_prefix,
            "Cần Windows và Python cô lập có hỗ trợ ACL",
        )
        base = Path(os.environ["LOCALAPPDATA"]) / "AgentOS" / "evidence"
        require(not base.resolve().is_relative_to(ROOT), "Bằng chứng phải ở ngoài repo")
        base.mkdir(parents=True, exist_ok=True)
        self.run_id = datetime.now(UTC).strftime("G0-%Y%m%dT%H%M%S%fZ")
        self.folder = base / self.run_id
        self.folder.mkdir(mode=0o700)
        require(self.acl(), "ACL không đạt, chưa ghi log")
        self.revision = output("git", "rev-parse", "HEAD")
        self.actual: list[dict] = []
        self.summary = {
            "run_id": self.run_id,
            "started_utc": now(),
            "revision": self.revision,
            "plan_sha256": digest(ROOT / "docs/plan.json"),
            "tool_sha256": {
                k: digest(ROOT / "tools" / k)
                for k in ("phase0.py", "d02.py", "d02_sql.py", "d02_sql.py.lock", "releases.py")
            },
            "scope": "D01, D03 và phần kỹ thuật D02. Không có PASS hoặc ca sản phẩm.",
            "runs": self.actual,
        }
        write(
            self.folder / "plan.json",
            {
                **self.summary,
                "expected": {
                    "D01": "Khớp danh sách và từng ID, từ chối ghi đè, hash không đổi.",
                    "D03": "ACL giới hạn, log đọc lại đúng, nobody đọc được nhưng mở ghi bị từ chối.",
                    "D02": "Khớp bản chiếu và SQL. Chặn đối soát nếu thiếu xác nhận và V.",
                },
            },
        )
        print(self.run_id, flush=True)

    def acl(self):
        p = process(
            "pwsh", "-NoProfile", "-NonInteractive", "-Command", ACL, AGENTOS_RUN_DIR=str(self.folder)
        )
        return p.returncode == 0 and p.stdout.strip() == "ACL_PRIVATE"

    def run(self, key, args, expected, needle):
        started = now()
        cmd = [sys.executable, "-X", "utf8", "-B", *args] if args[0].endswith(".py") else args
        p = process(*cmd)
        ok = p.returncode == expected and needle in p.stdout + p.stderr
        event = {
            "key": key,
            "started_utc": started,
            "ended_utc": now(),
            "args": args,
            "expected_exit": expected,
            "exit": p.returncode,
            "condition_met": ok,
        }
        log = self.folder / (key + ".json")
        write(log, {**event, "stdout": p.stdout, "stderr": p.stderr})
        self.actual.append({**event, "log_sha256": digest(log)})
        require(ok, key + " sai điều kiện, xem log riêng")
        return p.stdout

    def d01(self):
        source = releases.SNAP
        plan = json.loads((ROOT / "docs/plan.json").read_bytes())
        snapshot = json.loads(source.read_bytes())
        require(digest(source) == plan["public_sha256"], "D01 sai hash")
        stamp = datetime.fromisoformat(snapshot["observed_utc"])
        require(stamp.tzinfo and stamp <= datetime.now(UTC), "D01 sai thời điểm")
        self.run("D01-input", ["tools/releases.py", "check"], 0, '"records": 5')
        live, raw, server = releases.read(releases.PAGE)
        fields = [releases.select(row) for row in live]
        write(self.folder / "list.json", {"rows": fields, "raw_response_sha256": raw, "server_date": server})
        require(fields == snapshot["rows"], "Danh sách mới khác bản khóa, cần rà riêng")
        online = ["tools/releases.py", "online"]
        overwrite = ["tools/releases.py", "capture", "--out", "data/public/fastapi-releases.json"]
        for suffix in ("", "-regression"):
            self.run("D01-online" + suffix, online, 0, '"compared_with_github": true')
            self.run("D01-denied" + suffix, overwrite, 2, "không ghi đè")
            require(digest(source) == plan["public_sha256"], "Nguồn bị thay đổi")
        self.summary["D01"] = {
            "state": "REVIEW",
            "snapshot_sha256": digest(source),
            "observed_utc": snapshot["observed_utc"],
            "list_checked_server_date": server,
            "list_raw_sha256": raw,
            "same_raw_bytes": raw == snapshot["raw_response_sha256"],
            "verified_ids": [r["id"] for r in fields],
            "fields": list(releases.FIELDS),
            "scope": "Metadata phát hành FastAPI công khai cho báo cáo kỹ thuật.",
        }
        print("D01 REVIEW", flush=True)

    def d03(self):
        require(
            not os.getenv("DOCKER_HOST") and output("docker", "context", "show") == "desktop-linux",
            "Chỉ dùng Docker Desktop Linux cục bộ",
        )
        require(
            output(
                "docker", "context", "inspect", "desktop-linux", "--format", "{{.Endpoints.docker.Host}}"
            ).startswith("npipe://"),
            "Không gắn tệp vào Docker từ xa",
        )
        docker = output("docker", "version", "--format", "{{.Client.Version}}/{{.Server.Version}}")
        pg_images = output("docker", "image", "ls", "postgres", "--format", "{{.Tag}}").splitlines()
        model = process("ollama", "--version") if shutil.which("ollama") else None
        ver = re.search(r"\b\d+\.\d+\.\d+\b", model.stdout + model.stderr) if model else None
        env = {
            "python": platform.python_version(),
            "isolated": True,
            "git": output("git", "--version"),
            "uv": output("uv", "--version"),
            "docker_client_server": docker,
            "compose": output("docker", "compose", "version", "--short"),
            "postgres_client_present": bool(shutil.which("psql")),
            "postgres_local_image_versions": [v for v in pg_images if re.fullmatch(r"[0-9.]+", v)],
            "localhost_5432_tcp": local_tcp(5432),
            "project_db_verified": False,
            "ollama_client": ver.group() if ver else None,
            "localhost_11434_tcp": local_tcp(11434),
            "inference_verified": False,
            "postgres_process": process("tasklist", "/FI", "IMAGENAME eq postgres.exe", "/NH")
            .stdout.lower()
            .find("postgres.exe")
            >= 0,
            "ollama_process": process("tasklist", "/FI", "IMAGENAME eq ollama.exe", "/NH")
            .stdout.lower()
            .find("ollama.exe")
            >= 0,
        }
        require(self.acl(), "ACL thay đổi")
        write(self.folder / "environment.json", env)
        work = self.folder / "workspace"
        work.mkdir()
        src = work / "release.json"
        with src.open("xb") as f:
            f.write(releases.SNAP.read_bytes())
        expected = digest(releases.SNAP)
        attempts = []
        for suffix in ("", "-regression"):
            log = self.folder / ("D01-online" + suffix + ".json")
            mirror = work / log.name
            with mirror.open("xb") as f:
                f.write(log.read_bytes())
            require(digest(mirror) == digest(log) and digest(src) == expected, "Đọc lại log hoặc nguồn sai")
            p = process(
                "docker",
                "run",
                "--rm",
                "--network=none",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--user=nobody",
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,size=1m",
                "--mount",
                f"type=bind,source={src},target=/source.json,readonly",
                ALPINE,
                "sh",
                "-c",
                READ_ONLY,
            )
            write(
                self.folder / ("readonly" + suffix + ".json"),
                {"exit": p.returncode, "out": p.stdout, "err": p.stderr},
            )
            require(
                p.returncode == 0
                and p.stdout.count(expected) == 2
                and digest(src) == expected
                and digest(releases.SNAP) == expected
                and self.acl(),
                "Lỗi thử quyền chỉ đọc, xem log riêng",
            )
            attempts.append(
                {
                    "utc": now(),
                    "write_read_log": digest(mirror),
                    "uid": 65534,
                    "image": ALPINE,
                    "alpine": p.stdout.splitlines()[0],
                    "denied": True,
                    "probe_exit": p.returncode,
                    "source_after": digest(src),
                }
            )
        self.summary["D03"] = {
            "state": "REVIEW",
            "environment": env,
            "attempts": attempts,
            "acl": "Windows private directory, protected DACL. Docker nobody on a read-only copy.",
        }
        print("D03 REVIEW", flush=True)

    def d02(self):
        report = json.loads(d02.LOCK.read_bytes())
        require(digest(d02.DEFAULT / "brazilian-ecommerce.zip") == report["sha256"], "D02 sai nguồn")
        for key, value in report["local_sha256"].items():
            require(digest(d02.DEFAULT / key) == value, "D02 bản chiếu không khớp")
        profile = report["profile"]
        checks = ["tools/d02.py", "--prepare"]
        sql = ["uv", "run", "--locked", "--script", "tools/d02_sql.py"]
        self.run("D02-python", checks, 0, "D02_PROFILE_OK")
        self.run("D02-sql", sql, 0, "D02_SQL_OK")
        self.run("D02-repo-denied", ["tools/d02.py", "--source-dir", "data"], 2, "ngoài kho")
        self.run(
            "D02-missing",
            ["tools/d02.py", "--source-dir", str(self.folder / "no-source")],
            2,
            "Thiếu bản chụp",
        )
        self.actual[-1]["args"][-1] = "<private-run>/no-source"
        # No status mapping or verified independent report was supplied for this snapshot.
        unmapped = sorted(profile["statuses"])
        multi = profile["files"]["olist_order_items_dataset.csv"]["multi_row_orders"]
        require(unmapped and multi > 0 and not profile["currency_confirmation"], "Cần rà lại điều kiện D02")
        for suffix in ("", "-regression"):
            self.run(
                "D02-financial" + suffix,
                ["tools/d02.py", "--check-financial-inputs"],
                2,
                f"RECONCILIATION_BLOCKED unmapped_statuses={len(unmapped)} multi_item_orders_without_rule={multi} currency_unconfirmed independent_report_missing",
            )
        self.run("D02-regression", checks, 0, "D02_PROFILE_OK")
        self.run("D02-sql-regression", sql, 0, "D02_SQL_OK")
        self.summary["D02"] = {
            "state": "BLOCKED_DATA",
            "profile_sha256": digest(d02.LOCK),
            "period": profile["period_by_purchase_timestamp"],
            "orders": profile["orders"],
            "status_counts": profile["statuses"],
            "statuses_without_approved_rules": unmapped,
            "multi_item_orders": multi,
            "equal": profile["equal"],
            "unequal": profile["unequal"],
            "missing_items": profile["missing_items"],
            "independent_report_supplied": False,
            "financial_import_allowed": False,
        }
        print("D02 BLOCKED_DATA", flush=True)

    def execute(self):
        for name in ("D01", "D03", "D02"):
            try:
                getattr(self, name.lower())()
            except (ValueError, KeyError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
                print(name, "ERROR", type(exc).__name__, flush=True)
                write(self.folder / (name + "-error.json"), {"reason": str(exc)})
                self.summary[name] = {"state": "ERROR", "type": type(exc).__name__}
        self.summary["ended_utc"] = now()
        write(self.folder / "summary.json", self.summary)
        if any(self.summary[key]["state"] == "ERROR" for key in ("D01", "D03", "D02")):
            return 1
        print("PHASE0_CHECKS_OK • D01/D03 REVIEW • D02 BLOCKED_DATA • RELEASE_BLOCKED")
        return 2


if __name__ == "__main__":
    sys.exit(Audit().execute())
