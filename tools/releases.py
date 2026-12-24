"""Chụp và kiểm tra metadata công khai. Chỉ đọc API chính thức, không dùng token."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.request import Request, urlopen
from urllib.error import URLError

ROOT = Path(__file__).resolve().parents[1]
SNAP = ROOT / "data/public/fastapi-releases.json"
BASE = "https://api.github.com/repos/fastapi/fastapi/releases"
PAGE = BASE + "?per_page=5"
URL = "https://github.com/fastapi/fastapi/releases/tag/"
FIELDS = ("id","tag_name","published_at","html_url","draft","prerelease")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(url):
    request = Request(url, headers={"Accept":"application/vnd.github+json",
                                     "User-Agent":"AgentOS-source-check"})
    with urlopen(request, timeout=20) as r:
        require(r.status == 200 and r.geturl() == url, "Phản hồi API ngoài phạm vi")
        data = r.read(4_000_001)
        require(len(data) <= 4_000_000, "Phản hồi quá lớn")
        return json.loads(data), sha256(data).hexdigest(), r.headers.get("Date")


def select(row):
    require(type(row["id"]) is int and row["id"] > 0, "ID sai kiểu")
    require(row["html_url"] == URL + row["tag_name"], "Sai liên kết")
    require(row["draft"] is False and type(row["prerelease"]) is bool, "Cờ không hợp lệ")
    require(datetime.fromisoformat(row["published_at"]).tzinfo, "Thiếu múi giờ")
    return {k:row[k] for k in FIELDS}


def verify(payload, online=False):
    require(payload["source"] == PAGE, "Nguồn không khớp")
    rows = payload["rows"]
    require(len(rows) == 5 and len(set(x["id"] for x in rows)) == 5, "Thiếu hoặc trùng ID")
    for x in rows:
        require(select(x) == x, "Trường ngoài danh sách được phép")
        if online:
            other = select(read(BASE + "/" + str(x["id"]))[0])
            require(other == x, "Khác nguồn tại release " + str(x["id"]))
    return len(rows)


def capture():
    rows, digest, server_date = read(PAGE)
    payload = {"source": PAGE, "observed_utc":datetime.now(timezone.utc).isoformat(),
               "server_date":server_date, "raw_response_sha256":digest,
               "rows":[select(row) for row in rows]}
    verify(payload, True)
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("check","online","capture"))
    parser.add_argument("--out",type=Path,help="Tệp mới khi capture")
    args = parser.parse_args()
    if args.mode == "capture":
        if args.out is None or args.out.suffix.lower() != ".json":
            parser.error("Chọn tệp JSON mới qua --out")
        if args.out.exists():
            raise FileExistsError("Tệp đích đã có, không ghi đè")
        payload = capture()
        with args.out.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(payload,f,ensure_ascii=False,indent=2)
            f.write("\n")
    else:
        require(args.out is None, "Chỉ capture nhận --out")
        payload = json.loads(SNAP.read_bytes())
        verify(payload,args.mode == "online")
    print(json.dumps({"check":args.mode,"records":len(payload["rows"]),
                      "checked_at":datetime.now(timezone.utc).isoformat(),
                      "compared_with_github":args.mode != "check"}))


if __name__ == "__main__":
    try:
        main()
    except (OSError,URLError,ValueError,TypeError,KeyError) as e:
        print("Không xác nhận được nguồn:",e,file=sys.stderr)
        sys.exit(2)
