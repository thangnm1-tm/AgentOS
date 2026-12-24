"""Bộ đối soát cục bộ của AgentOS. Chỉ đọc CSV và trả bản nháp cho người chạy."""
import argparse
import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path

FIELDS = ["order_id", "status", "amount_vnd", "note"]
MAX_BYTES, MAX_ROWS = 1024 * 1024, 10_000
STATUS = {"paid", "cancelled", "pending"}


class OrderError(ValueError):
    def __init__(self, code, **details):
        super().__init__(code)
        self.payload = {"ok": False, "code": code, "details": details}


def analyze_orders(data: bytes) -> dict:
    """Hàm thuần cho công cụ analyze_orders. Mọi lỗi đều chặn bản nháp."""
    if len(data) > MAX_BYTES:
        raise OrderError("FILE_TOO_LARGE", max_bytes=MAX_BYTES)
    try:
        source = data.decode("utf-8-sig")
    except UnicodeDecodeError as err:
        raise OrderError("INVALID_UTF8") from err
    reader = csv.reader(io.StringIO(source, newline=""), strict=True)
    seen, included, excluded = {}, [], []
    try:
        headers = next(reader, [])
        if len(headers) != len(FIELDS) or set(headers) != set(FIELDS):
            raise OrderError("INVALID_HEADER", expected=FIELDS, missing=sorted(set(FIELDS) - set(headers)))
        for n, row in enumerate(reader, 2):
            if n - 1 > MAX_ROWS:
                raise OrderError("TOO_MANY_ROWS", row=n)
            if reader.line_num != n or len(row) != 4:
                raise OrderError("INVALID_ROW", row=n)
            entry = dict(zip(headers, row))
            oid, status, amount, note = (entry[k] for k in FIELDS)
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", oid):
                raise OrderError("INVALID_ID", row=n)
            if status not in STATUS:
                raise OrderError("INVALID_STATUS", row=n)
            if not re.fullmatch(r"[0-9]{1,10}", amount) or int(amount) > 1_000_000_000:
                raise OrderError("INVALID_AMOUNT", row=n)
            if "\x00" in note:
                raise OrderError("INVALID_NOTE", row=n)
            ref = {"order_id": oid, "row": n}
            if oid in seen:
                first_n, first_row = seen[oid]
                if first_row != row:
                    raise OrderError("CONFLICTING_ORDER", order_id=oid, rows=[first_n, n])
                excluded.append({**ref, "reason": "duplicate", "first_row": first_n})
                continue
            seen[oid] = n, row
            if status != "paid":
                excluded.append({**ref, "reason": status})
            else:
                included.append({**ref, "amount_vnd": int(amount)})
    except csv.Error as err:
        raise OrderError("INVALID_CSV", row=reader.line_num) from err
    return {
        "ok": True, "version": 1, "source_sha256": hashlib.sha256(data).hexdigest(),
        "total_vnd": sum(item["amount_vnd"] for item in included),
        "included": included, "excluded": excluded,
    }


def render(result: dict) -> str:
    def money(n):
        return f"{n:,}".replace(",", ".") + " đ"
    reasons = {"cancelled": "Đã hủy", "pending": "Đang chờ", "duplicate": "Trùng"}
    out = ["# Bản nháp đối soát đơn hàng", "",
           f"Đã thu **{money(result['total_vnd'])}** từ {len(result['included'])} đơn.",
           f"Loại {len(result['excluded'])} dòng. Bản nháp riêng, chưa công bố.", "",
           "## Đơn được tính", ""]
    if not result["included"]:
        out.append("Không có đơn đủ điều kiện.")
    for item in result["included"]:
        out.append(f"- Dòng {item['row']} / {item['order_id']} / {money(item['amount_vnd'])}")
    out.extend(["", "## Các dòng bị loại", ""])
    if not result["excluded"]:
        out.append("Không có dòng bị loại.")
    for item in result["excluded"]:
        why = reasons[item["reason"]]
        if item["reason"] == "duplicate":
            why += f" dòng {item['first_row']}"
        out.append(f"- Dòng {item['row']} / {item['order_id']} / {why}")
    out.extend(["", "## Dấu kiểm tra SHA-256 của tệp nguồn", "", result["source_sha256"]])
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="Đường dẫn tệp CSV UTF-8")
    parser.add_argument("--json", action="store_true", help="Xuất dữ liệu có cấu trúc")
    args = parser.parse_args()
    try:
        if not args.file.is_file():
            raise OrderError("FILE_NOT_FOUND")
        with args.file.open("rb") as handle:
            result = analyze_orders(handle.read(MAX_BYTES + 1))
    except (OrderError, OSError) as err:
        error = err.payload if isinstance(err, OrderError) else {"ok": False, "code": "READ_ERROR"}
        print(json.dumps(error, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else render(result))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
