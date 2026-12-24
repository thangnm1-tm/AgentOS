"""Kiểm tra danh mục và hồ sơ AgentOS. Không chạy thay cho bài kiểm thử sản phẩm."""

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

import releases
import render_plan

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "docs/plan.json"
SNAP = ROOT / "data/public/fastapi-releases.json"
PHASES = ("prepare", "implement", "test", "negative", "evidence", "rollback")
RESULTS = ("input", "positive", "negative", "regression")
FIRST_RELEASE_P1 = {"W6.3", "W6.4", "W7.4"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def no_duplicate(pairs):
    out = {}
    for key, value in pairs:
        require(key not in out, "Khóa JSON trùng")
        out[key] = value
    return out


def load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=no_duplicate)


def digest(path):
    with path.open("rb") as f:
        return sha256(f.read()).hexdigest()


def filled(obj, keys):
    for key in keys:
        x = obj[key]
        require(
            type(x) is str
            and x.strip().lower() not in {"", "n/a", "null", "unknown", "todo", "tbd", "...", "chưa có"},
            "Thiếu trường " + key,
        )


def catalog():
    plan = load(PLAN)
    steps = {x["id"]: x for x in plan["steps"]}
    cases = {x["id"]: x for x in plan["cases"]}
    mandatory = {f"W{w}.{n}" for w in range(1, 9) for n in range(1, 6)}
    mandatory |= {"D01", "D02", "D03"} | {f"X{i:02d}" for i in range(1, 13)}
    require(set(steps) == mandatory and len(steps) == len(plan["steps"]), "Danh mục bước sai")
    require(
        set(cases) == {f"{c}{n:02d}" for c in "RTAMCU" for n in range(1, 11)}
        and len(cases) == len(plan["cases"]),
        "Danh mục ca sai",
    )
    text = (ROOT / "AgentOS-Implementation-Plan.md").read_text("utf-8")
    require(text == render_plan.content(), "Markdown sai phiên bản")
    visited: set[str] = set()
    for k, x in steps.items():
        filled(x, ("name", *PHASES))
        require(set(x["requires"]) <= visited, k + " phụ thuộc sai thứ tự hoặc tạo vòng")
        require(
            x["priority"] == ("P2" if k.startswith("X") else "P1" if k in FIRST_RELEASE_P1 else "P0"),
            k + " sai mức ưu tiên",
        )
        require(all(x[s] in text for s in PHASES) and x["name"] in text, k + " lệch bản đọc")
        visited.add(k)
    for k, x in cases.items():
        filled(x, ("check", "step"))
        require(x["step"] in steps and x["check"] in text, k + " thiếu liên kết")
    for k, x in {**steps, **cases}.items():
        require(x["sources"] and set(x["sources"]) <= set(plan["sources"]), k + " sai nguồn")
    require(
        {k for k, x in cases.items() if x["step"] in FIRST_RELEASE_P1} == {"M06", "M07", "M08", "U05"},
        "Danh mục P1 lệch",
    )
    require(digest(SNAP) == plan["public_sha256"], "Sai digest bản chụp")
    count = releases.verify(load(SNAP))
    for f in ("AGENTS.md", "README.md", "docs/EVIDENCE.md", "AgentOS-Implementation-Plan.md", "CHANGELOG.md"):
        path = ROOT / f
        body = path.read_text("utf-8")
        for link in re.findall(r"\]\(([^)]+)\)", body):
            if link.startswith("#"):
                require('id="' + link[1:] + '"' in body, f + " sai neo " + link)
            elif not link.startswith("https://"):
                require((path.parent / link).is_file(), f + " thiếu liên kết " + link)
    print(f"CATALOG_OK steps={len(steps)} cases={len(cases)} public_rows={count}")
    print("plan_sha256=" + digest(PLAN))
    return steps, cases


def artifact(base, row):
    filled(row, ("path", "sha256"))
    file = (base / row["path"]).resolve(strict=True)
    require(
        not Path(row["path"]).is_absolute()
        and file.is_relative_to(base)
        and file.is_file()
        and file.stat().st_size > 0,
        "Tệp ngoài phạm vi hoặc rỗng",
    )
    require(digest(file) == row["sha256"], "Sai digest bằng chứng")
    return row["sha256"]


