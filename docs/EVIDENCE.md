# Hồ sơ kiểm thử và nghiệm thu

## 1. Trạng thái và trách nhiệm

| Trạng thái | Khi dùng | Hành động tiếp theo |
|---|---|---|
| NOT_RUN | Chưa chạy | Chọn nguồn thật, khóa phiên bản, đăng ký điều kiện đạt. |
| UNIMPLEMENTED | Chưa có phần xử lý hoặc phép thử | Viết phép thử và chỉ nhận kết quả khi thực chạy. |
| BLOCKED_DATA | Thiếu sự kiện, nguồn, nhãn hay đối chứng hợp lệ | Xin đúng bản xuất hoặc chờ sự kiện thật. Không tạo dữ liệu thay thế. |
| BLOCKED_AUTH | Chưa được phép dùng, chia sẻ hay thực hiện hành động | Hạn chế phạm vi và xin đúng quyền còn thiếu. |
| BLOCKED_ENV | Dịch vụ, thiết bị hoặc công cụ thật chưa sẵn sàng | Khắc phục môi trường rồi thử lại. |
| FAIL | Đã chạy và sai điều kiện | Lưu dấu vết, cô lập tác động, sửa và kiểm hồi quy. |
| ERROR | Phép đo lỗi, chưa kết luận được | Ghi mã lỗi, không đưa vào nhóm đạt. |
| REVIEW | Có kết quả cần thẩm định | Người khác kiểm nguồn, quyền, số liệu, hash và tái lập. |
| PASS | Có đầy đủ phép kiểm, đạt và đã rà | Chỉ có hiệu lực với bản mã, nguồn, môi trường và phạm vi đã ghi. |

Người thực hiện giữ log gốc. Chủ dữ liệu xác nhận phạm vi dùng và quy tắc. Người rà độc lập có quyền xem nguồn và tái kiểm kết luận. Người phê duyệt phát hành chốt chức năng bật. Một người có thể phát triển toàn bộ dự án. Nếu chưa có người rà, để REVIEW, không ghi tên người khác hay tự tạo sự chấp thuận.

## 2. Quy trình trong một lần chạy

1. Đọc mã việc và mọi nguồn bắt buộc trong [danh mục](plan.json). Kiểm tra quyền tại thời điểm dùng. Ghi mục đích, kỳ, trường được phép, phiên bản, quy định xóa và ai có thể rà.
2. Chọn một thư mục chạy mới, nằm ngoài Git, giới hạn ACL. Đặt mã lần chạy từ hệ thống thực. Lưu tệp bất biến hoặc phiếu nguồn có định danh truy ngược được. Không đưa tệp riêng vào bản phát hành.
3. Chốt danh mục trước khi biết kết quả. Lưu bằng chứng đầu vào, lệnh và đầu ra gốc đã lọc, code revision, digest, điều kiện mong đợi và bộ đối chứng độc lập. Ghi thời gian có múi giờ. Đối với dòng loại, lưu số lượng và lý do.
4. Người rà tự mở lại nguồn, kiểm từng điều kiện, chạy lại trên bản sao được cấp, tra quyền hệ đích, so sánh tử số và mẫu số. Ghi nhận khác biệt. Chỉ lập hồ sơ PASS sau khi hoàn tất.
5. Mỗi đợt thử giữ riêng kể cả thất bại. Tạo thư mục hồ sơ đề nghị phát hành bằng cách tham chiếu hoặc sao chép có kiểm hash từ đúng lần chạy ứng viên. Không đổi tên kết quả cũ để gắn với mã mới. Xóa theo hạn và quy định của chủ dữ liệu, đánh dấu kết luận không còn kiểm chứng được nếu mất bằng chứng.

## 3. Hợp đồng tệp cho tools/check.py

Trong thư mục đề nghị, từng mã có một tệp JSON tên theo ID. Chẳng hạn `W3.3.json` và `T01.json` là quy ước tên tệp, chưa phải kết quả có sẵn. Mọi giá trị phải lấy từ hoạt động thực. Không có tệp PASS mẫu.

| Trường gốc | Giá trị bắt buộc |
|---|---|
| id, run_id, revision | ID bước hoặc ca, mã chạy, commit 40 ký tự hex hoặc SHA-256 64 ký tự hex của bản mã được rà. |
| plan_sha256 | Hash chính xác của docs/plan.json. Lệnh kiểm tra danh mục in giá trị này. |
| operator, reviewer, review_note | Mã người thao tác và người rà khác nhau, đối chiếu với hệ thống quyền, cùng nhận xét có căn cứ. |
| started_at, ended_at, reviewed_at | Thời gian ISO 8601 có múi giờ theo thứ tự bắt đầu, kết thúc và rà. |
| environment, status | Cấu hình và phiên bản thực hoặc ID biên bản hệ thống. Chỉ PASS được đi tiếp. |
| sources | Object theo ký hiệu trong kế hoạch. Mỗi nguồn trỏ đến một file thật trong vùng chứng cứ. |
| results | Object các phép kiểm có kết quả. Bước dùng input, positive, negative, regression. Ca độc lập dùng test. |

