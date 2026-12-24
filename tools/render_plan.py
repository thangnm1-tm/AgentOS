"""Tạo bản Markdown của kế hoạch từ START và danh mục đã duyệt."""
import argparse
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
NAMES=["Điều kiện đầu vào","API, DB và CLI","Phục hồi và sự kiện","Dữ liệu và công cụ","Phê duyệt","Model thật","Bộ nhớ","Web và CLI","Phát hành","Mở rộng"]
CASES=["Phục hồi","Công cụ","Quyền và duyệt","Bộ nhớ","Ngữ cảnh","Trải nghiệm"]


def content():
    data=json.loads((ROOT/"docs/plan.json").read_text("utf-8"))
    intro=(ROOT/"docs/START.md").read_text("utf-8").replace("](../","](").replace("](EVIDENCE.md)","](docs/EVIDENCE.md)").replace("](plan.json)","](docs/plan.json)")
    groups=["D"]+["W"+str(i)+"." for i in range(1,9)]+["X"]
    sources=data["sources"]
    steps=data["steps"]
    cases=data["cases"]
    doc=[intro.strip(),"| Mã | Dữ liệu cần kiểm tra |\n|---|---|\n"+"\n".join(f"| {k} | {v} |" for k,v in sources.items()),"## Tra cứu công việc"]
    def anchor(key):
        return key.lower().replace(".","-")
    def link(key):
        return f"[{key}](#{anchor(key)})"
    for prefix,title in zip(groups,NAMES):
        doc.append("**"+title+"**  "+" · ".join(link(s["id"]) for s in steps if s["id"].startswith(prefix)))
    doc.append("**Ca kiểm thử**  "+" · ".join(link(k+"01") for k in "RTAMCU"))
    for prefix,title in zip(groups,NAMES):
        doc.append("## "+title)
        for s in steps:
            k=s["id"]
            if not k.startswith(prefix):
                continue
            previous=", ".join(link(v) for v in s["requires"]) or "Có thể bắt đầu độc lập"
            related=", ".join(link(v["id"]) for v in cases if v["step"]==k)
            src=" · ".join(s["sources"])
            doc.append(f'<a id="{anchor(k)}"></a>\n\n### {k} • {s["name"]} ({s["priority"]})')
            doc.append(f"**Phụ thuộc**  {previous}  \n**Nguồn**  {src}  \n**Kiểm thêm**  "+(related or "Bốn phép kiểm riêng của bước"))
            doc.append("\n".join(f"{i}. **{label}**  "+s[name] for i,(name,label) in enumerate([
                ("prepare","Kiểm đầu vào"),("implement","Thực hiện"),("test","Thử đường chính"),
                ("negative","Thử nhánh bất lợi"),("evidence","Chứng cứ và điều kiện đạt"),
                ("rollback","Nếu không đạt")],1)))
            doc.append(f"**Hồi quy {k}**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.")
    levels={s["id"]:s["priority"] for s in steps}
    for code,title in zip("RTAMCU",CASES):
        doc.append("## "+code+" • "+title)
        for r in cases:
            k=r["id"]
            if k[0]!=code:
                continue
            doc.append(f'<a id="{anchor(k)}"></a>\n\n**{k}** · {levels[r["step"]]} · {link(r["step"])} · Nguồn '+", ".join(r["sources"])+"  \n"+r["check"])
    return "\n\n".join(doc)+"\n"


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write",action="store_true")
    args=ap.parse_args()
    path=ROOT/"AgentOS-Implementation-Plan.md"
    if args.write:
        path.write_text(content(),encoding="utf-8",newline="\n")
    if path.read_text("utf-8")!=content():
        raise SystemExit("Bản Markdown bị lệch. Đối chiếu thay đổi trước khi tạo lại.")
    print("PLAN_SYNC_OK")
