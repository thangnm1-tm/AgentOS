# Nhật ký AgentOS

[Kho chính và lịch sử commit](https://github.com/thangnm1-tm/AgentOS/commits/main/) · [Phạm vi bản đầu](README.md) · [Quy tắc lưu mốc](AGENTS.md)

Mỗi lần làm ghi ngày, mã việc, thay đổi, phép kiểm đã chạy và kết quả, phần còn thiếu, mốc lùi và hành động tiếp. Đối chiếu SHA của lần đẩy bằng lịch sử Git. Chỉ ghi tham chiếu được phép công khai. Tách bằng chứng nội bộ khỏi nhật ký này.

## 2026-12-24 · D01, D03, D02 · Kết quả kiểm trên d8250c2

Chạy `uv run --isolated --python 3.15.3 python -X utf8 -B tools/phase0.py` trên [d8250c2](https://github.com/thangnm1-tm/AgentOS/commit/d8250c2726e475a9f6c70049cdea2a1a431ca4b9). [Hồ sơ G0-20261224T131151925203Z](verification/phase0.json) có 13 lượt gọi công cụ đúng điều kiện, gồm cả các lệnh phải từ chối, và hai lượt kiểm đọc/ghi cô lập. Trình tổng hợp trả 2 vì chưa đủ điều kiện nghiệm thu. Docker Desktop đã trở lại trạng thái dừng. Xem [phạm vi và cách tái kiểm](docs/PHASE0.md).

Đã đối chiếu hash 13 log cục bộ và 5 tệp công cụ với bản mã được kiểm. Excel tính lại 8 trang, đối chiếu đúng 3 mã bước và tham chiếu lần chạy. Hai việc đã làm chờ rà, một việc chặn do thiếu V, chưa duyệt việc nào. Kiểm hồi quy trên bản sao không lưu xác nhận số ca chặn đổi 8 → 9 → 8. Chưa chạy ca sản phẩm nào trong bộ 60. Cần người rà độc lập cho D01 và D03, chủ nguồn cho D02. Mốc sao lưu `backup/phase0-20261224`, mốc lùi trước giai đoạn `1e72c5c`.

## 2026-12-24 · D01, D03, D02 · Bộ kiểm tra giai đoạn 0

Mốc trước thay đổi là `1e72c5c`. Thêm `tools/phase0.py` để lập hồ sơ riêng theo UTC ngoài Git, kiểm nguồn, quyền và lặp lại phép thử. Bổ sung `tools/d02.py --check-financial-inputs` để phát hiện điều kiện còn thiếu trên kỳ thực.

- GitHub từng trả HTTP 403 vì hết hạn mức. Sau khi hạn mức được làm mới, đã so lại 5 ID và danh sách. Thử ghi đè bị từ chối và hash không đổi.
- Phép kiểm ACL đầu tiên dừng vì chưa nhận diện OWNER RIGHTS trên Windows. Đã kiểm tra chủ sở hữu trước khi chấp nhận quyền này. Lần thử kế tiếp xác nhận tài khoản nobody đọc được bản sao, bị từ chối mở ghi và digest giữ nguyên.
- Python và DuckDB đối chiếu 7.269 đơn. Kiểm đầu vào tài chính thoát 2 vì 6 trạng thái thiếu quy tắc, 709 đơn nhiều dòng, thiếu xác nhận tiền tệ và V. Ruff và mypy kiểm hai tệp đã sửa. Cần chạy lại trên commit cố định và chờ rà độc lập.

## 2026-12-24 · DOC · Dựng khung thư mục

Đã tạo khung `backend/`, `frontend/`, `tests/`, `skills/` và `evals/` theo kế hoạch. Đã đối chiếu danh sách trong Git và kiểm tra cả 25 tệp mới đều có kích thước 0 byte. Chưa triển khai chức năng, cài phụ thuộc hay chạy thử sản phẩm. Giữ nguyên tiến độ W1.1. Mốc trước thay đổi là `e94a72a`.

## 2026-12-24 · D02, DOC · Đầu vào kỹ thuật từ Olist

Thay đổi so với [49be4f5](https://github.com/thangnm1-tm/AgentOS/commit/49be4f55c809b3bce3f5fd1181fad27e5d4344a4). Đã kiểm [nguồn Olist và 14 ca](docs/D02.md), lưu [biên bản công khai](verification/d02-olist.json). Chọn trọn tháng mua 01/2018. Xác minh 7.269 mã đơn duy nhất, giữ nguyên 58 chênh lệch và 49 mã thiếu dòng hàng. Gỡ chặn dữ liệu kỹ thuật cho R06–R08, A01, A09 và M05, chuyển sang UNIMPLEMENTED. R05, T01–T06 và T10 giữ BLOCKED_DATA. Chưa chạy 14 ca sản phẩm. D02 còn chờ V và xác nhận nghiệp vụ.

- Chạy `tools/d02.py --fetch --prepare` bằng Python 3.15.3 và `uv run --locked --script tools/d02_sql.py` với DuckDB 2.0.1. Hai lần tải vào vùng riêng khớp SHA-256. So tập mã, trạng thái và giờ mua không có chênh lệch. Xác nhận được tham chiếu nguồn A09 và M05. Thử thiếu tệp và trỏ thư mục nguồn vào Git đều dừng với mã 2.
- Lần đầu điều kiện so tập mã nhầm 49 đơn thiếu dòng hàng với thiếu thanh toán. Đã so tập thanh toán riêng và giữ đủ 49 đơn. Trình đọc bộ nhớ của DuckDB cần thêm fsspec. Đã khóa phiên bản 2026.9.0, chạy lại thành công. Ruff và mypy đã kiểm hai script. Không dùng kết quả này thay phê duyệt nguồn.
- `tools/check_tracker.py` kiểm đủ 55 việc, 220 ô và 60 ca. Trong Excel 16.0, đã đối chiếu 14 lý do, tính lại 8 trang và thử thay đổi trạng thái R06 trên bản sao chỉ đọc. Tổng ca bị chặn chuyển 8 → 9 → 8. Đóng bản sao không lưu. Bảng công khai còn 1 việc bị chặn, 8 ca bị chặn và 0 ca đạt.
- Đã tách hai ZIP lịch sử và hai tài liệu cũ ra ngoài dự án. Đối chiếu hash 27 bản trùng với ZIP 2.0 trước khi chuyển vào Thùng rác. Dọn tệp tạm và bản clone thử. Bỏ PDF cũ khỏi cây hiện hành sau khi kiểm tra bản lưu ZIP 2.1 và commit gốc. Giữ đường dẫn đến PDF lịch sử ở README.
- Bước tiếp là thu thập V và lô nghiệp vụ hợp lệ. Trước khi đóng việc, kiểm quyền, quy tắc, những mã lệch và từng điều kiện riêng theo danh mục. Lùi bằng commit hoàn tác nếu cần. Mốc sao lưu của đợt này là `backup/d02-olist-201801`.

## 2026-12-24 · DOC · Đã kiểm tra khôi phục bản sao từ GitHub

Đã đẩy [b2a9718](https://github.com/thangnm1-tm/AgentOS/commit/b2a971816c0e46f6b6fa914a25f244acee1a4487) lên `main` cùng tag `backup/agentos-2.1-tracker`. Khi kiểm tra bằng `git ls-remote`, nhánh và tag cùng trỏ tới commit này. Đã clone tag vào thư mục sạch, đối chiếu HEAD và hash của danh mục, hai công cụ kiểm, bản chụp và Excel với [biên bản](verification/delivery-2.1.json).

Cả 9 lần kiểm cục bộ ở bản khôi phục đều trả kết quả dự kiến, gồm kiểm kế hoạch, danh mục, bảng tính, nguồn cục bộ, chặn ghi đè, ba lần chặn hồ sơ thiếu và kiểm danh mục lần cuối. Cây làm việc sau kiểm tra sạch. Mốc này khôi phục được 19 tệp công khai. Việc thử khôi phục DB ứng dụng thuộc W8.3 vẫn chưa thực hiện.

## 2026-12-24 · DOC, D01, D03 · Chốt phạm vi và kiểm tra trước khi lập trình

### Trạng thái

- Đã chọn 3 phần và 10 giai đoạn. Bản đầu có 13 việc nền tảng và 30 việc lõi, gồm W6.3, W6.4 và W7.4. 12 việc mở rộng theo dõi riêng. Đã đưa AI và tìm kiếm lên trước đối soát. Đã bổ sung kiểm tra Excel trong `tools/check_tracker.py`.
- D01 đang thực hiện. `tools/releases.py online` so được cả 5 ID với nguồn. Còn rà quyền sử dụng và hoàn thiện hồ sơ độc lập.
- D03 đang thực hiện. Máy kiểm tra có Python 3.13.17, Git 2.56.0.windows.2, uv 0.14.0, Docker CLI 29.8.0 và Compose 5.5.1. Lệnh `docker version` chưa nhận được phiên bản server. Kiểm TCP localhost ở cổng 5432 không kết nối được. `ollama --version` cho biết có client 0.34.1 và chưa kết nối được dịch vụ. Các phép thử này chỉ phản ánh thời điểm và địa chỉ đã kiểm.
- D02 thiếu bản xuất O và đối chứng V được phép dùng. 14 ca có yêu cầu trực tiếp O hoặc V đang chờ nguồn, bao gồm A09 và M05. 46 ca còn lại chưa chạy. Chưa nghiệm thu việc nào, chưa có kết quả sản phẩm. Trạng thái này được ghi tại thời điểm tạo bảng.
- Công cụ rà cũ mặc định chỉ đếm 40 việc và 56 ca. Đã sửa để tự bao gồm cả ba việc P1 và bốn ca M06, M07, M08, U05. Mở rộng bằng `--enable` chỉ bổ sung phạm vi.

### Phép kiểm đã thực hiện

- `python -X utf8 -B tools/render_plan.py`, `tools/releases.py check` và `tools/releases.py online` đã xác nhận Markdown đồng bộ và 5 bản ghi nguồn.
- `python -X utf8 -B tools/check_tracker.py` đối chiếu 55 việc, 220 ô kiểm và 60 ca với danh mục. Thử đọc workbook lịch sử bằng cùng bộ kiểm đã bị từ chối do sai cấu trúc trang. Chỉ kiểm cấu trúc tệp cũ.
- Mở bản sao chỉ đọc trong Excel 16.0, tính lại cả 8 trang, kiểm tra lỗi công thức và thử chuyển D01 sang “Đã làm” khi chưa có hồ sơ. Excel báo “Thiếu hồ sơ” và vẫn tính 0 việc nghiệm thu. Trả về trạng thái cũ và đóng bản sao không lưu. Bản theo dõi công khai giữ nguyên.
- Dùng thư mục không có hồ sơ để thử cơ chế chặn trước phát hành. Trước khi sửa, bản mặc định báo thiếu 96 hồ sơ. Khi bật W6.4 và W7.4 thì báo thiếu đủ 103. Cả hai lần đều chặn.
- Sau khi sửa, mặc định yêu cầu 43 việc và 60 ca. Bật lại hai mã trên không đếm trùng. Bật X03 tự thêm X01 và X02, tổng cộng 46 việc và 60 ca. Cả ba lần đều chặn đúng với thư mục trống. Thử ghi đè bản chụp bị từ chối, hash giữ nguyên. Xem [10 lần kiểm và hash tệp](verification/delivery-2.1.json). Mã tham chiếu trong log là mốc Git trước thay đổi, từng công cụ đã chạy có hash riêng.
- Ruff 0.17.8 phát hiện cần sắp xếp import và cập nhật cách gọi UTC. Mypy 2.5.0 với `--check-untyped-defs` phát hiện thiếu ba khai báo kiểu. Đã sửa rồi chạy lại kiểm tra định dạng (110 ký tự), lint và kiểu cho cả hai tệp `tools/check.py`, `tools/check_tracker.py`. Đều đạt.
- Tên mốc sao lưu dành cho kế hoạch và Excel công khai là `backup/agentos-2.1-tracker`. Mốc này không bao gồm dữ liệu người dùng hay bản sao DB.

### Bước kế tiếp

1. Hoàn tất D01 và kiểm ACL của vùng chứng cứ riêng ở D03. Kiểm Docker Engine, cổng và volume thử. Dựng W1.1 rồi kiểm hai route với PostgreSQL thật trong ba trạng thái sẵn sàng, bị ngắt và phục hồi.
2. Xin chủ nguồn xác nhận O/V, kỳ, quyền dùng và quy tắc dữ liệu. Chốt người rà độc lập cho D01, D03 và các lần nghiệm thu. Trước W5–W6, kiểm model thật và nguồn tài liệu, truy vấn thật có nhãn.
3. Mốc đối chiếu trước thay đổi là [c977255](https://github.com/thangnm1-tm/AgentOS/commit/c9772551196a39b985f01939181fd3c0ea032213). Nếu cần lùi, đối chiếu diff với mốc này và hoàn tác bằng commit mới. Không dùng công cụ rà cũ cho phạm vi bản đầu đã chốt.

## 2026-12-24 · DOC · Lưu mốc 2.1 ban đầu

Khởi tạo nhánh `main` ở kho chính, đưa tài liệu, bộ kiểm, bản chụp công khai và CLI ứng viên lên GitHub. Đã đối chiếu mã commit trên máy và GitHub cùng là `c9772551196a39b985f01939181fd3c0ea032213`. Giữ [biên bản cũ](verification/checks.json) tại đúng mốc để đối chiếu. Tách tệp 2.0, ZIP, dữ liệu mẫu, log thô và tệp nội bộ khỏi Git.
