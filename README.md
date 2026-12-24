# AgentOS 2.1

AgentOS hỗ trợ người làm kỹ thuật và người đối soát kiểm tra nguồn, tạo bản nháp có dẫn chứng, tiếp tục công việc khi bị ngắt và ghi nhận quyết định của người duyệt. Bản GĐ1–3 đã có FastAPI, PostgreSQL, worker, CLI tra cứu bản phát hành, SSE, tệp và hai công cụ đọc. Đang kiểm chứng kỹ thuật. Chưa có nghiệm thu độc lập, giao diện Web, mô hình tích hợp hoặc đối soát tài chính được duyệt.

**[Bảng tiến độ Excel](outputs/01a2a6da-623f-7971-93e9-194eb37f8aac/AgentOS-2.1-Tien-do.xlsx)** · [Nhật ký và tình trạng hiện tại](CHANGELOG.md) · [Quy tắc dự án](AGENTS.md) · [Chi tiết 55 việc và 60 ca](AgentOS-Implementation-Plan.md) · [Cách lưu chứng cứ](docs/EVIDENCE.md)

**[D02 · Kiểm tra nguồn Olist](docs/D02.md)** — Có 7.269 đơn tháng 01/2018 cho kiểm thử kỹ thuật phi thương mại. Sáu ca đã có mẫu đầu vào, tám ca vẫn thiếu dữ liệu và chưa có ca nào được nghiệm thu. D02 còn thiếu đối chứng và xác nhận nghiệp vụ. Xem từng lý do tại cột N của trang **Ca kiểm thử**.

**[Giai đoạn 0 · Kết quả và cách chạy lại](docs/PHASE0.md)** — D01 và D03 đã kiểm kỹ thuật, chờ rà độc lập. D02 chưa đủ hồ sơ tài chính. [Biên bản kiểm tra](verification/phase0.json) ghi mã phiên bản, thời gian UTC và hash. Xem [GĐ1–3 và điều kiện kiểm lại](docs/GD1-3.md).

## Hai luồng sử dụng

- **Báo cáo kỹ thuật.** Tra một bản phát hành FastAPI từ dữ liệu công khai, trả lại tag, ngày công bố và URL có thể mở đối chiếu. Khi gửi lặp hoặc khởi động lại, kiểm cùng mã lượt và đúng nguồn. Sau đó thêm tìm kiếm tiếng Việt và mô hình cục bộ để trả lời có trích dẫn. Bước tra cứu trực tiếp chưa đo chất lượng AI.
- **Đối soát đơn hàng.** Người có quyền nhập bản xuất theo kỳ, xem tổng, dòng tính và dòng loại, so với báo cáo độc lập rồi duyệt đúng phiên bản. Nếu có xung đột tiền hoặc thiếu căn cứ, giữ bản nháp để xử lý. Chỉ công bố nội bộ sau phê duyệt. Đo thời gian làm, số lần sửa và sai lệch so với công việc thực tế khi đã có dữ liệu.

## Thứ tự triển khai đã chốt

Bản đầu gồm **43 việc và 60 ca**. Ngoài 40 việc P0, bản này chọn W6.3 (embedding), W6.4 (tìm kiếm kết hợp) và W7.4 (màn hình truy vết). 12 việc P2 để sau. Các mã W giữ nguyên để tra cứu trong [danh mục](docs/plan.json). Làm theo số giai đoạn trong bảng này và Excel. Không dùng số W để suy ra tuần hoặc hạn giao.

| Phần | GĐ | Việc theo thứ tự | Số việc | Điều kiện kiểm chính |
|---|---|---|---:|---|
| 1 · Nền tảng | 0 | D01 → D03, đồng thời thu thập D02 | 3 | So 5 ID công khai, kiểm quyền và nơi lưu. D02 cần bản xuất và đối chứng độc lập cùng kỳ. |
| 1 | 1 | W1.1–W1.5 | 5 | API phân biệt còn chạy và sẵn sàng, lặp yêu cầu giữ nguyên mã lượt, CLI đọc đúng nguồn. |
| 1 | 2 | W2.1–W2.5 | 5 | Worker cũ mất quyền ghi, tiếp tục từ bước đã lưu, nối lại luồng sự kiện. |
| 2 · Lõi AI | 3 | W3.1–W3.2 | 2 | Kiểm giới hạn tệp, quyền và công cụ. A09 đã có đánh giá gốc cho tình huống chỉ thị ngoài yêu cầu. |
| 2 | 4 | W5.1–W5.4 | 4 | Kiểm phản hồi model thật, gián đoạn, trần chi phí và nguồn sau nén. |
| 2 | 5 | W6.1–W6.5 | 5 | Dùng tài liệu và truy vấn thật để so tìm theo từ, vector và kết hợp. M05 có mã nguồn để thử tìm chính xác. |
| 2 | 6 | W3.3 → W3.4 → W5.5 → W3.5 → W4.1–W4.5 | 9 | Chỉ mở đối soát sau D02. So từng dòng, số tiền, quyền và số lần công bố. |
| 2 | 7 | W7.1–W7.5 | 5 | CLI và Web cùng trạng thái, tiếp tục được sau ngắt và không lộ dữ liệu trong trace. |
| 2 | 8 | W8.1–W8.5 | 5 | Kiểm 43 việc, 60 ca, cài sạch, khôi phục và người rà độc lập trước quyết định phát hành. |
| 3 · Mở rộng | 9 | 9A X01–03, 9B X04, 9C X05–07, 9D X08–09, 9E X10–12 | 12 | Chọn theo nhu cầu, quyền và kiểm thử thực tế cho từng tính năng. |