Mỗi mục trong **sources** có các trường chuỗi `origin`, `permission_ref`, `collected_at`, `transform`, `retention`, `path`, `sha256`. Ghi cả biến đổi hoặc xác nhận bản gốc không đổi. Với G dùng bản sao byte chính xác của bản chụp công khai đã khóa. Với dữ liệu hạn chế, trỏ tới phiếu kiểm kê đã được chủ nguồn xác thực nếu không được phép sao chép bản gốc. Ghi rõ hash phiếu và hash nguồn gốc trong phiếu. Người rà phải nhìn được nguồn gốc qua hệ thống được cấp quyền.

Mỗi mục trong **results** có `command`, `expected`, `observed`, `oracle_ref`, `status`, `exit_code`, `path`, `sha256`. Lưu kết quả dạng chuỗi trừ mã thoát là số nguyên. Mã thoát 0 là của trình kiểm tra assertion. Khi hệ thống chủ động từ chối yêu cầu sai, giữ cả lỗi gốc trong log. Không gán mã 0 cho thao tác chưa có runner. Đo thủ công cần biên bản thật và phép kiểm máy đối chiếu biên bản trước khi đề nghị phát hành.

Đường dẫn tệp là đường dẫn tương đối từ thư mục hồ sơ, file không rỗng, không tham chiếu ra ngoài. Bản ghi thực thi có thể dùng chung cho nhiều kết luận chỉ khi có assertion riêng và chỉ rõ dòng trong `oracle_ref`. Mã hash bảo vệ việc đối chiếu phiên bản, không chứng minh ai đã cung cấp dữ liệu. Không tin tên reviewer hoặc chữ PASS khi chưa đối chiếu độc lập.

## 4. Kiểm tra bằng lệnh

Chạy từ gốc dự án bằng Python 3.12 trở lên. Hai biến môi trường trong lệnh rà phải được cấp giá trị thực của thư mục hồ sơ và phiên bản ứng viên, không phải khóa truy cập.

```powershell
python -X utf8 -B tools/check.py
python -X utf8 -B tools/releases.py check
python -X utf8 -B tools/releases.py online
python -X utf8 -B tools/check.py --review "$env:AGENTOS_REVIEW" --revision "$env:AGENTOS_REVISION"
```

- Lệnh đầu kiểm mã, ưu tiên, phụ thuộc, trường test, nội dung tài liệu, liên kết và hash của bản chụp. Lệnh thứ hai kiểm cấu trúc bản chụp. Lệnh thứ ba so từng ID qua API gốc, cần Internet. Lệnh cuối so hồ sơ với bản mã chỉ định.
- Phạm vi mặc định của bản đầu gồm 40 việc P0, ba việc P1 đã chọn (W6.3, W6.4, W7.4) và 60 ca, tổng cộng 103 tệp hồ sơ. Bốn phép kiểm của một việc nằm trong cùng tệp. Không thể dùng cờ dòng lệnh để bỏ bớt ca của bản đầu.
- Khi bật mở rộng, nối `--enable` và mã X vào lệnh cuối. Trình kiểm lấy thêm các phụ thuộc. Người rà đối chiếu cấu hình triển khai và thu hồi các kết quả đã hết hiệu lực. Các việc X vẫn cần đủ bốn phép kiểm dù chưa có ca trong bộ 60.
- Mã 2 nghĩa là bị chặn. Xem lỗi cụ thể trước khi sửa. Mã 0 chỉ áp dụng đúng phạm vi lệnh vừa chạy. Công cụ không kết nối DB nghiệp vụ, không tự kiểm tra danh tính, độ thật của log, tính độc lập của đối chứng hoặc ký duyệt.
- `DOC` là việc sửa tài liệu và kiểm công cụ quản trị. Đối chiếu 40 mã cũ, bài thử ghi đè, liên kết và kết quả chặn khi hồ sơ trống. Lưu log trong verification. Không tính các phép này vào 60 ca sản phẩm.

## 5. Quy tắc báo cáo

- Tỷ lệ đạt theo phạm vi là số mã PASS chia cho số mã đã khóa, kể cả chưa chạy, thiếu nguồn và lỗi runner. Báo số mã đã thực chạy riêng. Không trộn số bước với số ca hay số lần lặp.
- Với đánh giá AI, ghi từng trial, model, prompt, độ trễ, lỗi và tác động. Số đo API tiếp nhận tách khỏi thời gian sinh câu trả lời, chờ người duyệt và retry. Khi không có mẫu hợp lệ, để chưa đo.
- Recall@5 tính trên câu có nhãn nguồn hợp lệ. Đo từ chối đúng riêng trên câu không có đáp án. Chia theo tài liệu trước khi điều chỉnh thuật toán. Ghi cả câu giảm chất lượng, các trường hợp mơ hồ và người phân xử.
- Đánh giá ứng dụng bằng số cặp thật đã nhận, thời gian thao tác, thời gian chờ, số liệu đúng, số lần sửa và sự cố ghi. Báo cặp không hoàn thành và mẫu số. Không tính phần trăm giảm trên mốc 0, không nhân bản kỳ hoặc suy diễn từ tập công khai.
