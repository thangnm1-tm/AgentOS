"""D02. Kiểm bản chụp Olist, giữ dữ liệu gốc ngoài Git. Không nghiệm thu sản phẩm."""

import argparse
import csv
import io
import json
import os
import re
import sys
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = (
    Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "AgentOS/sources/olist-20211001"
)
LOCK = ROOT / "verification/d02-olist.json"
URL = "https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce"
EXPECTED = "967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784"
MONTH = "2018-01"
REVIEW_RECORD = 41349  # CSV record, header = 1. Newlines inside a field stay in the record.
USE = {
    "orders": ("order_id", "order_status", "order_purchase_timestamp"),
    "order_items": ("order_id", "order_item_id", "price", "freight_value"),
    "order_payments": ("order_id", "payment_sequential", "payment_value"),
    "order_reviews": ("order_id", "review_id", "review_comment_message"),
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def frozen(path, data):
    if path.exists():
        check(path.read_bytes() == data, "Tệp đã có và khác nội dung. Không ghi đè.")
    else:
        with path.open("xb") as handle:
            handle.write(data)


def get_archive(folder, fetch):
    path = folder / "brazilian-ecommerce.zip"
    if path.exists():
        check(path.stat().st_size < 60_000_000, "Kích thước ZIP khác bản khóa")
        data = path.read_bytes()
    elif fetch:
        with urlopen(URL, timeout=90) as response:
            check(response.geturl().startswith("https://"), "Chuyển hướng ngoài HTTPS")
            data = response.read(60_000_000)
    else:
        raise ValueError("Thiếu bản chụp. Dùng --fetch để tải nguồn công khai đã khóa.")
    check(sha256(data).hexdigest() == EXPECTED, "ZIP khác SHA-256 đã khóa. Dừng trước khi đọc hoặc lưu.")
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        frozen(path, data)
        frozen(
            folder / "receipt.json",
            json.dumps(
                {"source": URL, "received_utc": datetime.now(UTC).isoformat(), "sha256": EXPECTED}
            ).encode(),
        )
    return data


def measure(data):
    files: dict[str, dict] = {}
    selected: dict[str, tuple[str, str, int]] = {}
    all_ids: set[str] = set()
    amounts: dict[str, Counter[str]] = {}
    witness = None
    with ZipFile(io.BytesIO(data)) as z:
        check(z.testzip() is None, "CRC lỗi")
        for table, cols in USE.items():
            name = f"olist_{table}_dataset.csv"
            raw = z.read(name)
            reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""), strict=True)
            check(set(cols) <= set(reader.fieldnames or []), name + " thiếu cột")
            n = negative = 0
            multiplicity: Counter[str] = Counter()
            unique: set[tuple[str, str]] = set()
            sums: Counter[str] = Counter()
            for record, row in enumerate(reader, 2):
                n += 1
                check(None not in row and None not in row.values(), name + " sai số trường")
                oid = row["order_id"]
                check(re.fullmatch("[a-f0-9]{32}", oid), name + " sai định dạng mã")
                if table == "orders":
                    check(oid not in all_ids and row["order_status"], "Đơn trùng hoặc thiếu trạng thái")
                    all_ids.add(oid)
                    stamp = row["order_purchase_timestamp"]
                    datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
                    if stamp.startswith(MONTH + "-"):
                        selected[oid] = (row["order_status"], stamp, record)
                else:
                    check(oid in all_ids, name + " không tìm thấy đơn gốc")
                if oid not in selected:
                    continue
                multiplicity[oid] += 1
                if table in ("order_items", "order_payments"):
                    key = (oid, row[cols[1]])
                    check(key not in unique and key[1], name + " thiếu hoặc lặp thứ tự")
                    unique.add(key)
                    for field in cols[2:]:
                        value = Decimal(row[field]) * 100
                        check(value.is_finite() and value == int(value), name + " có độ chính xác khác")
                        negative += int(value < 0)
                        sums[oid] += int(value)
                if table == "order_reviews" and record == REVIEW_RECORD:
                    text = row["review_comment_message"]
                    check(re.search(r"\bpor favor,\s+entreguem\b", text, re.IGNORECASE), "Cần rà lại A09")
                    witness = {
                        "csv_record": record,
                        "order_id": oid,
                        "message_sha256": sha256(text.encode()).hexdigest(),
                    }
            info = {
                "sha256": sha256(raw).hexdigest(),
                "rows": n,
                "period_rows": multiplicity.total(),
                "period_order_ids": len(multiplicity),
                "multi_row_orders": sum(v > 1 for v in multiplicity.values()),
            }
            if table in ("order_items", "order_payments"):
                info.update(negative_fields=negative, sum_times_100=sums.total())
                amounts[table] = sums
            files[name] = info
    check(selected and witness, "Thiếu kỳ hoặc trường hợp A09")
    items, payments = amounts["order_items"], amounts["order_payments"]
    common = items.keys() & payments.keys()
    matched = sum(items[k] == payments[k] for k in common)
    check(len(payments) == len(selected), "Thiếu thanh toán cho kỳ đã khóa")
    statuses = Counter(v[0] for v in selected.values())
    evidence = {
        "period_by_purchase_timestamp": MONTH,
        "timezone": "unspecified",
        "money_scale": 100,
        "currency_confirmation": False,
        "files": files,
        "orders": len(selected),
        "statuses": dict(sorted(statuses.items())),
        "missing_items": len(selected) - len(items),
        "missing_payments": len(selected) - len(payments),
        "comparable": len(common),
        "equal": matched,
        "unequal": len(common) - matched,
        "orders_without_item_sum_or_with_difference": len(selected) - matched,
        "a09_record_verified": True,
    }
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["order_id", "order_status", "order_purchase_timestamp", "source_record"])
    writer.writerows((oid, *fields) for oid, fields in selected.items())
    public_test = next(
        oid
        for oid in selected
        if oid in common and items[oid] == payments[oid] and selected[oid][0] == "delivered"
    )
    local = {"A09": witness, "M05": {"order_id": public_test, "source_record": selected[public_test][2]}}
    return evidence, {
        "orders-2018-01.csv": output.getvalue().encode(),
        "references.json": json.dumps(local, indent=2).encode(),
    }


