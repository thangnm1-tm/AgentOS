# AgentOS 2.1

[Đọc kế hoạch từng bước](AgentOS-Implementation-Plan.md) · [Quy tắc toàn dự án](AGENTS.md) · [Hồ sơ kiểm thử](docs/EVIDENCE.md) · [Danh mục máy đọc](docs/plan.json)

Bắt đầu với D01. Dùng nguồn GitHub công khai để xác minh luồng metadata kỹ thuật. Chỉ mở phần đối soát với bản xuất thật có quyền dùng và kết quả đối chiếu độc lập của cùng kỳ. Không có dữ liệu đơn hàng thật trong gói này.

## Kiểm tra ngay

Chạy tại thư mục chứa README bằng Python 3.12 trở lên. Hai lệnh đầu không cần mạng. Lệnh cuối đọc API công khai của GitHub để đối chiếu từng ID đã chụp.

```powershell
python -B tools/render_plan.py
python -B tools/check.py
python -B tools/releases.py online
```

Kết quả chỉ xác nhận tài liệu và nguồn trong phạm vi lệnh. [Nhật ký kiểm tra bộ kế hoạch](verification/checks.json) ghi các lần kiểm nội bộ khi đóng gói. Chưa có bằng chứng chạy 60 ca sản phẩm. Không dùng log quản trị để báo cáo hiệu năng, nghiệm thu nghiệp vụ hoặc ghi thành tích CV.

## Quy ước quản lý thay đổi

- Chỉnh phần mở đầu trong [START](docs/START.md), các bước và ca trong [plan.json](docs/plan.json). Sau khi rà thay đổi, chạy `python -B tools/render_plan.py --write` để tạo lại Markdown, rồi chạy lại các kiểm tra. PDF là bản chụp khi đóng gói, cần cập nhật riêng nếu đổi kế hoạch.
- Bản chụp công khai ở [data/public](data/public/fastapi-releases.json). Tạo bản chụp khác bằng `python -B tools/releases.py capture --out` kèm đường dẫn JSON mới. Không ghi đè dữ liệu đã khóa. Thay nguồn chính thức phải rà phiên bản và hash lại cùng kế hoạch.
- Xem [hướng dẫn nghiệm thu](docs/EVIDENCE.md) trước khi dùng tùy chọn --review. Lưu hồ sơ riêng ngoài Git và ngoài ZIP. Chỉ phát hành theo phạm vi đã rà.
- Bản 2.0, các tệp mẫu, ví dụ, script thử mẫu và workbook cũ chỉ có giá trị lịch sử. Các quy định 2.1 thay thế cách dùng dữ liệu mẫu và điều kiện hoàn thành trước đây. Không có backend hay mô hình AgentOS được triển khai trong gói kế hoạch này.
