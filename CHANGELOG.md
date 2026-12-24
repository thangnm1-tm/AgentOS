# Nhật ký AgentOS

[Kho chính và lịch sử commit](https://github.com/thangnm1-tm/AgentOS/commits/main/) · [Phạm vi bản đầu](README.md) · [Quy tắc lưu mốc](AGENTS.md)

Mỗi lần làm ghi ngày, mã việc, thay đổi, phép kiểm đã chạy và kết quả, phần còn thiếu, mốc lùi và hành động tiếp. Đối chiếu SHA của lần đẩy bằng lịch sử Git. Chỉ ghi tham chiếu được phép công khai. Tách bằng chứng nội bộ khỏi nhật ký này.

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