def reconciliation_gaps(profile, *, approved_statuses, multi_item_rule, independent_report):
    """Check the observed input against the rules and report supplied by the owner."""
    multi = profile["files"]["olist_order_items_dataset.csv"]["multi_row_orders"]
    missing = set(profile["statuses"]) - set(approved_statuses)
    reasons = []
    if missing:
        reasons.append(f"unmapped_statuses={len(missing)}")
    if multi and not multi_item_rule:
        reasons.append(f"multi_item_orders_without_rule={multi}")
    if not profile["currency_confirmation"]:
        reasons.append("currency_unconfirmed")
    # A same-source SQL cross-check must never unlock financial processing.
    if not independent_report:
        reasons.append("independent_report_missing")
    return reasons


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source-dir", type=Path, default=DEFAULT)
    p.add_argument(
        "--check-financial-inputs",
        action="store_true",
        help="Kiểm điều kiện nhập tài chính của bản Olist hiện tại. Không ghi dữ liệu.",
    )
    p.add_argument("--fetch", action="store_true", help="Tải nếu thiếu. Từ chối bản khác SHA đã khóa.")
    p.add_argument("--prepare", action="store_true", help="Xuất bản chiếu phi tài chính riêng ngoài Git.")
    args = p.parse_args()
    folder = args.source_dir.resolve()
    check(not folder.is_relative_to(ROOT), "Chỉ dùng thư mục ngoài kho")
    result, local = measure(get_archive(folder, args.fetch))
    expected = json.loads(LOCK.read_bytes())
    check(
        expected["sha256"] == EXPECTED and expected["source"] == URL and expected["profile"] == result,
        "Khác biên bản D02",
    )
    check(
        expected["local_sha256"] == {name: sha256(buf).hexdigest() for name, buf in local.items()},
        "Sai bản chiếu",
    )
    if args.check_financial_inputs:
        # Only the public Olist export is available for this period.
        gaps = reconciliation_gaps(
            result, approved_statuses=(), multi_item_rule=None, independent_report=None
        )
        check(not gaps, "RECONCILIATION_BLOCKED " + " ".join(gaps))
        return
    if args.prepare:
        for name, buf in local.items():
            check((folder / name).resolve().parent == folder, "Đường dẫn ra ngoài vùng đã chọn")
            frozen(folder / name, buf)
    print(
        "D02_PROFILE_OK",
        "orders=",
        result["orders"],
        "equal=",
        result["equal"],
        "unequal=",
        result["unequal"],
        "missing_items=",
        result["missing_items"],
    )
    print("D02 BLOCKED_DATA • Chưa xác nhận V và tiền tệ. Không nghiệm thu tự động.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, csv.Error, ArithmeticError) as e:
        print("D02_INPUT_BLOCKED", e if type(e) is ValueError else type(e).__name__, file=sys.stderr)
        sys.exit(2)
