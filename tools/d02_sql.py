# /// script
# requires-python = "==3.15.3"
# dependencies = ["duckdb==2.0.1", "fsspec==2026.9.0"]
# ///
"""Tính lại từ CSV gốc bằng DuckDB. So kỹ thuật cùng nguồn, không thay chứng từ V."""

import argparse
import io
import json
import sys
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import duckdb
from d02 import DEFAULT, LOCK, ROOT


def verify(folder: Path):
    if folder.resolve().is_relative_to(ROOT):
        raise ValueError("Chỉ đọc nguồn ngoài Git")
    manifest = json.loads(LOCK.read_bytes())
    profile = manifest["profile"]
    raw = (folder / "brazilian-ecommerce.zip").read_bytes()
    if sha256(raw).hexdigest() != manifest["sha256"]:
        raise ValueError("Sai bản chụp")
    local = {name: (folder / name).read_bytes() for name in manifest["local_sha256"]}
    for name, buf in local.items():
        if sha256(buf).hexdigest() != manifest["local_sha256"][name]:
            raise ValueError("Bản chiếu đã thay đổi")
    refs = json.loads(local["references.json"])
    with duckdb.connect(":memory:") as db, ZipFile(io.BytesIO(raw)) as z:
        for table in ("orders", "order_items", "order_payments", "order_reviews"):
            buf = z.read(f"olist_{table}_dataset.csv")
            db.read_csv(io.BytesIO(buf), header=True, all_varchar=True).create_view(table)
        db.read_csv(io.BytesIO(local["orders-2018-01.csv"]), header=True, all_varchar=True).create_view(
            "projection"
        )
        db.execute("""
            CREATE TEMP TABLE cohort AS
            SELECT order_id, order_status, order_purchase_timestamp FROM orders
            WHERE order_purchase_timestamp >= '2018-01-01 00:00:00'
              AND order_purchase_timestamp < '2018-02-01 00:00:00'
        """)
        delta = db.execute("""
            SELECT count(*) FROM (
              (SELECT * FROM cohort EXCEPT ALL SELECT * EXCLUDE(source_record) FROM projection)
              UNION ALL
              (SELECT * EXCLUDE(source_record) FROM projection EXCEPT ALL SELECT * FROM cohort)
            )
        """).fetchall()[0][0]
        statuses = dict(db.execute("SELECT order_status, count(*) FROM cohort GROUP BY 1").fetchall())
        if delta or statuses != profile["statuses"]:
            raise ValueError("Sai tập đơn, ngày mua hoặc trạng thái")
        row = db.execute("""
            WITH goods AS (
                SELECT order_id, sum(price::DECIMAL(18,2) + freight_value::DECIMAL(18,2)) AS g
                FROM order_items GROUP BY 1
            ), pay AS (
                SELECT order_id, sum(payment_value::DECIMAL(18,2)) AS p
                FROM order_payments GROUP BY 1
            )
            SELECT count(*),count(DISTINCT order_id),countif(g IS NULL),countif(p IS NULL),
                   countif(g=p),countif(g<>p),sum(g)*100,sum(p)*100
            FROM cohort LEFT JOIN goods USING(order_id) LEFT JOIN pay USING(order_id)
        """).fetchall()[0]
        files = profile["files"]
        compare = (
            profile["orders"],
            profile["orders"],
            profile["missing_items"],
            profile["missing_payments"],
            profile["equal"],
            profile["unequal"],
            files["olist_order_items_dataset.csv"]["sum_times_100"],
            files["olist_order_payments_dataset.csv"]["sum_times_100"],
        )
        if row != compare:
            raise ValueError("Sai số lượng hoặc tổng tiền kỹ thuật")
        exact = db.execute(
            "SELECT count(*) FROM cohort WHERE order_id=?", [refs["M05"]["order_id"]]
        ).fetchall()[0][0]
        review = db.execute(
            """
            SELECT count(*) FROM order_reviews JOIN cohort USING (order_id)
            WHERE order_id=? AND sha256(review_comment_message)=?
        """,
            [refs["A09"]["order_id"], refs["A09"]["message_sha256"]],
        ).fetchall()[0][0]
        if (exact, review) != (1, 1):
            raise ValueError("Không xác nhận được tài liệu hoặc mã gốc")
        print(
            f"D02_SQL_OK Python={sys.version.split()[0]} DuckDB={duckdb.__version__} orders={row[0]} delta={delta} equal={row[4]} unequal={row[5]} missing_items={row[2]} A09_source={review} M05_source={exact}"
        )


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--source-dir", type=Path, default=DEFAULT)
    try:
        verify(args.parse_args().source_dir)
    except (OSError, ValueError, KeyError, duckdb.Error) as exc:
        print("D02_SQL_BLOCKED", str(exc) if type(exc) is ValueError else type(exc).__name__, file=sys.stderr)
        sys.exit(2)
