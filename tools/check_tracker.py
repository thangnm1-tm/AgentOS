"""Đối chiếu bản Excel công khai 2.1 với danh mục gốc. Chỉ đọc, không chạy ca sản phẩm."""

import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from check import PLAN, ROOT, digest, load, require

BOOK = ROOT / "outputs/01a2a6da-623f-7971-93e9-194eb37f8aac/AgentOS-2.1-Tien-do.xlsx"
SHEETS = [
    "Tổng quan",
    "1 Nền tảng",
    "2 Lõi AI",
    "3 Mở rộng",
    "Kiểm bước",
    "Ca kiểm thử",
    "Sổ lỗi",
    "Hướng dẫn",
]


def read_sheets(path: Path):
    with ZipFile(path) as archive:
        require(archive.testzip() is None, "Tệp Excel hỏng")
        require(
            not any(
                n.startswith(("xl/externalLinks/", "xl/vbaProject", "xl/embeddings/"))
                for n in archive.namelist()
            ),
            "Có liên kết hoặc đối tượng ngoài phạm vi",
        )
        root = ET.fromstring(archive.read("xl/workbook.xml"))
        require([s.get("name") for s in root.findall(".//{*}sheet")] == SHEETS, "Sai trang")
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared = ["".join(s.itertext()) for s in ET.fromstring(archive.read("xl/sharedStrings.xml"))]
        for i, name in enumerate(SHEETS, 1):
            xml = ET.fromstring(archive.read(f"xl/worksheets/sheet{i}.xml"))
            values, formulas = {}, set()
            for cell in xml.findall(".//{*}c"):
                addr, kind = cell.attrib["r"], cell.get("t")
                require(kind != "e", f"Lỗi tại {name} {addr}")
                if cell.find("{*}f") is not None:
                    require("#REF!" not in cell.findtext("{*}f", ""), f"Sai tham chiếu {name} {addr}")
                    formulas.add(addr)
                v = cell.findtext("{*}v", "")
                values[addr] = shared[int(v)] if kind == "s" else v
            if 2 <= i <= 7:
                require(xml.find(".//{*}dataValidation") is not None, name + " thiếu kiểm tra nhập")
                require(xml.find(".//{*}pane") is not None, name + " thiếu cố định hàng")
            yield values, formulas


def verify(path=BOOK):
    plan = load(PLAN)
    steps = {s["id"]: s for s in plan["steps"]}
    cases = {s["id"]: s for s in plan["cases"]}
    tabs = list(read_sheets(path))
    summary, _ = tabs[0]
    order: list[str] = []
    for (cells, formulas), size in zip(tabs[1:4], (13, 30, 12), strict=True):
        before = len(order)
        for r in range(8, 100):
            k = cells.get(f"A{r}")
            if k not in steps:
                continue
            s = steps[k]
            require(k not in order and set(s["requires"]) <= set(order), k + " sai thứ tự")
            require((before == 43) == (s["priority"] == "P2"), k + " sai phạm vi")
            ids = [id_ for id_, c in cases.items() if c["step"] == k]
            for col, expected in (
                ("B", s["name"]),
                ("C", s["priority"]),
                ("F", ", ".join(s["requires"]) or "Độc lập"),
                ("N", ", ".join(ids) or "Chỉ kiểm bước"),
                ("O", s["implement"]),
                ("P", s["rollback"]),
                ("Q", " · ".join(s["sources"])),
            ):
                require(cells[col + str(r)] == expected, k + " lệch cột " + col)
            require(all(f"{c}{r}" in formulas for c in "EIRSUVWX"), k + " thiếu công thức")
            order.append(k)
        require(len(order) - before == size, "Sai số việc theo phần")
    require(set(order) == set(steps), "Thiếu việc")
    checks, qf = tabs[4]
    for r, k in enumerate(order, 7):
        require(checks[f"A{r}"] == k and f"G{r}" in qf, k + " thiếu kiểm bước")
        require(all(checks.get(f"{c}{r}") for c in "CDEF"), k + " thiếu trạng thái")
        for c, field in zip("OPQR", ("prepare", "test", "negative", "evidence"), strict=True):
            require(checks[f"{c}{r}"] == steps[k][field], k + " lệch " + field)
        require(checks.get(f"S{r}"), k + " thiếu hồi quy")
    tests, tf = tabs[5]
    seen: set[str] = set()
    states: Counter[str] = Counter()
    for r in range(7, 67):
        k = tests[f"A{r}"]
        c = cases[k]
        require(k not in seen and tests[f"B{r}"] == c["step"], k + " sai liên kết")
        require(tests[f"E{r}"] == c["check"] and f"G{r}" in tf, k + " sai điều kiện")
        require(tests[f"O{r}"] == " · ".join(c["sources"]), k + " sai nguồn")
        seen.add(k)
        states[tests[f"G{r}"]] += 1
    require(seen == set(cases), "Thiếu ca")
    require(all(f"I{r}" in tabs[6][1] for r in range(7, 107)), "Thiếu công thức sổ lỗi")
    for addr, count in {
        "C9": 43,
        "C10": len(order),
        "J9": len(cases),
        "K9": states["Đạt"],
        "L9": states["Bị chặn"],
    }.items():
        require(float(summary[addr]) == count, "Sai tổng " + addr)
    print(
        f"TRACKER_OK parts=13+30+12 steps={len(order)} checks={4 * len(order)} "
        f"cases={len(cases)} blocked={states['Bị chặn']} accepted={states['Đạt']}"
    )
    print("xlsx_sha256=" + digest(path))


if __name__ == "__main__":
    try:
        verify()
    except (BadZipFile, ET.ParseError, KeyError, ValueError, IndexError, OSError) as err:
        print("TRACKER_BLOCKED", err, file=sys.stderr)
        sys.exit(2)
