# AgentOS 2.1 • Kế hoạch triển khai, kiểm thử và nghiệm thu

Xây trợ lý có thể đọc nguồn thật, tạo bản nháp có dẫn chứng, chờ đúng người duyệt và tiếp tục sau gián đoạn. Dùng một luồng kỹ thuật có thể xác minh ngay và một luồng đối soát có điều kiện. Mọi phép đo hiệu quả phải đến từ công việc đã diễn ra.

[Bộ luật gốc](../AGENTS.md) · [Hồ sơ kiểm thử](EVIDENCE.md) · [Danh mục kiểm tra](plan.json) · [Bản chụp GitHub](../data/public/fastapi-releases.json)

## Bắt đầu từ đâu?

**Thứ tự làm hiện hành** nằm trong [lộ trình 3 phần, 10 giai đoạn](../README.md) và Excel. Bản đầu chọn đủ 40 việc P0, W6.3, W6.4, W7.4 và 60 ca. Giai đoạn 9 chứa 12 việc mở rộng. Các nhóm bên dưới dùng để tra cứu theo mã gốc.

1. **Hôm nay.** Đọc AGENTS.md và D01. Chạy ba lệnh kiểm tra bên dưới. So lại nguồn, phân biệt log công cụ quản trị và bằng chứng sản phẩm. Chưa cần cài model để xác minh metadata công khai.
2. **Chuẩn bị song song.** D03 chốt môi trường. D02 chỉ nhận bản xuất do chủ dữ liệu cấp, kèm đối chứng. Chưa có thì đánh dấu BLOCKED_DATA cho phần đối soát. Không lấy CSV minh họa thay thế.
3. **Nhánh có thể làm trước.** D01, D03, W1, W2, W3.1–W3.2, W5.1–W5.4 và W6 theo điều kiện nguồn từng bước. Luồng đầu tiên đọc một bản phát hành, trả lại tag, thời gian công bố, URL và số lượt đã phục hồi. Phần tra cứu trực tiếp phải ghi đúng là chưa dùng AI. Thiếu O vẫn khóa A09 ở W3.2 và M05 ở W6.2. Ghi riêng kết quả thành phần và chờ đủ nguồn trước khi nghiệm thu các bước phụ thuộc.
4. **Nhánh nghiệp vụ.** Sau D02, bắt đầu W3.3. Lấy báo cáo nguồn làm mốc. Không phát hành nếu chưa có bằng chứng cho đơn xung đột, tác động sai quyền, việc ngắt tiến trình và quyết định trái chiều. Việc thiếu một tình huống chỉ khóa kết luận liên quan và các mốc phụ thuộc.
5. **Cuối mỗi buổi.** Ghi mốc trước sau, mã đã chạy, ca bị chặn, lỗi phải xử lý và người có thể kiểm tra lại. Mở danh mục W8.1 từ buổi đầu rồi khóa khi đạt phụ thuộc. Không đợi tuần 8 mới viết test.

```powershell
python -X utf8 -B tools/check.py
python -X utf8 -B tools/releases.py check
python -X utf8 -B tools/releases.py online
```

## Nhóm mã, thời lượng và trách nhiệm

Giữ 40 mã W của bản cũ. W1 đến W8 là các chặng dự kiến. Ước lượng ban đầu 120 giờ làm việc và 24 giờ dự phòng chỉ áp dụng cho phạm vi cũ. Chưa đo thời gian nhận nguồn, chờ ca hiếm, xét quyền, dựng bằng chứng hay viết kiểm thử mới. Lập lại dự báo bằng giờ thực sau từng chặng. Không tự hạ tiêu chí để kịp lịch.

| Chặng | Đầu ra bắt buộc | Bằng chứng trước khi qua chặng |
|---|---|---|
| D | Quyền và xuất xứ, môi trường | Bản chụp được so nguồn, phiếu nghiệp vụ nếu có và quyền đọc thực. |
| W1 | API, DB và CLI đọc nguồn thật | Khởi động lại vẫn đọc đúng, hai POST cùng khóa chỉ có một lượt. |
| W2 | Worker và luồng sự kiện | Worker cũ không ghi, API nối lại không mất bước. |
| W3 | Tệp và báo cáo có nguồn | Số liệu cùng kỳ khớp đối chứng. Mọi dòng loại giải thích được. |
| W4 | Quyết định và công bố | So byte, số tác động, quyền và khả năng phục hồi ở từng điểm ngắt. |
| W5 | Model thật và giới hạn | Truy vết request, đầu ra thật, chi phí và lỗi, không gửi ngoài trái quyền. |
| W6 | Trí nhớ có thể sửa và quên | Đối chiếu nhãn, phạm vi và thu hồi cả bản dẫn xuất. |
| W7 | CLI và Web dùng chung trạng thái | Kiểm hai chiều qua trình duyệt, CLI và DB. |
| W8 | Hồ sơ phát hành | So phạm vi, kiểm nguồn và người rà, cài sạch, khôi phục. |
| X | Mở rộng theo nhu cầu | Chỉ bật khi có nguồn, quyền và test riêng cho từng chức năng. |

