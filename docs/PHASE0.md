# Giai đoạn 0 · Nguồn, quyền và môi trường

[Biên bản có hash và mã thoát](../verification/phase0.json) · [Quy tắc nghiệm thu](EVIDENCE.md) · [Phạm vi Olist](D02.md)

Lần chạy `G0-20261224T131151925203Z` trên [d8250c2](https://github.com/thangnm1-tm/AgentOS/commit/d8250c2726e475a9f6c70049cdea2a1a431ca4b9) ngày 24/12/2026. D01 và D03 đã thực hiện, còn chờ rà độc lập. Theo xác nhận của người dùng, D02 chỉ kiểm kỹ thuật trên Olist. Chưa có việc hoặc ca sản phẩm được ghi PASS.

| Việc | Kiểm đầu vào | Đường chính | Nhánh bất lợi | Hồi quy |
|---|---|---|---|---|
| D01 | Kiểm nguồn, giờ UTC, 5 ID duy nhất và hash từ danh mục | So sáu trường với danh sách và từng ID qua GitHub | Chụp vào đích đã có trả mã 2, không thay đổi hash | Đã lặp lại so theo ID và từ chối ghi đè |
| D03 | Kiểm môi trường Python cô lập, Docker và quyền thư mục theo từng lần chạy | Tiến trình ghi bản sao log kiểm nguồn, đọc lại đúng SHA-256 | Người dùng nobody đọc được bản sao nguồn, mở ghi bị từ chối | Hai lượt tách biệt đều giữ nguyên hash bản sao và bản gốc |
| D02 | Bản xuất gốc và bản chiếu khớp hash. Thiếu V, tiền tệ và quy tắc được duyệt | Python và DuckDB khớp số đơn và trạng thái. Chưa thể so với hệ thống của chủ nguồn | Chặn nhập tài chính, từ chối thiếu tệp và đường dẫn trong Git | Đã chạy lại phép chặn, Python và SQL. Chỉ áp dụng cho kiểm kỹ thuật |

## D01 · Giới hạn sử dụng

Chỉ dùng metadata phát hành công khai của FastAPI để làm báo cáo kỹ thuật nội bộ, chỉ dẫn lại URL nguồn. Đã rà [quyền đọc bản phát hành công khai](https://docs.github.com/en/rest/releases/releases) và [điều khoản API GitHub](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service#h-api-terms). Không thu tác giả, nội dung mô tả hay tài sản đính kèm. Không gửi dữ liệu cho model. Rà lại quyền khi đổi mục đích hoặc nguồn.

Giữ bản chụp đã khóa gồm id, tag_name, published_at, html_url, draft và prerelease. Lần đầu gặp 403 do hết hạn mức. Sau khi hạn mức được làm mới, so lại danh sách, hash phản hồi và từng tài nguyên thành công. Nếu GitHub ra bản mới và danh sách 5 ID đổi, công cụ dừng, lưu danh sách mới riêng để người có quyền rà. Bản gốc giữ nguyên.

## D03 · Phạm vi đã thử

- Windows, Python 3.15.3 trong môi trường uv cô lập, Git 2.56.0.windows.2, uv 0.14.0, Docker client và server 29.8.0, Compose 5.5.1. Log dùng UTC, lưu riêng theo từng run tại `%LOCALAPPDATA%\AgentOS\evidence`. DACL hạn chế quyền theo chủ sở hữu, quản trị viên và hệ thống. Xác minh lại trước khi bàn giao. Chỉ chia sẻ biên bản đã lọc. Giữ bản gốc theo thời hạn được chủ nguồn duyệt và rà nhu cầu khi kết thúc đợt nghiệm thu.
- Lần kiểm ACL đầu tiên chưa nhận diện quyền [OWNER RIGHTS](https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/manage/understand-security-identifiers). Đã kiểm tra chủ sở hữu trước khi xét quyền này. Thử từ chối ghi bằng tài khoản Linux nobody UID 65534 trong Alpine 3.25.1, cô lập mạng, bỏ capabilities và gắn duy nhất một bản sao nguồn ở chế độ chỉ đọc. Phép thử không xác nhận quyền của tài khoản Windows thứ hai.
- Đã khởi động Docker Desktop cho phép thử và trả về trạng thái dừng ban đầu. Docker có image postgres:17. Không thấy psql trên PATH, không kết nối được TCP tới 127.0.0.1 cổng 5432 hoặc 11434. Có Ollama client 0.34.1. Chưa xác minh DB ứng dụng hay một lần suy luận thực. Kiểm DB và phục hồi kết nối ở W1.1, kiểm model tại W5.1.

## D02 · Chặn nhập tài chính

Kỳ tháng 01/2018 có 7.269 mã, 709 đơn nhiều dòng hàng, 6 trạng thái chưa có quy tắc phê duyệt. 7.162 mã có hai số bằng nhau, 58 mã lệch và 49 mã thiếu dòng hàng. Đã giữ nguyên toàn bộ kỳ. Cả hai cách tính dùng cùng bản xuất. Cần báo cáo V độc lập cùng kỳ, quy tắc trạng thái, đa dòng, hủy, hoàn, thu từng phần và xác nhận đơn vị tiền trước khi rà nghiệp vụ. Không tự chuyển đổi thành VND. Phải mở đợt tiếp nhận riêng khi có nguồn mới.

## Chạy lại

Dùng Windows, PowerShell 7, Git, uv, Docker Desktop với context desktop-linux và nguồn Olist đã chuẩn bị theo [D02](D02.md). Khởi động Docker Desktop trước khi chạy. Công cụ có thể tải image Alpine theo digest đã khóa nếu chưa có. Chạy ở gốc dự án.

```powershell
uv run --isolated --python 3.15.3 python -X utf8 -B tools/phase0.py
```

Mã 1 báo lỗi phép kiểm. Mã 2 kèm PHASE0_CHECKS_OK ghi nhận đã kiểm xong nhưng còn điều kiện nghiệm thu. Mỗi lần chạy tạo thư mục mới. Chỉ đối chiếu các log của đúng run với hash trong summary.json. Không thay thế biên bản cũ bằng kết quả về sau.

Người rà độc lập cần mở lại nguồn, so ID và hash, kiểm log từ chối, quyền thư mục và phạm vi quyền được thử trước khi ký. Không tự điền tên người rà. Trong Excel, cột Đã làm tính khối lượng triển khai. Cột Đã duyệt chỉ tính khi đủ bốn kiểm tra, hồ sơ, phụ thuộc và xác nhận.