### Điều kiện triển khai và kiểm lại

1. **D01 và D03.** Chạy các lệnh bên dưới. Rà quyền dùng dữ liệu công khai, kiểm vùng lưu chứng cứ ngoài kho, thử ghi và đọc lại theo quyền thật. Bật Docker Engine trên máy thử khi bắt đầu W1.1. Kiểm tra client và server cùng phản hồi. Chỉ dùng Compose và volume riêng cho dự án.
2. **W1.1 là mốc mã đầu tiên.** Dựng FastAPI, PostgreSQL và migration. Khi DB sẵn sàng, cả `/live` và `/ready` trả 200. Dừng riêng DB thử, yêu cầu `/live` vẫn 200 và `/ready` trả 503. Khởi động DB lại và xác nhận `/ready` trở về 200. Lưu kết quả thật cùng mã phiên bản.
3. **D02 thu thập song song.** Đã có đầu vào phi tài chính cho R06–R08, A01, A09 và M05. A09 đã thử phần đọc dữ liệu. R06–R08, A01 và M05 chờ triển khai. Cần bản xuất O có quy tắc kỳ, tiền và trạng thái đã xác nhận, cùng đối chứng V được duyệt trước khi thử đối soát. Vẫn giữ các ràng buộc phụ thuộc và quyền của mỗi bước.
4. **Trước nhánh AI.** Chọn model chạy được trên máy qua một lần gọi thật, giữ cục bộ theo mặc định. Chuẩn bị tài liệu, câu hỏi thật được cấp quyền và nhãn độc lập trước khi đo. Chưa dùng API tính phí. Chốt người rà khác người thực hiện trước khi ghi PASS. Có thể gom hồ sơ để rà theo đợt.

## Kiểm tra tại thư mục gốc

Dùng Python 3.12 trở lên. Bốn lệnh đầu chạy cục bộ. Lệnh cuối đọc API GitHub theo từng ID đã khóa.

```powershell
python -X utf8 -B tools/render_plan.py
python -X utf8 -B tools/check.py
python -X utf8 -B tools/check_tracker.py
python -X utf8 -B tools/releases.py check
python -X utf8 -B tools/releases.py online
```

Các lệnh trên kiểm tài liệu, bản Excel và [nguồn kỹ thuật](data/public/fastapi-releases.json). Chạy quy trình [nghiệm thu](docs/EVIDENCE.md) riêng trên phiên bản cụ thể. Lệnh rà mặc định bao gồm cả ba việc P1 đã chọn.

## Theo dõi mỗi buổi

1. Dùng bản Excel riêng ngoài Git nếu nhập thông tin nội bộ. Ở trang của từng phần, cập nhật ô vàng về trạng thái, người làm, hạn, ngày thực tế, giờ và việc tiếp theo. Giữ trống mục chưa đo.
2. Trong **Kiểm bước**, ghi đầu vào, đường chính, lỗi và hồi quy cho từng việc. Trong **Ca kiểm thử**, lọc theo mã việc rồi ghi kết quả thực, người rà và mã chứng cứ. Ghi lỗi trong **Sổ lỗi**, kể cả khi đã sửa. Lưu lịch sử riêng ở nơi được phép.
3. Xem **Tổng quan** để phân biệt đã làm và đã nghiệm thu. Ghi thay đổi, lệnh, kết quả, vướng mắc và bước tiếp vào [nhật ký](CHANGELOG.md). Đẩy mốc đã rà lên [GitHub](https://github.com/thangnm1-tm/AgentOS) và xác minh commit từ xa theo quy tắc dự án.

## Quản lý phiên bản

- Sửa nội dung thẻ tại [plan.json](docs/plan.json) và lời dẫn tại [START](docs/START.md). Chạy `python -X utf8 -B tools/render_plan.py --write` rồi chạy lại các kiểm tra. Cập nhật Excel khi đổi phạm vi. [PDF 2.1 lưu tại c977255](https://github.com/thangnm1-tm/AgentOS/blob/c9772551196a39b985f01939181fd3c0ea032213/output/pdf/AgentOS-Implementation-Plan.pdf) và [biên bản ban đầu](verification/checks.json) là tài liệu lịch sử. Thứ tự phát triển hiện hành theo bảng ở trên.
- Bản chụp công khai đã khóa. Nếu cần chụp lần mới, chạy `tools/releases.py capture --out` kèm đường dẫn JSON mới. Rà nguồn và hash trước khi đổi bản được chọn.
- CLI `pilot/reconcile.py` chỉ hỗ trợ một cấu trúc CSV cũ. Chưa dùng làm đối chứng hoặc xác nhận nghiệp vụ. Không đưa dữ liệu minh họa 2.0, bản xuất thật và hồ sơ nội bộ vào repo công khai.