## Quy trình bắt buộc trong mỗi thẻ

- **Trước thay đổi.** Xác minh nguồn, quyền, thời gian và mốc đối chứng. Lưu kết quả phép kiểm đầu vào. Thiếu điều kiện thì dừng phần cần điều kiện đó.
- **Trong thay đổi.** Làm lần lượt các thao tác trong thẻ. Sau từng thay đổi nhỏ chạy phép kiểm gần nhất, ghi kết quả. Khi chưa có phép thử cho thay đổi, viết phép thử trước khi chuyển sang thao tác tiếp theo.
- **Sau thay đổi.** Kiểm đường chính và đường lỗi bằng dữ liệu thật. Lưu mốc sau từ hệ thống độc lập với phần đang chấm. Chạy lại ca đã lỗi, đường liền trước và luồng tiêu thụ kết quả. Nếu chưa có luồng sau thì ghi lần kiểm lại bắt buộc khi nối vào.
- **Bàn giao.** Người thực hiện lưu log. Chủ dữ liệu xác nhận nghiệp vụ. Người rà đối chiếu độc lập. Bước không gắn mã trong 60 ca vẫn bắt buộc kiểm đầu vào, đường chính, đường lỗi và hồi quy.
- **Phụ thuộc.** Có thể chuẩn bị tài liệu và viết mã không chạm nguồn trước khi phụ thuộc đóng. Chỉ nghiệm thu khi tiền đề đã đạt. Ca kiểm dùng luồng nhiều tuần được gắn tại bước có thể quan sát trọn vẹn. R05 xác nhận cuối ở W3.5, R08 ở W4.4 và T10 ở W5.5.

## Nguồn được phép và điều kiện thay thế

Mã nguồn trong từng thẻ là yêu cầu tối thiểu. Phải bổ sung nguồn của từng ca khi khác với thẻ. Không dùng một loại thay cho loại khác. D là hoạt động trên PostgreSQL thật trong môi trường tách biệt. Dữ liệu vận hành phải ghi nhãn thử nghiệm, không được coi là giao dịch khách hàng.

Bản chụp công khai lấy từ [API danh sách release FastAPI](https://api.github.com/repos/fastapi/fastapi/releases?per_page=5). Xác minh theo từng ID bằng [API release của GitHub](https://docs.github.com/en/rest/releases/releases). Bản chụp chỉ phản ánh thời điểm ghi trong tệp, không bảo đảm đây là các phiên bản mới nhất về sau.

### Điều kiện riêng cho đơn hàng

Cần bản xuất có mã đơn, trạng thái gốc, số tiền, đơn vị tiền và kỳ chốt cùng bảng quy đổi được chủ dữ liệu xác nhận. Nếu giảm trường nhạy cảm, ghi phép biến đổi, số lượng đầu vào, số lượng còn lại và vị trí tham chiếu. Chỉ chấp nhận một dòng mỗi đơn khi nguồn xác nhận đúng cấu trúc đó. Đối chứng phải đến từ báo cáo riêng của hệ thống nguồn hoặc phép tính độc lập đã được duyệt.

Không tự gán paid, gộp dòng, đổi ngoại tệ, dùng số âm làm hoàn tiền hoặc thêm ghi chú. Không yêu cầu người dùng đưa dữ liệu riêng lên chat. Có thể giữ nguyên tại nơi sở hữu để đối soát với người có quyền.

### Điều kiện riêng cho đánh giá AI

Số lượng truy vấn, lần chạy và mức cải thiện của kế hoạch cũ chỉ là mục tiêu dự kiến. Chọn câu người thật đã sử dụng, giữ nguyên dấu và ngữ cảnh theo quyền. Người rà gắn nhãn trước khi thấy đầu ra. Giữ riêng câu không có nguồn. Nếu chưa thu đủ, chỉ báo số thực, số thiếu và phạm vi kết luận.

Định nghĩa PASS, FAIL, ERROR, NOT_RUN, UNIMPLEMENTED, BLOCKED_DATA, BLOCKED_AUTH, BLOCKED_ENV và REVIEW nằm trong [hợp đồng chứng cứ](EVIDENCE.md). Toàn bộ nội dung thẻ bên dưới là yêu cầu phải kiểm chứng, không phải kết quả đã chạy.