def utc(value):
    out = datetime.fromisoformat(value)
    require(out.tzinfo is not None and out.utcoffset() is not None, "Thiếu múi giờ")
    return out


def record(base, key, item, revision, plan_hash, known):
    path = (base / (key + ".json")).resolve(strict=True)
    require(path.is_relative_to(base), "Hồ sơ nằm ngoài thư mục")
    r = load(path)
    filled(
        r,
        (
            "id",
            "run_id",
            "revision",
            "plan_sha256",
            "operator",
            "reviewer",
            "reviewed_at",
            "environment",
            "status",
            "review_note",
        ),
    )
    require(
        r["id"] == key and r["revision"] == revision and r["plan_sha256"] == plan_hash,
        "Sai mã hoặc phiên bản",
    )
    require(r["operator"].strip().casefold() != r["reviewer"].strip().casefold(), "Chưa rà độc lập")
    require(r["status"] == "PASS", "Chưa đạt")
    start, end, review = [utc(r[x]) for x in ("started_at", "ended_at", "reviewed_at")]
    require(start <= end <= review <= datetime.now(UTC), "Mốc giờ sai")
    require(set(item["sources"]) <= set(r["sources"]) <= known, "Thiếu nguồn hoặc sai loại")
    for name, source in r["sources"].items():
        filled(source, ("origin", "permission_ref", "collected_at", "transform", "retention"))
        require(utc(source["collected_at"]) <= review, "Nguồn sau thời điểm rà")
        if name == "G":
            require(artifact(base, source) == digest(SNAP), "Khác bản chụp công khai đã khóa")
        else:
            artifact(base, source)
    needed = RESULTS if "priority" in item else ("test",)
    require(set(r["results"]) == set(needed), "Sai danh mục phép kiểm")
    for kind in needed:
        test = r["results"][kind]
        filled(test, ("command", "expected", "observed", "oracle_ref", "status"))
        require(
            test["status"] == "PASS" and type(test["exit_code"]) is int and test["exit_code"] == 0,
            "Kết quả runner chưa đạt",
        )
        artifact(base, test)
    return True


def review(path, enabled, revision, steps, cases):
    base = path.resolve()
    ids = {k for k, x in steps.items() if x["priority"] == "P0"}
    ids.update(FIRST_RELEASE_P1)
    require(set(enabled) <= set(steps), "ID bật thêm không hợp lệ")
    ids.update(enabled)
    while True:
        more = {need for k in ids for need in steps[k]["requires"]} - ids
        if not more:
            break
        ids.update(more)
    tasks = {k: x for k, x in steps.items() if k in ids}
    tests = {k: x for k, x in cases.items() if x["step"] in ids}
    ph = digest(PLAN)
    known = set(load(PLAN)["sources"])
    issues = []
    for k, item in {**tasks, **tests}.items():
        try:
            record(base, k, item, revision, ph, known)
        except FileNotFoundError:
            issues.append(k + " thiếu hồ sơ hoặc tệp minh chứng")
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as e:
            issues.append(k + " " + (str(e) if type(e) is ValueError else type(e).__name__))
    print(f"REVIEW steps={len(tasks)} cases={len(tests)} incomplete={len(issues)}")
    if issues:
        for issue in issues:
            print(issue)
        print("RELEASE_BLOCKED")
        return 2
    print("EVIDENCE_STRUCTURE_OK • Cần xác minh nguồn và quyết định phát hành của người có quyền.")
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review", type=Path)
    p.add_argument("--revision")
    p.add_argument(
        "--enable", nargs="+", default=[], help="Bổ sung vào bản đầu đã có 40 việc P0 và W6.3, W6.4, W7.4"
    )
    args = p.parse_args()
    if args.review and not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", args.revision or ""):
        p.error("Cần --revision với commit hoặc digest thật của bản mã đang xét")
    if not args.review and (args.revision or args.enable):
        p.error("Thiếu --review")
    steps, cases = catalog()
    if args.review:
        return review(args.review, args.enable, args.revision, steps, cases)
    print("DOCUMENT_CHECK_ONLY • Chưa kết luận về sản phẩm.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as err:
        print("CHECK_BLOCKED", err, file=sys.stderr)
        sys.exit(2)
