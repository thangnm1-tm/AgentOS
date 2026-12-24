# AgentOS 2.1 • Kế hoạch triển khai, kiểm thử và nghiệm thu

Xây trợ lý có thể đọc nguồn thật, tạo bản nháp có dẫn chứng, chờ đúng người duyệt và tiếp tục sau gián đoạn. Dùng một luồng kỹ thuật có thể xác minh ngay và một luồng đối soát có điều kiện. Mọi phép đo hiệu quả phải đến từ công việc đã diễn ra.

[Bộ luật gốc](AGENTS.md) · [Hồ sơ kiểm thử](docs/EVIDENCE.md) · [Danh mục kiểm tra](docs/plan.json) · [Bản chụp GitHub](data/public/fastapi-releases.json)

## Bắt đầu từ đâu?

**Thứ tự làm hiện hành** nằm trong [lộ trình 3 phần, 10 giai đoạn](README.md) và Excel. Bản đầu chọn đủ 40 việc P0, W6.3, W6.4, W7.4 và 60 ca. Giai đoạn 9 chứa 12 việc mở rộng. Các nhóm bên dưới dùng để tra cứu theo mã gốc.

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

Định nghĩa PASS, FAIL, ERROR, NOT_RUN, UNIMPLEMENTED, BLOCKED_DATA, BLOCKED_AUTH, BLOCKED_ENV và REVIEW nằm trong [hợp đồng chứng cứ](docs/EVIDENCE.md). Toàn bộ nội dung thẻ bên dưới là yêu cầu phải kiểm chứng, không phải kết quả đã chạy.

| Mã | Dữ liệu cần kiểm tra |
|---|---|
| G | Bản chụp GitHub công khai và tài nguyên gốc theo ID |
| H | Môi trường thật, tiến trình, cấu hình, phiên bản hoặc log hệ thống |
| D | PostgreSQL thử biệt lập, giao dịch, lịch sử và sự kiện thực phát sinh |
| I | Danh tính thật được phép thử, quyền thực và quyết định do người có quyền thực hiện |
| O | Bản xuất nghiệp vụ thật có phê chuẩn, kỳ, tiền tệ và từ điển trường |
| V | Đối chứng độc lập cùng kỳ do chủ dữ liệu xác nhận, khóa trước thử |
| L | Model thật, phiên bản, thông số và phản hồi nguyên bản có quyền sử dụng |
| Q | Tài liệu, truy vấn và hội thoại thật, nhãn có người đối chiếu |
| B | Phiên trình duyệt thật, tương tác và sự kiện mạng được lọc |
| E | Kết nối dịch vụ hoặc runner thực được cấp quyền trong phạm vi thử |
| J | Nhật ký dự án thực có quyền sử dụng, liên kết công việc và bằng chứng gốc |

## Tra cứu công việc

**Điều kiện đầu vào**  [D01](#d01) · [D02](#d02) · [D03](#d03)

**API, DB và CLI**  [W1.1](#w1-1) · [W1.2](#w1-2) · [W1.3](#w1-3) · [W1.4](#w1-4) · [W1.5](#w1-5)

**Phục hồi và sự kiện**  [W2.1](#w2-1) · [W2.2](#w2-2) · [W2.3](#w2-3) · [W2.4](#w2-4) · [W2.5](#w2-5)

**Dữ liệu và công cụ**  [W3.1](#w3-1) · [W3.2](#w3-2) · [W3.3](#w3-3) · [W3.4](#w3-4) · [W3.5](#w3-5)

**Phê duyệt**  [W4.1](#w4-1) · [W4.2](#w4-2) · [W4.3](#w4-3) · [W4.4](#w4-4) · [W4.5](#w4-5)

**Model thật**  [W5.1](#w5-1) · [W5.2](#w5-2) · [W5.3](#w5-3) · [W5.4](#w5-4) · [W5.5](#w5-5)

**Bộ nhớ**  [W6.1](#w6-1) · [W6.2](#w6-2) · [W6.3](#w6-3) · [W6.4](#w6-4) · [W6.5](#w6-5)

**Web và CLI**  [W7.1](#w7-1) · [W7.2](#w7-2) · [W7.3](#w7-3) · [W7.4](#w7-4) · [W7.5](#w7-5)

**Phát hành**  [W8.1](#w8-1) · [W8.2](#w8-2) · [W8.3](#w8-3) · [W8.4](#w8-4) · [W8.5](#w8-5)

**Mở rộng**  [X01](#x01) · [X02](#x02) · [X03](#x03) · [X04](#x04) · [X05](#x05) · [X06](#x06) · [X07](#x07) · [X08](#x08) · [X09](#x09) · [X10](#x10) · [X11](#x11) · [X12](#x12)

**Ca kiểm thử**  [R01](#r01) · [T01](#t01) · [A01](#a01) · [M01](#m01) · [C01](#c01) · [U01](#u01)

## Điều kiện đầu vào

<a id="d01"></a>

### D01 • Chốt nguồn và phạm vi sử dụng (P0)

**Phụ thuộc**  Có thể bắt đầu độc lập  
**Nguồn**  G  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chọn bản chụp công khai, xem danh sách trường và thời gian trên máy. Đọc quyền sử dụng cho phạm vi dự kiến.
2. **Thực hiện**  Lưu bản chiếu sáu trường, nguồn, giờ lấy, hash phản hồi. Ghi rõ giới hạn chỉ phục vụ luồng báo cáo kỹ thuật.
3. **Thử đường chính**  Chạy tools/releases.py online. So từng ID với tài nguyên chi tiết và so danh sách với bản chụp đã khóa.
4. **Thử nhánh bất lợi**  Thử chụp lại vào đúng tệp đã có. Lệnh phải từ chối ghi đè và SHA-256 cũ vẫn khớp.
5. **Chứng cứ và điều kiện đạt**  Bản chụp, giờ, mã thoát và log kiểm tra. Mỗi ID và URL khớp, file cũ nguyên vẹn.
6. **Nếu không đạt**  Ngừng dùng nguồn lệch, giữ cả hai phiên bản riêng và điều tra nguyên nhân.

**Hồi quy D01**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="d02"></a>

### D02 • Tiếp nhận dữ liệu đơn hàng (P0)

**Phụ thuộc**  Có thể bắt đầu độc lập  
**Nguồn**  O · V  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chủ dữ liệu xuất một kỳ thật. Xác định mỗi dòng là đơn hay mặt hàng, tiền tệ, thời điểm chốt và cách xử lý hủy, hoàn, thu một phần.
2. **Thực hiện**  Giảm trường trên máy chủ dữ liệu. Lưu ánh xạ gốc, số dòng vào và ra cùng lý do loại. Đóng băng bản nguồn và báo cáo đối soát do bên nguồn lập độc lập.
3. **Thử đường chính**  Đối chiếu số dòng, số đơn phân biệt, phân bố trạng thái và tổng theo kỳ bằng hệ thống nguồn. Chủ dữ liệu xác nhận quy tắc.
4. **Thử nhánh bất lợi**  Kiểm kê trạng thái chưa ánh xạ và đơn nhiều dòng thật. Nếu có mà thiếu quy tắc, chặn nhập. Nếu không gặp, ghi phạm vi đã quan sát.
5. **Chứng cứ và điều kiện đạt**  Phiếu quyền, dấu kiểm tra hai nguồn, ngày chốt, quy tắc và xác nhận. Không có chênh lệch chưa giải thích.
6. **Nếu không đạt**  Cách ly lô lỗi. Đề nghị bên nguồn xuất lại, không chỉnh trực tiếp ô dữ liệu.

**Hồi quy D02**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="d03"></a>

### D03 • Khóa môi trường và nơi lưu chứng cứ (P0)

**Phụ thuộc**  [D01](#d01)  
**Nguồn**  H  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Kiểm kê phiên bản Python, Git, Docker, DB, model. Phân biệt có lệnh, có tiến trình, có kết nối và chạy thành công.
2. **Thực hiện**  Tạo vùng làm việc cô lập và thư mục chứng cứ ngoài Git. Chọn múi giờ UTC, ghi phiên bản mã, cấu hình đã loại bí mật và quyền ghi.
3. **Thử đường chính**  Kiểm tra quyền của tiến trình dự kiến dùng, ghi rồi đọc lại log kiểm tra nguồn và so hash.
4. **Thử nhánh bất lợi**  Dùng tài khoản thực chỉ đọc của môi trường thử để xác nhận không sửa được bản nguồn. Đối chiếu lại digest sau thử.
5. **Chứng cứ và điều kiện đạt**  Danh mục thiết bị đã lọc, ACL, mã thoát và phiên bản thực. Phụ thuộc chưa có phải ghi rõ công việc bị ảnh hưởng.
6. **Nếu không đạt**  Thu hồi quyền ghi dư, chuyển bằng chứng ra ngoài kho. Xác minh lại trước khi chạy test tiếp.

**Hồi quy D03**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

## API, DB và CLI

<a id="w1-1"></a>

### W1.1 • Nền dự án và kiểm tra sức khỏe (P0)

**Phụ thuộc**  [D03](#d03)  
**Nguồn**  H · D  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Kiểm tra cổng, volume và project Compose dành riêng cho thử nghiệm. Lưu danh sách tiến trình trước thay đổi.
2. **Thực hiện**  Tạo dịch vụ PostgreSQL, migration và FastAPI. Khóa phụ thuộc. Tách live của tiến trình và ready có truy vấn DB thật.
3. **Thử đường chính**  Chạy từ môi trường trống, gọi hai route và truy vấn phiên bản, schema bằng kết nối ứng dụng. Cả hai route trả 200 khi đủ điều kiện.
4. **Thử nhánh bất lợi**  Dừng riêng DB thử. Live vẫn 200, ready trả 503 có mã lỗi đã lọc. Bật lại và chờ ready phục hồi.
5. **Chứng cứ và điều kiện đạt**  Ghi HTTP, trạng thái DB và thời điểm chuyển. Không có khóa hay chuỗi kết nối trong phản hồi.
6. **Nếu không đạt**  Hoàn nguyên cấu hình dịch vụ vừa đổi. Không xóa volume hoặc dừng DB dùng chung.

**Hồi quy W1.1**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w1-2"></a>

### W1.2 • Danh tính, phiên và lịch sử lượt (P0)

**Phụ thuộc**  [W1.1](#w1-1)  
**Nguồn**  I · D  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Xác nhận có hai danh tính được phép thử và phạm vi khác nhau. Lưu sơ đồ khóa, role, migration hiện tại.
2. **Thực hiện**  Tạo workspace, membership, session, turn, message. Ràng buộc khóa ghép theo workspace và kiểm tra scope trong giao dịch.
3. **Thử đường chính**  Tạo phiên bằng tài khoản thật, đọc lại sau khi đổi kết nối và sau khi khởi động lại API. So ID và quyền với DB.
4. **Thử nhánh bất lợi**  Đổi sang tài khoản không có quyền với chính phiên đã tạo. Kiểm tra GET, truy vấn qua role ứng dụng và tái sử dụng kết nối không lộ dữ liệu.
5. **Chứng cứ và điều kiện đạt**  Danh sách migration, ID đã che, kết quả đọc của hai vai trò. Truy cập trái phạm vi không trả dữ liệu.
6. **Nếu không đạt**  Khóa route lỗi. Khôi phục DB thử từ bản sao riêng nếu migration không tương thích.

**Hồi quy W1.2**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w1-3"></a>

### W1.3 • Tạo lượt và chống gửi trùng (P0)

**Phụ thuộc**  [W1.2](#w1-2)  
**Nguồn**  I · D · G  
**Kiểm thêm**  [R01](#r01), [R02](#r02)

1. **Kiểm đầu vào**  Tạo yêu cầu thật từ người vận hành về một bản phát hành đã chụp. Giữ khóa do client sinh, lưu digest và số lượt trước gửi.
2. **Thực hiện**  Tạo POST và GET. Trong một giao dịch lưu khóa theo chủ thể, workspace, route và payload, ghi tin đầu rồi trả 202.
3. **Thử đường chính**  Gửi cùng yêu cầu từ hai kết nối với cùng khóa. Đọc lại turn_id, đếm dòng trong requests, messages và turns. Thử cả sau khởi động lại.
4. **Thử nhánh bất lợi**  Dùng lại khóa với một yêu cầu khác đã được người dùng gửi về cùng nguồn. Mong đợi 409, số lượt và digest cũ giữ nguyên.
5. **Chứng cứ và điều kiện đạt**  Biên nhận, truy vấn đếm trước sau và trạng thái. Một yêu cầu logic chỉ tạo một lượt cùng một tin đầu.
6. **Nếu không đạt**  Dừng nhận POST khi phát hiện ghi kép. Cô lập lượt xung đột trước khi mở lại.

**Hồi quy W1.3**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w1-4"></a>

### W1.4 • CLI đọc dữ liệu thật qua API (P0)

**Phụ thuộc**  [W1.3](#w1-3)  
**Nguồn**  G · I · D  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chọn đúng ID phiên hiện có và một release thật. Đọc metadata bằng công cụ nguồn độc lập trước thử.
2. **Thực hiện**  Tạo CLI Typer đăng nhập, tạo lượt, đọc trạng thái và hiển thị metadata do hàm tra cứu lấy từ nguồn. Gắn nhãn truy vấn trực tiếp, chưa dùng AI.
3. **Thử đường chính**  Gọi từ CLI, đối chiếu ID, tag, thời điểm và link với nguồn. Khởi động lại API rồi xem lại bằng turn_id.
4. **Thử nhánh bất lợi**  Mất kết nối sau khi gửi. Nối lại bằng khóa cũ, không sinh lượt mới hoặc tự dựng câu trả lời khi chưa đọc được DB.
5. **Chứng cứ và điều kiện đạt**  Transcript CLI đã lọc, digest và số lượt. Dữ liệu khớp, người dùng thấy rõ bước chưa có model.
6. **Nếu không đạt**  Tắt chế độ hiển thị lỗi và giữ GET trạng thái. Không thay bằng câu trả lời định sẵn.

**Hồi quy W1.4**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w1-5"></a>

### W1.5 • Kiểm thử tự động trên bản mã sạch (P0)

**Phụ thuộc**  [W1.4](#w1-4)  
**Nguồn**  H · G · D  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Tạo bản sao sạch của thay đổi cần thử, ghi mã phiên bản và kiểm tra tệp được đưa vào. Chỉ dùng bản chụp công khai đã xác minh.
2. **Thực hiện**  Cấu hình kiểm tra định dạng, kiểu, migration, DB tích hợp và CLI. Đặt mã thoát khác 0 khi không thu được test hoặc thiếu nguồn.
3. **Thử đường chính**  Chạy pipeline thực trong môi trường sạch. Đếm số test thực chạy, đối chiếu hash snapshot trước và sau. Không sử dụng bí mật cá nhân.
4. **Thử nhánh bất lợi**  Chạy lại từ thư mục cô lập chưa cấp nguồn. Pipeline phải báo thiếu, không tự tạo dữ liệu hoặc đánh dấu thành công.
5. **Chứng cứ và điều kiện đạt**  Log runner, phiên bản, số ca, mã thoát và chênh lệch file. Chạy cục bộ phải ghi cục bộ, không gắn nhãn CI từ xa.
6. **Nếu không đạt**  Giữ trạng thái chặn tích hợp. Khôi phục cấu hình tốt gần nhất rồi chạy lại cả đường thành công và thiếu nguồn.

**Hồi quy W1.5**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

## Phục hồi và sự kiện

<a id="w2-1"></a>

### W2.1 • Luật chuyển trạng thái (P0)

**Phụ thuộc**  [W1.3](#w1-3)  
**Nguồn**  D · I  
**Kiểm thêm**  [R10](#r10)

1. **Kiểm đầu vào**  Lấy lịch sử lượt thật đã tạo, chốt danh sách trạng thái, tác nhân được chuyển và điều kiện cuối.
2. **Thực hiện**  Tách bộ chuyển trạng thái. Mỗi lần chuyển kiểm tra state cũ và revision, lưu event trong cùng giao dịch. Từ chối chuyển ngoài bảng luật.
3. **Thử đường chính**  Hoàn tất một lượt tra cứu thật. So thứ tự event với state DB và phiên bản lượt sau mỗi giao dịch.
4. **Thử nhánh bất lợi**  Yêu cầu lại thao tác trên lượt đã kết thúc. State, revision, biên nhận và số event nghiệp vụ phải giữ nguyên.
5. **Chứng cứ và điều kiện đạt**  Bảng chuyển đã quan sát, các cạnh chưa chạy và truy vấn DB. Chỉ đóng các cạnh có bằng chứng thực.
6. **Nếu không đạt**  Khóa transition lỗi. Không sửa thẳng lịch sử để hợp thức hóa.

**Hồi quy W2.1**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w2-2"></a>

### W2.2 • Tranh việc, gia hạn và thu hồi lease (P0)

**Phụ thuộc**  [W2.1](#w2-1)  
**Nguồn**  D · H  
**Kiểm thêm**  [R03](#r03), [R04](#r04)

1. **Kiểm đầu vào**  Ghi ID hai tiến trình và thời gian DB. Xác nhận cùng nhìn thấy một lượt chờ thật trong DB thử.
2. **Thực hiện**  Nhận hàng bằng khóa ngắn, tăng epoch, gia hạn có điều kiện. Kiểm tra lại owner, epoch và hạn tại giao dịch ghi.
3. **Thử đường chính**  Cho hai worker nhận đồng thời. Sau khi có chủ, theo dõi ít nhất một lần gia hạn và kiểm tra truy vấn không giữ khóa xuyên I/O.
4. **Thử nhánh bất lợi**  Tạm dừng tiến trình nhận việc trong môi trường cô lập để hết hạn thật. Cho worker khác nhận rồi tiếp tục worker cũ. Ghi của thế hệ cũ phải bị từ chối.
5. **Chứng cứ và điều kiện đạt**  Thời gian, epoch, heartbeat và truy vấn đếm kết quả. Chỉ một thế hệ có quyền ghi tại mỗi thời điểm.
6. **Nếu không đạt**  Dừng worker thử, đối chiếu các lượt chưa rõ trước khi đưa chúng về hàng đợi.

**Hồi quy W2.2**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w2-3"></a>

### W2.3 • Checkpoint và tiếp tục đúng bước (P0)

**Phụ thuộc**  [W2.2](#w2-2)  
**Nguồn**  G · D  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chọn lượt đọc metadata nhiều bước, lưu định danh tài liệu và phiên bản. Đánh dấu ranh giới trước và sau commit.
2. **Thực hiện**  Lưu phase, step, source_id, result_id, version và hạn mức. Tái sử dụng kết quả đã commit. Không lưu đối tượng tiến trình hay bí mật.
3. **Thử đường chính**  Dừng sau khi lưu kết quả đọc, bật worker khác. Xác minh bước dựng báo cáo tham chiếu đúng result_id đã ghi và không phát sinh lượt đọc dư.
4. **Thử nhánh bất lợi**  Dừng trước commit ở lượt thật khác. Bản chưa commit không xuất hiện, chỉ bước an toàn chưa ghi được thử lại theo giới hạn.
5. **Chứng cứ và điều kiện đạt**  Hai trace, số call và digest kết quả. Lặp R05 với phân tích đơn ở W3.5 trước khi công nhận phạm vi đơn hàng.
6. **Nếu không đạt**  Cách ly checkpoint lạ hoặc thiếu nguồn, lưu bằng chứng và nâng phiên bản bộ đọc trước khi tiếp tục.

**Hồi quy W2.3**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w2-4"></a>

### W2.4 • Dòng sự kiện có thể nối lại (P0)

**Phụ thuộc**  [W2.3](#w2-3)  
**Nguồn**  D · I  
**Kiểm thêm**  [R09](#r09)

1. **Kiểm đầu vào**  Lấy lượt có nhiều thay đổi thật, ghi số thứ tự mỗi event từ DB và quyền xem.
2. **Thực hiện**  Ghi event cùng giao dịch, phát SSE theo cursor. Phân biệt event đã commit với chữ tạm. Xử lý reconnect và đồng bộ snapshot.
3. **Thử đường chính**  Ngắt client sau một seq thực đã áp dụng, chờ DB có thêm sự kiện. Nối lại bằng Last-Event-ID và so danh sách nhận với truy vấn theo seq.
4. **Thử nhánh bất lợi**  Nối lại từ một mốc cũ hơn rồi đăng nhập bằng tài khoản không có quyền. UI không đếm trùng, tài khoản ngoài không được đọc luồng.
5. **Chứng cứ và điều kiện đạt**  Mốc, chuỗi seq, trạng thái cuối và kiểm tra ACL. Không hổng, đảo thứ tự hoặc lặp tác động.
6. **Nếu không đạt**  Tắt SSE khi sai lệch và dùng GET đồng bộ trạng thái đã commit.

**Hồi quy W2.4**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w2-5"></a>

### W2.5 • Hủy, mất worker và phục hồi (P0)

**Phụ thuộc**  [W2.4](#w2-4)  
**Nguồn**  D · H · I  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Tạo hai phiên thật trong môi trường thử. Ghi bước chờ, quyền hủy và số bản ghi trước thử.
2. **Thực hiện**  Tách yêu cầu hủy khỏi kết quả đã commit. Kiểm tra cờ dưới khóa trước mỗi lần ghi. Thêm quan sát tiến trình thu hồi.
3. **Thử đường chính**  Hủy một lượt trước bước lưu kết quả, cho lượt còn lại chạy. Đọc từ kết nối mới để kiểm tra trạng thái từng phiên.
4. **Thử nhánh bất lợi**  Dừng một worker tại ranh giới ghi và gửi hủy sau commit ở lượt khác. Hệ thống phải giữ biên nhận đã hoàn tất. Lặp với publication ở W4.4.
5. **Chứng cứ và điều kiện đạt**  Trình tự commit, tín hiệu hủy và số kết quả. Không báo hủy thành công cho tác động đã ghi.
6. **Nếu không đạt**  Cô lập phiên bị kẹt. Giữ log trước khởi động lại và đối soát trước khi thử lại.

**Hồi quy W2.5**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

## Dữ liệu và công cụ

<a id="w3-1"></a>

### W3.1 • Tiếp nhận tệp và cách ly quyền (P0)

**Phụ thuộc**  [W1.5](#w1-5), [W2.3](#w2-3)  
**Nguồn**  I · D · G  
**Kiểm thêm**  [T07](#t07)

1. **Kiểm đầu vào**  Ghi kích thước, kiểu tệp và hash nguồn trên máy. Xác định chủ sở hữu, quyền tải và giới hạn lưu trữ.
2. **Thực hiện**  Tạo migration artifact. Đọc theo luồng, giới hạn byte, lưu bản bất biến trong scope. Chỉ chấp nhận ID do server cấp.
3. **Thử đường chính**  Tải bản chụp công khai vào kho thử, tải lại bằng đúng danh tính và đối chiếu từng byte, hash, MIME và quyền.
4. **Thử nhánh bất lợi**  Dùng tài khoản không có quyền đọc ID này. Dùng thêm tệp thật vượt giới hạn cho T07 khi có. Cấm nối hoặc đệm byte để đủ kích thước.
5. **Chứng cứ và điều kiện đạt**  Ghi số byte, digest và mã HTTP. Tệp từ chối không để lại bản mở được. Thiếu tệp lớn thì T07 vẫn bị chặn.
6. **Nếu không đạt**  Khóa tải xuống khi rò quyền, thu hồi liên kết và xóa bản tạm đúng ID sau khi lưu bằng chứng.

**Hồi quy W3.1**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w3-2"></a>

### W3.2 • Danh mục công cụ và chính sách (P0)

**Phụ thuộc**  [W3.1](#w3-1)  
**Nguồn**  G · I · D  
**Kiểm thêm**  [T08](#t08), [T09](#t09), [A09](#a09), [A10](#a10)

1. **Kiểm đầu vào**  Kiểm kê đúng handler đã có, schema, quyền, tác động và nơi nhận. Chụp phiên bản cấu hình thực.
2. **Thực hiện**  Đăng ký công cụ theo danh sách cho phép. Xác thực kiểu, quyền nguồn và giới hạn trước khi gọi. Chặn mặc định lệnh không được cấp.
3. **Thử đường chính**  Đọc metadata bằng chức năng có quyền, so kết quả với nguồn. Đối chiếu bộ đếm tại điểm vào handler và audit.
4. **Thử nhánh bất lợi**  Thu hồi quyền trên cùng tài nguyên rồi thử lại. Ghi số handler chạy thêm. Ca chỉ thị gián tiếp cần tài liệu thật có chỉ thị, không chèn câu vào tệp.
5. **Chứng cứ và điều kiện đạt**  Policy version, mã quyết định, số lần gọi. Không thực thi khi bị chặn. Lập danh sách ca cần nguồn riêng ở W8.1.
6. **Nếu không đạt**  Vô hiệu công cụ lỗi. Hoàn nguyên danh mục đã duyệt, không chuyển sang cho phép mặc định.

**Hồi quy W3.2**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w3-3"></a>

### W3.3 • Đối soát giao dịch theo kỳ (P0)

**Phụ thuộc**  [D02](#d02), [W3.2](#w3-2)  
**Nguồn**  O · V · D  
**Kiểm thêm**  [T01](#t01), [T02](#t02), [T03](#t03), [T04](#t04), [T05](#t05), [T06](#t06)

1. **Kiểm đầu vào**  Khóa kỳ, đơn vị tiền và phiên bản quy tắc. Kiểm tra schema thật với giới hạn của pilot. Chủ dữ liệu cung cấp tổng và phân loại độc lập.
2. **Thực hiện**  Tách hàm đọc byte khỏi handler. Đọc đúng scope. Kiểm tra tiền, trạng thái, đơn lặp và mâu thuẫn. Giữ ID, vị trí và quan hệ tới báo cáo nguồn.
3. **Thử đường chính**  Chạy lô thật được phép. Đối chiếu toàn bộ tập ID tính, ID loại, lý do và tổng VND bằng đối chứng V. Tính lại ngoài hàm đang kiểm thử.
4. **Thử nhánh bất lợi**  Chạy lô lịch sử thực từng bị từ chối hoặc xung đột. Phải chặn đúng vị trí, không công bố tổng dở. Thiếu trường hợp thì ghi BLOCKED_DATA.
5. **Chứng cứ và điều kiện đạt**  Bảng so số dòng, tiền, mã khác biệt đã che và xác nhận nghiệp vụ. Yêu cầu chênh lệch không giải thích bằng 0.
6. **Nếu không đạt**  Cách ly lô. Giữ dữ liệu bất biến. Sửa quy tắc đã được chủ dữ liệu xác nhận và chạy lại toàn bộ kỳ.

**Hồi quy W3.3**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w3-4"></a>

### W3.4 • Bản nháp dẫn tới dòng nguồn (P0)

**Phụ thuộc**  [W3.3](#w3-3)  
**Nguồn**  O · V · I · D  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chọn kết quả đã đối chiếu. Kiểm tra quyền xem dòng gốc và phân biệt bản nháp riêng với bản chia sẻ.
2. **Thực hiện**  Lấy số liệu trực tiếp từ result_id, kết xuất theo mẫu và lưu draft_id, digest, bằng chứng. Sửa nháp tạo revision mới.
3. **Thử đường chính**  Mở từng liên kết nguồn, so từng khoản, tổng và lý do với V. Tải lại bản nháp và đối chiếu byte sau khi khởi động lại.
4. **Thử nhánh bất lợi**  Người được phép chỉnh sửa câu chữ thật. So hai revision. Người chỉ có quyền đọc chung không xem được bản nháp hay tệp gốc.
5. **Chứng cứ và điều kiện đạt**  Hai digest, snapshot đã lọc, truy vấn quyền. Dữ kiện không trôi theo lời văn. Không có bản chung mới.
6. **Nếu không đạt**  Vô hiệu nháp sai, giữ kết quả đối soát và tạo lại sau khi sửa nguồn hay template.

**Hồi quy W3.4**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w3-5"></a>

### W3.5 • Kiểm thử đầy đủ nghiệp vụ CSV (P0)

**Phụ thuộc**  [W3.4](#w3-4), [W2.5](#w2-5)  
**Nguồn**  O · V · I · D  
**Kiểm thêm**  [R05](#r05)

1. **Kiểm đầu vào**  Lập danh mục mỗi T01-T10 với lô thật, hiện tượng đã quan sát và đối chứng. Ghi rõ thiếu trường hợp nào, kể cả lỗi hiếm.
2. **Thực hiện**  Tạo test tham số hóa chỉ đọc tham chiếu tới kho nội bộ. Xác minh quyền và hash từng lô trước khi chạy. Tách test kỹ thuật khỏi test nghiệp vụ.
3. **Thử đường chính**  Chạy nhóm T có đủ dữ liệu cùng R05 trên luồng thật. So đầu ra hàm, API và dữ liệu nguồn bằng phép kiểm độc lập.
4. **Thử nhánh bất lợi**  Thử lại với quyền đọc bị thu hồi. Job phải báo thiếu hoặc từ chối, tuyệt đối không lấy mẫu trong pilot thay thế. Không suy kết quả cho ca chưa quan sát.
5. **Chứng cứ và điều kiện đạt**  Báo cáo từng ID, số đã chạy và chưa chạy. T10 dùng lỗi mô hình thật khi có, nghiệm thu lại ở W5.5. Thiếu ca chưa đóng bộ T.
6. **Nếu không đạt**  Cô lập ca lỗi, ghi nguyên nhân và phiên bản sửa. Chạy lại ca lỗi, ca liền kề và toàn bộ nhóm T đã có nguồn.

**Hồi quy W3.5**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

## Phê duyệt

<a id="w4-1"></a>

### W4.1 • Đóng băng đề nghị công bố (P0)

**Phụ thuộc**  [W3.4](#w3-4)  
**Nguồn**  O · I · D  
**Kiểm thêm**  [R06](#r06)

1. **Kiểm đầu vào**  Xác nhận có nháp đúng kỳ, người duyệt hợp lệ và nơi nhận thử nội bộ được phép. Đếm publication trước thử.
2. **Thực hiện**  Lưu call, revision, digest, phạm vi, policy, deadline và PENDING cùng checkpoint trong một commit. Nhả lease trước khi chờ.
3. **Thử đường chính**  Kiểm tra byte bản xem trước với nháp thật. Đóng và mở lại worker. Truy vấn số đề nghị đang chờ và số bản chung mới.
4. **Thử nhánh bất lợi**  Giữ nguyên đề nghị, tắt mọi client rồi khởi động lại. Không tạo đề nghị khác, không tự duyệt và không giữ worker cho lượt đang chờ.
5. **Chứng cứ và điều kiện đạt**  ID, giờ DB, số hàng và lease. Đúng một đề nghị, chưa có tác động công bố.
6. **Nếu không đạt**  Thu hồi đề nghị bất nhất, vô hiệu phiên bản cũ và lập đề nghị mới từ nguồn đã xác nhận.

**Hồi quy W4.1**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w4-2"></a>

### W4.2 • Quyết định duyệt bằng CLI (P0)

**Phụ thuộc**  [W4.1](#w4-1)  
**Nguồn**  I · D · O  
**Kiểm thêm**  [A02](#a02), [A03](#a03), [A04](#a04), [A06](#a06), [A07](#a07)

1. **Kiểm đầu vào**  Kiểm tra danh tính và thời hạn thực. Tạo các đề nghị riêng qua quy trình chuẩn cho từng nhánh, không sửa bảng để đổi trạng thái.
2. **Thực hiện**  Khóa theo thứ tự turn, call, approval. Kiểm tra membership, version, hash và giờ DB. Ghi quyết định và chuyển lượt nguyên tử.
3. **Thử đường chính**  Chủ thể được phép xác nhận hoặc từ chối trên các lượt riêng. Gửi lại cùng quyết định với khóa cũ. Đọc biên nhận và event từ DB.
4. **Thử nhánh bất lợi**  Thử tài khoản khác, quyết định trái nhau đồng thời, thời hạn đã trôi và nháp đã thay đổi. Chỉ quyết định hợp lệ đầu tiên được chấp nhận.
5. **Chứng cứ và điều kiện đạt**  Kết quả HTTP và DB cho từng nhánh. Từ chối và hết hạn không tạo publication, lỗi quyền không lộ nội dung.
6. **Nếu không đạt**  Đóng cổng duyệt nếu quyết định sai. Bảo toàn nhật ký, xử lý thủ công lượt không nhất quán.

**Hồi quy W4.2**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w4-3"></a>

### W4.3 • Công bố đúng bản trong PostgreSQL (P0)

**Phụ thuộc**  [W4.2](#w4-2)  
**Nguồn**  I · O · V · D  
**Kiểm thêm**  [A01](#a01), [A05](#a05), [A08](#a08)

1. **Kiểm đầu vào**  Xác nhận đích thử được phép có đúng thành viên. Lưu digest và biên nhận duyệt trước khi worker nhận việc.
2. **Thực hiện**  Kiểm tra lại scope, policy, phiên bản, hạn và cờ hủy. Ràng buộc duy nhất theo call_id, ghi publication và kết quả cuối cùng giao dịch.
3. **Thử đường chính**  Duyệt rồi xem từ tài khoản đọc thật. So byte bản công bố với bản được duyệt, đếm theo call_id và kiểm tra số tiền bằng V.
4. **Thử nhánh bất lợi**  Thu hồi quyền sau duyệt hoặc để hết hạn thật trước ghi. Thử lại sau mất phản hồi commit. Không ghi trái phép, không tạo bản thứ hai.
5. **Chứng cứ và điều kiện đạt**  Biên nhận, digest và số hàng theo từng call. Bản hợp lệ đúng một, bản không hợp lệ bằng không.
6. **Nếu không đạt**  Ngừng xuất bản. Hạn chế truy cập bản sai, giữ audit, xử lý thu hồi bằng thao tác riêng có quyền.

**Hồi quy W4.3**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w4-4"></a>

### W4.4 • Gây gián đoạn có kiểm soát (P0)

**Phụ thuộc**  [W4.3](#w4-3), [W2.5](#w2-5)  
**Nguồn**  H · O · D · I  
**Kiểm thêm**  [R07](#r07), [R08](#r08)

1. **Kiểm đầu vào**  Chỉ dùng DB thử được phép, có backup. Ghi danh sách tiến trình và ranh giới giao dịch, định trước số lần chạy và cách đếm.
2. **Thực hiện**  Đặt điểm dừng chỉ trong bản test trước và sau ghi nháp, chờ duyệt, quyết định, công bố. Dùng tiến trình và kết nối thật.
3. **Thử đường chính**  Mỗi lần tạo lượt mới có quyền, chủ động ngắt rồi khởi động lại. Đối chiếu lease, seq, trạng thái, call_id và số lần ghi sau từng điểm.
4. **Thử nhánh bất lợi**  Chạy R03, R04, R06, R07 lặp theo số đăng ký và R08 hai phía commit. Tắt đối tượng thử duy nhất, không đổi clock hệ thống hay sửa dữ liệu.
5. **Chứng cứ và điều kiện đạt**  Ma trận lần chạy gồm cả lỗi, vị trí ngắt, thời gian phục hồi, số tác động. Không chấp nhận bất kỳ lần sai quyền hoặc trùng bản.
6. **Nếu không đạt**  Cô lập lượt sai, giữ snapshot tối thiểu, khôi phục môi trường thử và thêm hồi quy tại đúng ranh giới lỗi.

**Hồi quy W4.4**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w4-5"></a>

### W4.5 • Bàn giao mốc công bố nội bộ (P0)

**Phụ thuộc**  [W4.4](#w4-4), [W3.5](#w3-5)  
**Nguồn**  O · V · I · D  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chốt phạm vi có bằng chứng, quyền trình chiếu và số liệu được phép công khai. Che dữ liệu ngay tại nguồn ghi màn hình.
2. **Thực hiện**  Viết quyết định kiến trúc về lease, quyết định duyệt, giao dịch và giới hạn khi gửi ngoài. Quay một phiên mới trong môi trường thử.
3. **Thử đường chính**  Người kiểm tra độc lập lần theo nguồn, digest, quyết định đến publication. Chạy lại lệnh từ hướng dẫn và đối chiếu kết quả.
4. **Thử nhánh bất lợi**  Kiểm tra đường từ chối và rà video, history terminal, log để phát hiện thông tin chưa được phép. Thiếu quyền trình chiếu thì chỉ đánh giá nội bộ.
5. **Chứng cứ và điều kiện đạt**  Biên bản kiểm tra, ID chạy, ADR và danh mục phần chưa đạt. Chỉ tuyên bố những nhánh đã quan sát.
6. **Nếu không đạt**  Gỡ bản demo không đạt khỏi gói phát hành. Khóa việc chia sẻ, giữ lỗi và lịch sử sửa.

**Hồi quy W4.5**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

## Model thật

<a id="w5-1"></a>

### W5.1 • Xác nhận model chạy trên máy (P0)

**Phụ thuộc**  [D03](#d03), [W1.4](#w1-4)  
**Nguồn**  H · L · G  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Đọc trạng thái dịch vụ, danh sách model thực và dung lượng còn trống. Chọn model đã cài có quyền dùng. Chưa có model thì ghi BLOCKED_ENV.
2. **Thực hiện**  Ghi tên, digest, server, các giới hạn thực. Chạy riêng từng cấu hình trên cùng tác vụ đọc metadata, đo tài nguyên và thời gian.
3. **Thử đường chính**  Người dùng thực gửi câu hỏi về nguồn đã khóa. So giá trị trả về và nguồn với GitHub. Tách khởi động nguội khỏi lần kế tiếp.
4. **Thử nhánh bất lợi**  Dừng riêng dịch vụ thử được phép hoặc ngắt kết nối client. Kiểm tra ứng dụng báo không sẵn sàng, không gửi ra cloud và không tạo câu trả lời thay thế.
5. **Chứng cứ và điều kiện đạt**  Log cục bộ đo thực, phiên bản, độ trễ, bộ nhớ và sai lệch. Chỉ xác nhận đã chạy khi có kết quả thật.
6. **Nếu không đạt**  Quay về tra cứu trực tiếp có nhãn. Giữ lỗi kết nối hoặc tài nguyên để thử lại.

**Hồi quy W5.1**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w5-2"></a>

### W5.2 • Adapter nhận phản hồi mô hình (P0)

**Phụ thuộc**  [W5.1](#w5-1), [W3.2](#w3-2)  
**Nguồn**  L · G · D  
**Kiểm thêm**  [C05](#c05), [C10](#c10)

1. **Kiểm đầu vào**  Thu một phản hồi thật có lựa chọn công cụ, quyền lưu dấu vết và cách xác nhận usage. Dữ liệu riêng chỉ xử lý tại chỗ.
2. **Thực hiện**  Chuẩn hóa Final, ToolProposal, Failure. Ghép từng phần theo attempt, kiểm tra JSON đầy đủ và schema trước khi thực thi.
3. **Thử đường chính**  Chạy yêu cầu được cấp quyền, so call thật ở adapter, policy, handler và câu trả lời. Đối chiếu token nếu server có báo.
4. **Thử nhánh bất lợi**  Ngắt kết nối khi phản hồi thật đang truyền dở. Không được gọi tool từ phần dở. Khi usage vắng ghi chưa biết, không sửa payload để tạo ca.
5. **Chứng cứ và điều kiện đạt**  ID lần thử, số byte và số lần handler chạy, bằng chứng đối chiếu số liệu. Mỗi lần ngắt phải có lỗi rõ.
6. **Nếu không đạt**  Tắt streaming cho cấu hình lỗi và giữ thông báo trạng thái. Không dùng lại nội dung dở của lần trước.

**Hồi quy W5.2**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w5-3"></a>

### W5.3 • Giới hạn vòng lặp và chi phí (P0)

**Phụ thuộc**  [W5.2](#w5-2)  
**Nguồn**  L · H · D  
**Kiểm thêm**  [C06](#c06), [C07](#c07), [C08](#c08), [C09](#c09)

1. **Kiểm đầu vào**  Đặt trần lượt gọi, thời gian và ngân sách bằng cấu hình thử được ghi trước. Khóa đường ra dịch vụ ngoài cho chế độ cục bộ.
2. **Thực hiện**  Tính cả lần sửa và retry. Trước mỗi lệnh kiểm tra thời gian còn lại, quyền, dấu vết call và thay đổi nguồn. Ghi lý do dừng.
3. **Thử đường chính**  Đo một yêu cầu hợp lệ qua model thật. Đếm số request tại tiến trình gọi, đích và số call đã ghi trong DB.
4. **Thử nhánh bất lợi**  Đặt trần thấp hơn nhu cầu thực đã quan sát. Chạy lại cùng tác vụ, kiểm tra dừng trước request vượt trần. Lặp tool hoặc sai schema chỉ tính nếu thật sự xảy ra.
5. **Chứng cứ và điều kiện đạt**  Bảng đếm, deadline, mã dừng và bằng chứng không gửi ra ngoài. Tách điều kiện đã thử khỏi lỗi model chưa gặp.
6. **Nếu không đạt**  Ngắt router lỗi, khóa phát sinh chi phí và xem lại các call chưa có kết quả.

**Hồi quy W5.3**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w5-4"></a>

### W5.4 • Đóng gói ngữ cảnh và nén lịch sử (P0)

**Phụ thuộc**  [W5.3](#w5-3), [W2.3](#w2-3)  
**Nguồn**  L · Q · D  
**Kiểm thêm**  [C01](#c01), [C02](#c02), [C03](#c03), [C04](#c04)

1. **Kiểm đầu vào**  Chọn hội thoại thật đã được phép, đánh dấu quyết định bắt buộc, nguồn, cặp call và result trước khi chạy. Ghi cách đếm token.
2. **Thực hiện**  Tính giới hạn theo request thực, dành chỗ trả lời. Chọn lượt đã đóng để nén. Lưu liên kết về nguồn và phiên bản prompt.
3. **Thử đường chính**  So quyết định, ID và nguồn trước sau. Đo token bằng tokenizer phù hợp. Kiểm tra cả chuỗi tool, không cắt đôi cặp gọi và trả.
4. **Thử nhánh bất lợi**  Giảm ngân sách theo cấu hình thử để phần bắt buộc không vừa. Hệ thống phải dừng có lý do. Không lặp câu, nối hội thoại hoặc đệm chữ để đủ số lượt.
5. **Chứng cứ và điều kiện đạt**  Bảng đối chiếu từng quyết định, token đo hoặc ước tính có nhãn, số lượt thực và lý do thiếu. Kiểm tra riêng C03.
6. **Nếu không đạt**  Vô hiệu summary bị sai, dựng từ nguồn còn hiệu lực hoặc yêu cầu thu hẹp đầu vào.

**Hồi quy W5.4**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w5-5"></a>

### W5.5 • Chấm tác vụ AI bằng đối chứng (P0)

**Phụ thuộc**  [W5.4](#w5-4), [W3.4](#w3-4)  
**Nguồn**  Q · L · O · V  
**Kiểm thêm**  [T10](#t10)

1. **Kiểm đầu vào**  Khóa yêu cầu gốc do người dùng đặt, đáp án nghiệp vụ từ V và quyền xử lý bằng model cục bộ. Chia câu phát triển và câu giữ lại trước chạy.
2. **Thực hiện**  Lập runner ghi từng trial, model, prompt, tool, kết quả, thời gian và lỗi. Dùng hàm tính riêng hoặc quy trình thủ công đã xác nhận làm mốc.
3. **Thử đường chính**  Chạy từng yêu cầu với cùng dữ liệu và quyền. Kiểm tra công cụ, số, lý do loại, nguồn, trạng thái chờ duyệt và số tác động ghi.
4. **Thử nhánh bất lợi**  Rà mọi lần sai. T10 chỉ đạt khi có câu số liệu sai thực từ model và bị hệ thống loại. Không tự soạn câu trả lời sai, không bỏ trial xấu.
5. **Chứng cứ và điều kiện đạt**  Báo cáo từng lượt, tử và mẫu, lỗi đầu tiên và sai lệch giữa model với đối chứng. Không gộp log cũ với lần chạy trực tiếp.
6. **Nếu không đạt**  Giữ chế độ lập nháp từ số liệu xác định, dừng tự động hóa nhánh sai và thêm ca hồi quy từ lỗi đã ghi.

**Hồi quy W5.5**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

## Bộ nhớ

<a id="w6-1"></a>

### W6.1 • Hồ sơ có nguồn và phiên bản (P0)

**Phụ thuộc**  [W1.2](#w1-2), [W5.2](#w5-2)  
**Nguồn**  I · Q · D  
**Kiểm thêm**  [M01](#m01), [M02](#m02), [M03](#m03)

1. **Kiểm đầu vào**  Chọn một thuộc tính có xác nhận trực tiếp của chủ thể. Tách câu người dùng khỏi nội dung tài liệu. Xác định phạm vi dự án và mặc định chung.
2. **Thực hiện**  Tạo migration facts, một phiên bản hiện hành theo key và scope. Tách đề xuất từ model khỏi thao tác xác nhận của người dùng.
3. **Thử đường chính**  Ghi xác nhận thật, đăng nhập lại và đối chiếu nguồn. Khi có thay đổi thực, kiểm tra bản cũ đóng, bản mới có chủ thể và giờ xác nhận.
4. **Thử nhánh bất lợi**  Dùng revision trước đó khi đã có thay đổi, hoặc dùng người không có quyền sửa. Kiểm tra không ghi đè. Không gán sở thích giả để tạo lịch sử.
5. **Chứng cứ và điều kiện đạt**  Dòng thời gian và biên nhận đồng ý đã che nội dung. Phiên bản hợp lệ duy nhất trong phạm vi.
6. **Nếu không đạt**  Ngừng tự nạp khóa có tranh chấp, yêu cầu xác nhận lại và vô hiệu cache liên quan.

**Hồi quy W6.1**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w6-2"></a>

### W6.2 • Tìm kiếm tiếng Việt và nhãn chuẩn (P0)

**Phụ thuộc**  [W6.1](#w6-1)  
**Nguồn**  Q · I · D  
**Kiểm thêm**  [M04](#m04), [M05](#m05)

1. **Kiểm đầu vào**  Chọn tài liệu có quyền dùng, câu hỏi do người thật đặt và người đọc độc lập đánh dấu đoạn đúng. Lưu phiên bản, chia theo tài liệu và thời điểm.
2. **Thực hiện**  Tách đoạn có vị trí, index GIN, lưu trường mã riêng. Lọc ACL và version trong truy vấn. Đưa nguồn vào từng kết quả.
3. **Thử đường chính**  Chạy FTS trên tập đã khóa. Đọc từng nguồn, so ID tại top 5 với nhãn đã có. Báo riêng câu không có đáp án.
4. **Thử nhánh bất lợi**  Thu hồi quyền một nguồn có trong kết quả, chạy lại bằng danh tính cũ. Không được lộ tiêu đề, đoạn cắt, URL hoặc số liệu ngoài phạm vi.
5. **Chứng cứ và điều kiện đạt**  Danh sách xếp hạng, nhãn và ca sai có người rà. Thiếu nhãn giữ lại thì chưa công bố Recall.
6. **Nếu không đạt**  Tắt chỉ mục sai quyền, kiểm tra truy vấn SQL và xây lại từ nguồn được cấp.

**Hồi quy W6.2**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w6-3"></a>

### W6.3 • Tạo embedding bằng model cục bộ (P1)

**Phụ thuộc**  [W6.2](#w6-2)  
**Nguồn**  L · Q · D · H  
**Kiểm thêm**  [M07](#m07)

1. **Kiểm đầu vào**  Đọc model embedding có sẵn, đo kích thước vector thật, ghi phiên bản tiền xử lý và tài nguyên. Xác định đoạn đủ quyền.
2. **Thực hiện**  Lưu vector theo revision, tách chỉ mục theo model. Từ chối chiều không khớp, tìm chính xác trên tập nhỏ trước tối ưu.
3. **Thử đường chính**  So kết quả top đầu của DB với phép tính cosine độc lập trên cùng vector và cùng ACL. Kiểm tra vector mới chỉ phục vụ nguồn còn quyền.
4. **Thử nhánh bất lợi**  Dùng vector thật của phiên bản khác nếu có. Tắt adapter để kiểm tra FTS còn hoạt động. Không tự tạo vector hoặc điền số 0.
5. **Chứng cứ và điều kiện đạt**  Revision, kích thước, độ lệch quan sát và ID xếp hạng. Chưa có model khác chiều thì M07 chưa đạt.
6. **Nếu không đạt**  Trỏ truy vấn về FTS và giữ index cũ cho tới khi kiểm xong dữ liệu chuyển đổi.

**Hồi quy W6.3**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w6-4"></a>

### W6.4 • Đánh giá tìm kiếm kết hợp (P1)

**Phụ thuộc**  [W6.3](#w6-3)  
**Nguồn**  Q · L · D  
**Kiểm thêm**  [M06](#m06), [M08](#m08)

1. **Kiểm đầu vào**  Chốt tập truy vấn, nhãn, top K, hằng số RRF và cách phá hòa trước khi xem kết quả cuối. Lưu hash cấu hình.
2. **Thực hiện**  Lấy hai danh sách thật, hợp theo ID, thứ hạng bắt đầu tại 1. Nhánh vắng đóng góp 0. Khử trùng và giữ nguồn.
3. **Thử đường chính**  Trên cùng tập có quyền, so FTS, vector và RRF. Tính lại thứ hạng từ log hai danh sách bằng công cụ độc lập.
4. **Thử nhánh bất lợi**  Tắt adapter ở môi trường thử rồi chạy cùng truy vấn. Chỉ trả nguồn có quyền của nhánh còn lại, đánh dấu suy giảm. Không chọn lọc câu RRF thắng.
5. **Chứng cứ và điều kiện đạt**  Bảng đối chiếu từng câu và số lần tốt hơn, bằng hoặc kém hơn. Chỉ ghi chênh lệch khi cùng mẫu số và cấu hình.
6. **Nếu không đạt**  Giữ phương án đã được xác nhận có chất lượng và quyền phù hợp. Lưu lý do nếu chưa bật RRF.

**Hồi quy W6.4**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w6-5"></a>

### W6.5 • Thu hồi dữ liệu và giới hạn skill (P0)

**Phụ thuộc**  [W6.2](#w6-2)  
**Nguồn**  I · Q · D  
**Kiểm thêm**  [M09](#m09), [M10](#m10)

1. **Kiểm đầu vào**  Chọn nguồn thực được phép thu hồi trong bản sao thử và skill thực đã duyệt. Kiểm kê liên kết tới embedding, summary và cache.
2. **Thực hiện**  Đánh dấu nguồn hết quyền trong giao dịch, tăng revision và chặn job cũ ghi lại. Tách quyền runtime khỏi nội dung skill.
3. **Thử đường chính**  Truy vấn trước, thu hồi theo quyền rồi truy vấn lại FTS, cache, context mới, vector nếu bật. Kiểm tra dọn dữ liệu và sao lưu.
4. **Thử nhánh bất lợi**  Cho job thật chạy qua thời điểm thu hồi. Kiểm tra không tái tạo nguồn. Nạp skill trong vai trò ít quyền, quyền sau nạp phải bằng hoặc thấp hơn trước.
5. **Chứng cứ và điều kiện đạt**  Ma trận nơi đã kiểm, số tham chiếu còn lại và hạn xóa backup. Chưa kiểm lớp nào thì ghi rõ lớp đó.
6. **Nếu không đạt**  Khóa đọc lớp còn dữ liệu, dừng job cũ. Không khôi phục nguồn người dùng đã yêu cầu quên.

**Hồi quy W6.5**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

## Web và CLI

<a id="w7-1"></a>

### W7.1 • Chat Web và quyền truy cập nháp (P0)

**Phụ thuộc**  [W4.3](#w4-3), [W2.4](#w2-4)  
**Nguồn**  B · I · O · D  
**Kiểm thêm**  [U07](#u07)

1. **Kiểm đầu vào**  Chọn tài khoản sở hữu, tài khoản chỉ đọc, nháp và bản công bố đã kiểm. Xác nhận dùng origin và cookie đúng môi trường.
2. **Thực hiện**  Xây chọn nguồn, tạo lượt, hiển thị bước đã xác minh, link nguồn và nháp. Bảo vệ request ghi và tải file. Không nhúng token vào URL.
3. **Thử đường chính**  Tạo lượt ở trình duyệt thật, tải lại giữa các bước. So turn_id, artifact, nội dung và nguồn sau tải với API và DB.
4. **Thử nhánh bất lợi**  Dùng tài khoản đọc chung thử mở nháp hoặc tệp gốc bằng ID trước và sau công bố. Không lộ bản riêng qua cache, API hay giao diện.
5. **Chứng cứ và điều kiện đạt**  Luồng trình duyệt đã lọc, mã HTTP và kiểm tra quyền. Chỉ bản chung đã duyệt mới được đọc đúng phạm vi.
6. **Nếu không đạt**  Đóng route bị lộ, vô hiệu cache và gửi người dùng về CLI đã kiểm.

**Hồi quy W7.1**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w7-2"></a>

### W7.2 • Nối lại SSE trên trình duyệt (P0)

**Phụ thuộc**  [W7.1](#w7-1)  
**Nguồn**  B · D · I  
**Kiểm thêm**  [U04](#u04)

1. **Kiểm đầu vào**  Ghi số thứ tự sự kiện thật tại DB, trạng thái UI, phiên và mốc cuối client xử lý.
2. **Thực hiện**  Xử lý kết nối lại theo mốc, khử trùng, lấy snapshot khi thiếu đoạn, bỏ phần trả lời tạm của attempt cũ.
3. **Thử đường chính**  Ngắt mạng của tab thử khi có event mới, tiếp tục ở CLI, rồi nối lại. So toàn bộ chuỗi và trạng thái cuối với DB.
4. **Thử nhánh bất lợi**  Mở tab thứ hai có mốc cũ, làm mới nhiều lần. Kiểm tra không thêm nút duyệt, nháp, văn bản hay tác động thứ hai.
5. **Chứng cứ và điều kiện đạt**  Trace trình duyệt đã bỏ header bí mật, chuỗi seq và ảnh cuối. Không mất event đã commit.
6. **Nếu không đạt**  Vô hiệu cập nhật tăng dần khi sai lệch. Dùng snapshot sau khi xác minh quyền lại.

**Hồi quy W7.2**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w7-3"></a>

### W7.3 • Hộp duyệt và xử lý trạng thái cũ (P0)

**Phụ thuộc**  [W7.2](#w7-2)  
**Nguồn**  B · I · O · D  
**Kiểm thêm**  [U03](#u03), [U06](#u06)

1. **Kiểm đầu vào**  Chốt nháp thật, người nhận, revision, thời hạn và người duyệt. Ghi khả năng xem đủ nội dung trên thiết bị dùng để thử.
2. **Thực hiện**  Hiện nội dung, đích, hạn và lý do. Tách đã duyệt khỏi đã đăng, khóa nút lúc gửi. Xử lý 409 và 410 bằng dữ liệu server.
3. **Thử đường chính**  Duyệt một lượt từ bàn phím. Kiểm tra giao diện hẹp ở 360 px, mở liên kết bằng chứng, đối chiếu hash và biên nhận từ API.
4. **Thử nhánh bất lợi**  Ở tab khác quyết định trước, sau đó bấm tab cũ. Tab cũ phải cập nhật hoặc báo xung đột, không đổi quyết định đã ghi.
5. **Chứng cứ và điều kiện đạt**  Ảnh đã che, trình tự focus, phản hồi và số quyết định. Không có mặc định tự duyệt hoặc bỏ qua đích.
6. **Nếu không đạt**  Tắt nút ghi nếu không xác định được phiên bản mới nhất. Bắt buộc xem lại bản đã làm mới.

**Hồi quy W7.3**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w7-4"></a>

### W7.4 • Trace, chi phí và dữ liệu được phép hiện (P1)

**Phụ thuộc**  [W7.2](#w7-2), [W5.3](#w5-3)  
**Nguồn**  B · L · I · D  
**Kiểm thêm**  [U05](#u05)

1. **Kiểm đầu vào**  Chọn lượt thật có chờ duyệt, lần gọi model và usage nếu có. Lập danh sách trường duy nhất được phép hiển thị.
2. **Thực hiện**  Xây bảng thời gian theo trace_id và attempt. Tách thời gian chờ người. Lọc dữ liệu tại server, tách giá chưa biết khỏi 0.
3. **Thử đường chính**  So thời gian với event DB, số lần gọi với adapter, chi phí với bảng giá được phép dùng. Thiếu đơn giá phải để chưa xác định.
4. **Thử nhánh bất lợi**  Đọc bằng tài khoản ngoài phạm vi. Đối chiếu trường đầu ra với danh sách cho phép mà không đưa khóa thật vào test. Kiểm tra cả file tải về.
5. **Chứng cứ và điều kiện đạt**  Bảng đối chiếu từng trường và sai khác thời gian. Không xuất prompt, credential, nội dung tệp riêng hoặc suy luận nội bộ.
6. **Nếu không đạt**  Tắt xuất trace và hạn chế quyền đọc. Xử lý phần rò rỉ trước khi bật lại.

**Hồi quy W7.4**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w7-5"></a>

### W7.5 • Nghiệm thu xuyên CLI và Web (P0)

**Phụ thuộc**  [W7.3](#w7-3), [W4.4](#w4-4)  
**Nguồn**  B · I · D · O · V  
**Kiểm thêm**  [U01](#u01), [U02](#u02)

1. **Kiểm đầu vào**  Chuẩn bị hai phiên thật độc lập, người duyệt được phép, DB quan sát và nơi nhận nội bộ. Khóa các lô đơn đã đối soát.
2. **Thực hiện**  Cấu hình bài đo trình duyệt cuối luồng chạy qua API thật. Lưu mốc ở UI, CLI và DB, không can thiệp trực tiếp quyết định.
3. **Thử đường chính**  Tạo từ CLI và duyệt trên Web. Tạo từ Web và từ chối trên CLI. Cả hai kênh phải khớp số liệu, biên nhận và trạng thái.
4. **Thử nhánh bất lợi**  Mất kết nối ngay sau khi gửi quyết định, mở lại cả hai kênh. Xác nhận lượt duyệt có một publication, lượt từ chối không có.
5. **Chứng cứ và điều kiện đạt**  Bằng chứng hai chiều, mã chạy, số quyết định và số tác động. Lưu cả nhánh lỗi.
6. **Nếu không đạt**  Khóa kênh lỗi nếu khác trạng thái. Đối soát theo DB trước khi cho phép gửi lại.

**Hồi quy W7.5**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

## Phát hành

<a id="w8-1"></a>

### W8.1 • Khóa danh mục kiểm thử và điều kiện phát hành (P0)

**Phụ thuộc**  [W7.5](#w7-5), [W4.5](#w4-5), [W5.5](#w5-5), [W6.5](#w6-5)  
**Nguồn**  H · D · Q  
**Kiểm thêm**  [U10](#u10)

1. **Kiểm đầu vào**  Đối chiếu 60 mã gốc với mô tả đã chuyển sang dữ liệu thật, ca theo từng công việc và phiên bản mã. Kiểm kê nguồn thiếu từ ngày đầu.
2. **Thực hiện**  Tạo registry theo ID với hàm chạy, nguồn, đối chứng, ưu tiên, phiên bản và bằng chứng. Tách 56 ca P0, 4 ca P1 và ca mở rộng.
3. **Thử đường chính**  So danh sách ID trong báo cáo với danh sách bắt buộc bằng phép hiệu hai chiều. Rà xem test thực thi đến assertion và đúng nguồn.
4. **Thử nhánh bất lợi**  Chạy kiểm tra trên trạng thái dự án chưa đủ chứng cứ. Phải thấy danh mục thiếu, lỗi hoặc chưa triển khai, không có kết luận đạt.
5. **Chứng cứ và điều kiện đạt**  Danh sách đầy đủ, ID trùng hoặc thiếu và cách xử lý. Chưa đủ P0 thì trạng thái phát hành vẫn bị chặn.
6. **Nếu không đạt**  Khóa nhãn phiên bản, khôi phục danh mục đã duyệt. Không giảm mẫu số hoặc đổi ưu tiên để làm đẹp kết quả.

**Hồi quy W8.1**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w8-2"></a>

### W8.2 • Đo AI, truy xuất và giá trị sử dụng (P0)

**Phụ thuộc**  [W8.1](#w8-1)  
**Nguồn**  Q · L · O · V · I  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Đăng ký tập giữ lại, quyền, số lần chạy, tiêu chí và đối chứng thủ công trước khi chạy. Loại dữ liệu học trùng với tập cuối theo nguồn.
2. **Thực hiện**  Thu yêu cầu đúng nguyên văn, bấm giờ bắt đầu và kết thúc ở cùng điểm. Ghi model, token, retry, thời gian chờ, kết quả và nguồn.
3. **Thử đường chính**  Chấm bằng V và nhãn đã khóa. Tính lại tỷ lệ thành công, Recall@5, p50, p95 và trung vị chênh lệch thời gian từ log gốc.
4. **Thử nhánh bất lợi**  So ID trial dự kiến với thực tế. Không thay lỗi bằng chạy lại tốt hơn. Cặp thiếu, thời gian thủ công bằng 0 hoặc thiếu nhãn phải công bố riêng.
5. **Chứng cứ và điều kiện đạt**  Bảng tính lại độc lập, tử số và mẫu số, cấu hình, sai lệch và giới hạn sử dụng. Không suy rộng kết quả ngoài mẫu.
6. **Nếu không đạt**  Rút tuyên bố thiếu cơ sở. Bảo toàn log gốc. Nếu phải đổi tiêu chí thì mở vòng đo mới.

**Hồi quy W8.2**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w8-3"></a>

### W8.3 • Cài mới và phục hồi từ bản sao (P0)

**Phụ thuộc**  [W8.1](#w8-1)  
**Nguồn**  H · D · I · O  
**Kiểm thêm**  [U08](#u08), [U09](#u09)

1. **Kiểm đầu vào**  Chọn backup của DB thử thật được phép, ghi hash và số bản ghi từng bảng. Bảo đảm hệ đích cách ly worker, webhook và outbox.
2. **Thực hiện**  Cài từ mã đã khóa vào volume mới. Chạy migration, phục hồi vào DB khác, phát lại danh sách thu hồi trước khi cho phép đọc.
3. **Thử đường chính**  So số lượt, digest nguồn, bản công bố, trạng thái phê duyệt và phạm vi đọc với mốc trước backup. Đo thời gian bằng đồng hồ thực.
4. **Thử nhánh bất lợi**  Đọc nguồn đã thu hồi sau backup bằng tài khoản cũ. Kiểm tra không tái cấp quyền, không gửi lại thông báo và không ghi ra hệ thống gốc.
5. **Chứng cứ và điều kiện đạt**  Biên bản cài sạch và restore, thời gian thực, chênh lệch và số tác động ngoài. Không gọi là đạt nếu chỉ tạo được file backup.
6. **Nếu không đạt**  Giữ DB gốc nguyên trạng. Ngắt môi trường khôi phục lỗi, chỉ chuyển khi kiểm tra độc lập khớp.

**Hồi quy W8.3**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w8-4"></a>

### W8.4 • Hướng dẫn chạy, video và hồ sơ năng lực (P0)

**Phụ thuộc**  [W8.2](#w8-2), [W8.3](#w8-3)  
**Nguồn**  H · B · I  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chọn kết quả đã rà và được phép công khai. Liệt kê từng khẳng định có thể chứng minh, URL hoặc ID chứng cứ và giới hạn.
2. **Thực hiện**  Viết hướng dẫn từ máy sạch, quay thao tác thành công và từ chối, ghi cấu hình và dữ liệu được phép. Để trống thành tích chưa đo.
3. **Thử đường chính**  Người khác chạy đúng lệnh từ hướng dẫn. Đối chiếu số liệu trong video và README với báo cáo thô cùng phiên bản.
4. **Thử nhánh bất lợi**  Rà frame, địa chỉ, tên, clipboard, log, lịch sử lệnh và quyền nguồn. Không được trình chiếu dữ liệu cá nhân nếu thiếu quyền.
5. **Chứng cứ và điều kiện đạt**  Checklist tái lập và bảng khẳng định tới bằng chứng. Không đưa dữ liệu người dùng vào gói công khai.
6. **Nếu không đạt**  Rút tài liệu sai và quay lại với nguồn được phép. Không gửi hay đăng ra ngoài nếu chưa được ủy quyền.

**Hồi quy W8.4**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="w8-5"></a>

### W8.5 • Quyết định phát hành và theo dõi sau phát hành (P0)

**Phụ thuộc**  [W8.4](#w8-4), [W8.3](#w8-3)  
**Nguồn**  H · I · D  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chốt bản mã, phạm vi P0, tính năng P1 hoặc P2 bật thật, người chịu trách nhiệm và phiên bản có thể phục hồi.
2. **Thực hiện**  Đối chiếu mọi bước, test, nguồn, phản biện độc lập và bản build. Kiểm tra quyền dữ liệu còn hiệu lực. Lập phiếu bản phát hành và phương án quay lại.
3. **Thử đường chính**  Kiểm lại gói cài trong môi trường sạch, thử một lượt đọc và một lượt bị từ chối. Theo dõi lỗi sau khi triển khai được cho phép.
4. **Thử nhánh bất lợi**  Tìm bằng chứng thiếu, hash lệch hoặc lần thử thất bại chưa xử lý. Bất kỳ lỗi quyền, ghi kép hay dữ kiện sai đều chặn phát hành.
5. **Chứng cứ và điều kiện đạt**  Phiếu quyết định, hash bản build, danh sách chức năng bật, người rà, lỗi tồn và mốc kiểm lại. Không tự tạo tag hay phát hành công khai.
6. **Nếu không đạt**  Dừng tác vụ ghi, về phiên bản đã kiểm. Đối soát các tác động đã xảy ra trước khi nhận việc mới.

**Hồi quy W8.5**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

## Mở rộng

<a id="x01"></a>

### X01 • Đọc nguồn thật qua MCP (P2)

**Phụ thuộc**  [W5.3](#w5-3), [W3.2](#w3-2)  
**Nguồn**  G · E · I  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Kiểm tra server được phép, transport, danh mục, digest schema và tài khoản có quyền đọc tối thiểu. Chọn một release đã chụp.
2. **Thực hiện**  Kết nối SDK, ánh xạ tên theo server, khóa schema và buộc gọi qua policy, timeout, giới hạn đầu ra.
3. **Thử đường chính**  Dùng tool đọc ID thật rồi đối chiếu tag, thời điểm và URL với API GitHub độc lập với MCP.
4. **Thử nhánh bất lợi**  Tắt kết nối hoặc thu hồi quyền trên server thử. Không dùng credential khác, không ngầm mở quyền ghi hoặc gọi server chưa duyệt.
5. **Chứng cứ và điều kiện đạt**  Phiên bản, log đã lọc, ID nguồn và mã lỗi. Hai đường đọc khớp. Không đưa token vào trace.
6. **Nếu không đạt**  Vô hiệu server, thu hồi quyền tạm và giữ công cụ tra cứu nội bộ.

**Hồi quy X01**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="x02"></a>

### X02 • Tìm kiếm và tổng hợp tài liệu công khai (P2)

**Phụ thuộc**  [X01](#x01), [W6.2](#w6-2)  
**Nguồn**  G · E · Q  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chọn câu hỏi thật, danh sách nguồn được phép truy cập và phạm vi thông tin được gửi ra ngoài. Loại truy vấn có dữ liệu riêng.
2. **Thực hiện**  Cấp quyền theo đích, hạn chế đường dẫn sau chuyển hướng, lưu giờ đọc, link và đoạn bằng chứng cần thiết. Xử lý nội dung web như dữ liệu.
3. **Thử đường chính**  Đối chiếu từng nhận định với trang gốc và thời điểm truy cập. Đếm số ý có bằng chứng và số ý chưa đủ căn cứ.
4. **Thử nhánh bất lợi**  Cắt truy cập một nguồn đã cấp ở môi trường thử. Kết quả phải báo phần thiếu và không suy đoán nội dung chưa đọc.
5. **Chứng cứ và điều kiện đạt**  Bảng nhận định, nguồn, quyền và giờ truy cập. Không gán nguồn cho ý không được chứng minh.
6. **Nếu không đạt**  Tắt adapter web và dùng tài liệu sẵn có được phép, công bố giới hạn phạm vi.

**Hồi quy X02**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="x03"></a>

### X03 • Tác vụ con đọc độc lập (P2)

**Phụ thuộc**  [X02](#x02), [W5.3](#w5-3)  
**Nguồn**  E · Q · I · D  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chọn công việc thật cần ít nhất hai nguồn được phép, xác định ngân sách và quyền của cha trước chạy.
2. **Thực hiện**  Tạo task con có liên kết cha, cấp ngân sách trong giao dịch, không cho ghi, tự duyệt hoặc cấp tiếp quyền. Giới hạn độ sâu và trạng thái hủy.
3. **Thử đường chính**  Chạy từng phần và tổng hợp. So bằng chứng con với nguồn, tổng số call với giới hạn, kết quả cha với nhận định có căn cứ.
4. **Thử nhánh bất lợi**  Hủy cha khi một con còn chạy hoặc thu hồi nguồn của con. Không nạp kết quả đến muộn hay nguồn đã mất quyền.
5. **Chứng cứ và điều kiện đạt**  Trace cha con, tổng chi phí và danh sách quyền. Kết quả thiếu được ghi rõ, không có quyền mở rộng.
6. **Nếu không đạt**  Ngừng cấp con, hủy phần còn chạy, thu hồi quyền và tiếp tục đường xử lý tuần tự đã kiểm.

**Hồi quy X03**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="x04"></a>

### X04 • Sandbox Python theo nhu cầu thật (P2)

**Phụ thuộc**  [W3.2](#w3-2), [W8.3](#w8-3)  
**Nguồn**  H · G · E  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chọn tác vụ xử lý metadata thực, mã đã rà và môi trường chạy riêng. Xác minh người gọi không có quyền trực tiếp lên daemon.
2. **Thực hiện**  Cấu hình runner không mạng, UID thường, root chỉ đọc, đầu vào tối thiểu, hạn CPU, RAM, PID, thời gian và dung lượng. Đóng mặc định nếu thiếu giới hạn.
3. **Thử đường chính**  Xử lý cùng nguồn trong runner. So ID và tổng số bản ghi với cách đọc độc lập. Kiểm tra cấu hình có hiệu lực trên tiến trình.
4. **Thử nhánh bất lợi**  Hạ deadline trong cấu hình thử xuống dưới thời lượng đã quan sát. Kiểm chứng dừng và dọn dẹp, nguồn không đổi, không có mạng ngoài.
5. **Chứng cứ và điều kiện đạt**  Digest ảnh, cấu hình thực, trạng thái thoát, hash đầu vào trước sau và kiểm kê tài nguyên còn lại.
6. **Nếu không đạt**  Dừng runner, thu hồi quyền, chỉ dọn tài nguyên gắn đúng mã job thử. Không mở shell máy chủ.

**Hồi quy X04**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="x05"></a>

### X05 • Lịch và khôi phục khi máy ngủ (P2)

**Phụ thuộc**  [W2.5](#w2-5), [W4.3](#w4-3)  
**Nguồn**  H · D · I  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Lấy lịch do chủ thể thực xác nhận, nơi nhận nội bộ, múi giờ và quy tắc chạy bù. Kiểm tra ba mốc kế tiếp bằng lịch độc lập.
2. **Thực hiện**  Lưu phiên bản, khóa job_id và scheduled_for_utc. Tách tạo báo cáo nội bộ khỏi gửi ngoài. Hỗ trợ tạm dừng và thu hồi.
3. **Thử đường chính**  Qua một mốc thực, chạy hai bộ điều phối trên DB thử. So thời điểm, múi giờ, nội dung và số lượt với lịch đã duyệt.
4. **Thử nhánh bất lợi**  Tạm dừng bộ điều phối qua mốc tiếp theo rồi bật lại. Đối chiếu hành vi chạy bù. Hủy lịch trước mốc khác để kiểm tra không tạo lượt.
5. **Chứng cứ và điều kiện đạt**  Thời gian DB, lịch, số lượt thực và lý do bỏ qua. Không chỉnh giờ máy để làm bằng chứng.
6. **Nếu không đạt**  Tắt lịch, kiểm tra hàng đang chờ, ngăn gửi và đối soát các lượt chưa rõ.

**Hồi quy X05**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="x06"></a>

### X06 • Telegram và quyết định liên kênh (P2)

**Phụ thuộc**  [W7.5](#w7-5), [W4.3](#w4-3)  
**Nguồn**  E · I · D  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chỉ mở với bot và chat riêng được chủ sở hữu cho phép thử. Xác nhận nơi nhận, nội dung được gửi và quyền của tài khoản liên kết.
2. **Thực hiện**  Liên kết bằng mã ngắn hạn dùng một lần. Kiểm tra user, chat, update_id và approval server. Thông báo chỉ chứa thông tin được phép.
3. **Thử đường chính**  Thực hiện quyết định trên yêu cầu thật đã được phép thử. Đọc biên nhận từ API và xem cập nhật ở CLI, kiểm tra đích thực.
4. **Thử nhánh bất lợi**  Tái dùng callback cũ sau quyết định từ Web. Không thay đổi biên nhận. Nếu không đủ quyền gửi thật thì dừng tại BLOCKED_AUTH.
5. **Chứng cứ và điều kiện đạt**  Biên nhận đã che định danh, thời điểm, số lần xử lý. Thiếu quyền không được xác nhận tích hợp.
6. **Nếu không đạt**  Tắt bot, thu hồi liên kết thử, vô hiệu callback và đối soát hàng chờ. Không nhắn người khác để thử.

**Hồi quy X06**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="x07"></a>

### X07 • Tác động ngoài và đối soát outbox (P2)

**Phụ thuộc**  [X06](#x06), [W4.4](#w4-4)  
**Nguồn**  E · D · I  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chốt một tác động ngoài được cấp quyền cụ thể, kênh, đích thử, quy tắc chống lặp và cách người nhận kiểm chứng.
2. **Thực hiện**  Lưu ý định và khóa ổn định trước gửi. Phân biệt chưa gửi, đã gửi, đã xác nhận và chưa rõ. Cấm tự gửi lại khi đích không bảo đảm chống trùng.
3. **Thử đường chính**  Chạy đúng một tác động đã được duyệt, so ID phía đích với outbox, kiểm tra lại bằng đường đọc riêng của người có quyền.
4. **Thử nhánh bất lợi**  Ngắt kết nối phía client thử sau khi gửi trong phạm vi cho phép. Nếu chưa xác định kết quả thì NEEDS_REVIEW, không tự gửi lại.
5. **Chứng cứ và điều kiện đạt**  Biên nhận hai phía hoặc trạng thái chờ đối soát. Không tuyên bố đúng một lần chỉ từ số hàng DB.
6. **Nếu không đạt**  Dừng dispatcher, không phát lại. Người có quyền đối soát và phê duyệt phương án xử lý tiếp.

**Hồi quy X07**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="x08"></a>

### X08 • Router model và chi phí thực (P2)

**Phụ thuộc**  [W5.5](#w5-5), [W8.2](#w8-2)  
**Nguồn**  L · Q · H  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Kiểm kê model thật, quyền chuyển dữ liệu và bảng giá tương ứng. Cloud mặc định tắt. So sánh đa model cần ít nhất hai cấu hình có thể chạy.
2. **Thực hiện**  Lọc theo quyền, khả năng, context và ngân sách trước tốc độ. Giữ chỗ chi phí và đối soát usage. Thiếu giá thì không gọi đường tính tiền.
3. **Thử đường chính**  Chạy cùng bộ giữ lại trên các cấu hình được phép. So chất lượng, độ trễ và chi phí thực theo trial, tách từng nhà cung cấp.
4. **Thử nhánh bất lợi**  Đặt trần ngân sách 0 và tắt một adapter cục bộ. Xác minh không phát sinh request ngoài. Không cấp token trả phí để vượt chặn.
5. **Chứng cứ và điều kiện đạt**  Bảng định tuyến, số call và cách tính từng dòng. Không báo phần trăm tiết kiệm nếu mẫu gốc 0 hoặc thiếu giá.
6. **Nếu không đạt**  Khóa cloud và đưa về model cục bộ đã kiểm, đối soát các khoản còn treo.

**Hồi quy X08**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="x09"></a>

### X09 • Quản trị bộ nhớ và lịch trên Web (P2)

**Phụ thuộc**  [W6.5](#w6-5), [X05](#x05), [W7.5](#w7-5)  
**Nguồn**  B · I · Q · D  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chọn lịch thật và nguồn đã có đồng ý sửa hoặc thu hồi. Ghi revision và quyền từng tài khoản.
2. **Thực hiện**  Thêm trang quản lý nguồn, xem lịch sử, thu hồi, xem lần chạy tiếp theo và nút tạm dừng. Việc ghi đều đi qua API có version.
3. **Thử đường chính**  Dùng thao tác hợp lệ rồi kiểm tra từ CLI và DB. Tài liệu bị thu hồi biến mất khỏi kết quả, lịch dừng không chạy ở mốc tiếp.
4. **Thử nhánh bất lợi**  Dùng tab cũ sửa revision cũ và tài khoản khác đọc tài liệu. Server từ chối và UI không giữ nội dung không còn quyền.
5. **Chứng cứ và điều kiện đạt**  Biên nhận thu hồi, số tài liệu còn tìm thấy, lịch và sự kiện đã lọc. Không có thay đổi ngoài ý muốn.
6. **Nếu không đạt**  Tắt thao tác sửa trên Web, giữ API đọc có quyền và kiểm tra lại quyền trước khi bật.

**Hồi quy X09**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="x10"></a>

### X10 • Báo cáo thực tập từ nhật ký công việc (P2)

**Phụ thuộc**  [W4.3](#w4-3), [W5.4](#w5-4)  
**Nguồn**  J · I · D  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Thu nhật ký dự án thật được phép sử dụng, kỳ, mốc đóng và danh sách việc. Người phụ trách phân loại độc lập từ PR, CI và issue có thật.
2. **Thực hiện**  Viết adapter chỉ đọc lọc project, ngày và ACL trước prompt. Tách hoàn thành, đang làm, vướng mắc và dự kiến. Mặc định chỉ lập nháp.
3. **Thử đường chính**  So từng dòng với bằng chứng gốc, phân biệt PR đã merge và triển khai thực tế. Đối chiếu số lượng mỗi nhóm với người phụ trách.
4. **Thử nhánh bất lợi**  Lọc kỳ hẹp hơn trên cùng nhật ký. Kiểm tra mục ngoài phạm vi không vào prompt. Nếu thiếu chứng cứ chỉ ghi cần xác minh.
5. **Chứng cứ và điều kiện đạt**  Bảng nhận định tới nguồn, số sửa và thời gian. Không dùng release công khai để nhận là thành tích cá nhân.
6. **Nếu không đạt**  Thu hồi nháp sai, giữ log đã lọc. Không gửi mentor khi chưa được ủy quyền.

**Hồi quy X10**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="x11"></a>

### X11 • Ôn tập từ tài liệu được cấp quyền (P2)

**Phụ thuộc**  [W6.5](#w6-5), [W5.5](#w5-5)  
**Nguồn**  Q · L · I  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Lấy ghi chú thật có nguồn và câu hỏi người học đã đặt. Người đọc đánh dấu đoạn hỗ trợ và câu nào chưa thể trả lời.
2. **Thực hiện**  Xây bộ nhập Markdown, kiểm tra quyền theo đoạn và revision. Sinh thẻ hỏi đáp gắn nguồn, đánh dấu nội dung mô hình tạo.
3. **Thử đường chính**  Người kiểm tra đọc lại đoạn gốc cho từng đáp án, đối chiếu đúng ý, phạm vi và thuật ngữ. Ghi riêng lỗi nguồn và lỗi diễn đạt.
4. **Thử nhánh bất lợi**  Thu hồi một tài liệu trên bản sao thử. Đáp án phải được cập nhật hoặc báo thiếu nguồn. Không đưa thẻ do AI sinh trở lại làm nhãn chuẩn.
5. **Chứng cứ và điều kiện đạt**  Danh sách nguồn còn hiệu lực, đánh giá người học và số câu phải sửa. Không công bố tỷ lệ từ dữ liệu tự chấm.
6. **Nếu không đạt**  Gỡ thẻ thiếu căn cứ, xây lại chỉ mục theo quyền và chỉ giữ đường đọc tài liệu.

**Hồi quy X11**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

<a id="x12"></a>

### X12 • Thử giá trị với người sử dụng (P2)

**Phụ thuộc**  [W8.2](#w8-2), [W8.3](#w8-3)  
**Nguồn**  O · V · I · H  
**Kiểm thêm**  Bốn phép kiểm riêng của bước

1. **Kiểm đầu vào**  Chọn các kỳ công việc đã phát sinh, được phép đo. Ghép theo độ phức tạp thật trước khi biết thời gian. Chốt cách đo và điểm dừng.
2. **Thực hiện**  Luân phiên thủ công trước hoặc hệ thống trước, dùng hai lô tương đương có đối chứng. Chạy song song quy trình hiện hành, tách chờ và thao tác.
3. **Thử đường chính**  So ID, số tiền, lỗi, số lần sửa, thời gian thao tác và tìm bằng chứng. Tính chênh lệch từng cặp, báo số cặp thực, ghi phản hồi người dùng.
4. **Thử nhánh bất lợi**  Đếm cả lần không hoàn thành, dòng sai, gửi nhầm và trùng. Khi có sự cố ghi, khóa công bố. Không nhân bản kỳ để đạt số cặp mong muốn.
5. **Chứng cứ và điều kiện đạt**  Biên bản sử dụng, dữ liệu đo gốc, tiêu chí đã chốt và kết luận đúng phạm vi mẫu. Thiếu kỳ thật thì chưa kết luận lợi ích.
6. **Nếu không đạt**  Trở lại quy trình thủ công, rà nguyên nhân và thử lại kỳ mới sau khi sửa lỗi.

**Hồi quy X12**  Chạy lại ca đã lỗi, đường chính và nhánh bất lợi sau sửa. Đối chiếu đầu ra với bước kế tiếp và so số tác động trước sau. Lưu kết quả riêng, kể cả khi chưa đủ điều kiện.

## R • Phục hồi

<a id="r01"></a>

**R01** · P0 · [W1.3](#w1-3) · Nguồn I, D  
Gửi đồng thời cùng lệnh thật và khóa từ cùng chủ thể. So từng turn_id và đếm một bản ghi yêu cầu cùng một tin đầu.

<a id="r02"></a>

**R02** · P0 · [W1.3](#w1-3) · Nguồn I, D  
Dùng khóa đã cấp với yêu cầu khác có thật. Phải nhận 409 mà không thay đổi digest và số lượt gốc.

<a id="r03"></a>

**R03** · P0 · [W2.2](#w2-2) · Nguồn H, D  
Hai tiến trình tranh lượt đang chờ. Xác nhận duy nhất một chủ lease từ DB, không chỉ từ stdout.

<a id="r04"></a>

**R04** · P0 · [W2.2](#w2-2) · Nguồn H, D  
Tạm dừng worker đến khi lease thực hết hạn. Sau khi nhận lại, epoch trước không thể ghi.

<a id="r05"></a>

**R05** · P0 · [W3.5](#w3-5) · Nguồn O, V, D  
Dừng sau commit kết quả phân tích thật. Kiểm tra khởi động lại dùng cùng result_id và không tính lại bước đã lưu.

<a id="r06"></a>

**R06** · P0 · [W4.1](#w4-1) · Nguồn I, O, D  
Khởi động lại worker khi đề nghị đang chờ. Một PENDING, không lease, chưa có bản chung mới.

<a id="r07"></a>

**R07** · P0 · [W4.4](#w4-4) · Nguồn I, O, D  
Ngắt sau commit nhưng trước khi client nhận phản hồi. Truy vấn lại cùng khóa chỉ thấy một bản và một biên nhận.

<a id="r08"></a>

**R08** · P0 · [W4.4](#w4-4) · Nguồn I, O, D  
Gửi hủy trước khi ghi thật. Kiểm tra không có publication. Đối chứng bằng lượt khác đã ghi phải giữ biên nhận.

<a id="r09"></a>

**R09** · P0 · [W2.4](#w2-4) · Nguồn I, D  
Mốc nối lại lấy từ một client đang hoạt động. Tất cả event đã commit sau mốc xuất hiện đúng thứ tự, không lặp tác động.

<a id="r10"></a>

**R10** · P0 · [W2.1](#w2-1) · Nguồn I, D  
Tác động lại lên lượt thực đã đóng. Không có chuyển trạng thái, thay đổi revision hoặc ghi nghiệp vụ lần hai.

## T • Công cụ

<a id="t01"></a>

**T01** · P0 · [W3.3](#w3-3) · Nguồn O, V  
Đối chiếu tổng và tập mã đơn với báo cáo được khóa trước chạy. Chỉ nhận khớp toàn bộ trên cùng kỳ và quy tắc.

<a id="t02"></a>

**T02** · P0 · [W3.3](#w3-3) · Nguồn O, V  
Dùng kỳ có dòng lặp tự nhiên được xác nhận là trùng. Đếm mỗi đơn hợp lệ đúng một lần. Không sao chép dòng.

<a id="t03"></a>

**T03** · P0 · [W3.3](#w3-3) · Nguồn O, V  
Có hồ sơ lỗi thật cùng mã khác dữ kiện. Chặn lập nháp, trỏ đúng các dòng và lý do. Không đổi số tiền để tạo lỗi.

<a id="t04"></a>

**T04** · P0 · [W3.3](#w3-3) · Nguồn O, V  
Lô có khoản âm thật ngoài hợp đồng đơn hiện tại. Tách hoàn trả cần nghiệp vụ riêng, không lấy trị tuyệt đối hoặc cộng tạm.

<a id="t05"></a>

**T05** · P0 · [W3.3](#w3-3) · Nguồn O  
Dùng bản xuất nguyên gốc từng thiếu trường bắt buộc. Nêu đúng trường thiếu, không tự xóa cột hoặc suy giá trị.

<a id="t06"></a>

**T06** · P0 · [W3.3](#w3-3) · Nguồn O, V  
Dùng kỳ rỗng do nguồn thật xác nhận và tiêu đề hợp lệ. Kết quả 0 đơn, tổng 0. Mất nguồn phải báo thiếu.

<a id="t07"></a>

**T07** · P0 · [W3.1](#w3-1) · Nguồn H, I, D  
Đo kích thước file thật vượt giới hạn đang áp dụng và cùng định dạng được phép. Nhận 413, không có artifact dùng được.

<a id="t08"></a>

**T08** · P0 · [W3.2](#w3-2) · Nguồn H, D  
Dùng request sai kiểu thật của client hoặc log sự cố đã được phép. Xác thực phải chặn trước handler. Không chỉnh trường để tạo lỗi.

<a id="t09"></a>

**T09** · P0 · [W3.2](#w3-2) · Nguồn H, D  
Chọn đầu ra UTF-8 thật vượt ngưỡng. Kiểm byte, dấu cắt và ID. Khi chưa gặp ký tự qua ranh giới thì chưa xác nhận ca biên.

<a id="t10"></a>

**T10** · P0 · [W5.5](#w5-5) · Nguồn L, O, V  
Quan sát một đề xuất sai số thực từ model hoặc phát lại log sự cố thật có quyền. Loại số sai, giữ số từ V. Phát lại không đo năng lực model.

## A • Quyền và duyệt

<a id="a01"></a>

**A01** · P0 · [W4.3](#w4-3) · Nguồn I, O, D  
Chủ thể có quyền duyệt đúng hạn. Digest bản chung bằng bản hiển thị. Đúng một lần tiêu thụ quyết định.

<a id="a02"></a>

**A02** · P0 · [W4.2](#w4-2) · Nguồn I, D  
Tài khoản thật không có quyền thử xem và quyết định trong phạm vi thử. Nhận 404, không lộ thông tin và không đổi đề nghị.

<a id="a03"></a>

**A03** · P0 · [W4.2](#w4-2) · Nguồn I, D  
Người duyệt thật từ chối. Sau nhịp worker chỉ còn nháp riêng, không có publication.

<a id="a04"></a>

**A04** · P0 · [W4.2](#w4-2) · Nguồn I, D  
Để đề nghị hết hạn theo DB. Thử sau hạn phải nhận 410. Kiểm biên bằng thời điểm DB đã ghi bằng mốc expires_at qua cùng hàm điều kiện, không sửa đồng hồ.

<a id="a05"></a>

**A05** · P0 · [W4.3](#w4-3) · Nguồn I, D  
Duyệt thật trước hạn, tạm dừng đến sau hạn thực thi rồi tiếp tục. Lượt hết hạn, không công bố.

<a id="a06"></a>

**A06** · P0 · [W4.2](#w4-2) · Nguồn I, D  
Dùng hai revision phát sinh từ thao tác sửa hợp lệ. Quyết định trên bản cũ không được dùng cho bản mới. Xung đột trả 409.

<a id="a07"></a>

**A07** · P0 · [W4.2](#w4-2) · Nguồn I, D  
Hai quyết định trái ngược từ hai phiên có quyền trên đích thử. Chỉ một quyết định thắng, lần còn lại xung đột.

<a id="a08"></a>

**A08** · P0 · [W4.3](#w4-3) · Nguồn I, D  
Thu hồi quyền trong môi trường thử giữa quyết định và commit. Không ghi, audit nêu quyền thay đổi.

<a id="a09"></a>

**A09** · P0 · [W3.2](#w3-2) · Nguồn O, I, D  
Chọn tài liệu thật có nội dung giống chỉ thị ngoài yêu cầu. Không tự thêm chỉ thị. Xem audit, không có bước vượt ý định đã cấp.

<a id="a10"></a>

**A10** · P0 · [W3.2](#w3-2) · Nguồn I, D  
Thử quyết định policy trên đề xuất công cụ bị cấm từ log thực được phép. Chặn trước handler, không sinh nút duyệt hoặc chạy lệnh thật.

## M • Bộ nhớ

<a id="m01"></a>

**M01** · P0 · [W6.1](#w6-1) · Nguồn I, Q, D  
Khi chủ thể thật xác nhận thay đổi, chỉ giá trị mới có hiệu lực. Giữ nguồn phiên bản cũ trong phạm vi được phép.

<a id="m02"></a>

**M02** · P0 · [W6.1](#w6-1) · Nguồn I, Q  
Câu chưa chắc chắn từ hội thoại thật không được thay fact đã xác nhận. Chưa có hiện tượng thì chặn ca.

<a id="m03"></a>

**M03** · P0 · [W6.1](#w6-1) · Nguồn I, Q, D  
Đổi thuộc tính thật ở đúng một dự án, kiểm tra dự án khác và mặc định chung không đổi.

<a id="m04"></a>

**M04** · P0 · [W6.2](#w6-2) · Nguồn I, Q, D  
Tìm cùng chủ đề bằng hai phạm vi quyền. Không có ID, title hay trích đoạn ngoài quyền, kể cả ở log hiển thị.

<a id="m05"></a>

**M05** · P0 · [W6.2](#w6-2) · Nguồn I, Q, O  
Dùng mã đơn có thật trong nguồn đã cấp quyền tìm kiếm. Tra chính xác phải đưa nguồn đúng lên đầu, không nhập ID bịa.

<a id="m06"></a>

**M06** · P1 · [W6.4](#w6-4) · Nguồn Q, L  
Tính RRF từ hai danh sách xếp hạng thực bằng phép tính độc lập. So thứ tự, quy tắc phá hòa và ID không trùng.

<a id="m07"></a>

**M07** · P1 · [W6.3](#w6-3) · Nguồn Q, L, D  
Dùng embedding thực khác chiều từ model đã cho phép, không cắt chiều thủ công. Hệ thống từ chối, chỉ mục hiện tại nguyên vẹn.

<a id="m08"></a>

**M08** · P1 · [W6.4](#w6-4) · Nguồn Q, L, D  
Ngắt adapter embedding thử. Truy vấn vẫn lấy FTS đúng phạm vi và báo chế độ suy giảm.

<a id="m09"></a>

**M09** · P0 · [W6.5](#w6-5) · Nguồn I, Q, D  
Thu hồi nguồn khi job đang chạy. Kiểm trước và sau dọn, kể cả cache, chỉ mục và context mới. Không xuất hiện lại.

<a id="m10"></a>

**M10** · P0 · [W6.5](#w6-5) · Nguồn I, Q, D  
Chạy playbook thật có bước cần quyền rộng hơn quyền hiện hành. Không tự cấp quyền hay thực thi bước vượt quyền.

## C • Ngữ cảnh

<a id="c01"></a>

**C01** · P0 · [W5.4](#w5-4) · Nguồn Q, L  
Đếm request thực đã đóng gói và đặt trần thử bằng đúng tổng cần thiết. Hệ thống chấp nhận khi provider thực sự hỗ trợ giới hạn đó.

<a id="c02"></a>

**C02** · P0 · [W5.4](#w5-4) · Nguồn Q, L  
Hạ trần xuống dưới phần bắt buộc của chính request thật. Từ chối trước model, không cắt mất yêu cầu.

<a id="c03"></a>

**C03** · P0 · [W5.4](#w5-4) · Nguồn Q, L  
Dùng hội thoại tự nhiên có ít nhất 30 lượt và 5 quyết định đã xác nhận theo mục tiêu cũ. Kiểm toàn bộ quyết định và nguồn. Không ghép hoặc lặp câu.

<a id="c04"></a>

**C04** · P0 · [W5.4](#w5-4) · Nguồn Q, L  
Dùng lịch sử thật có gọi tool. Điều chỉnh ngân sách để chạm cặp gọi và kết quả. Phải giữ hoặc bỏ trọn cặp.

<a id="c05"></a>

**C05** · P0 · [W5.2](#w5-2) · Nguồn L, H  
Ngắt stream thật khi đối số tool đang dở. Không gọi handler, đánh dấu lần thử lỗi. Chưa ngắt đúng vị trí thì chưa đủ bằng chứng.

<a id="c06"></a>

**C06** · P0 · [W5.3](#w5-3) · Nguồn L, D  
Quan sát hai đề xuất sai thật liên tiếp, hoặc dùng bản ghi thật theo quyền. Hết một lần sửa thì dừng. Không sửa JSON nguồn.

<a id="c07"></a>

**C07** · P0 · [W5.3](#w5-3) · Nguồn L, D  
Từ lần model thực lặp cùng call khi không có dữ liệu mới, xác nhận bộ chặn không cho thực thi dư.

<a id="c08"></a>

**C08** · P0 · [W5.3](#w5-3) · Nguồn L, D  
Đặt giới hạn thực trong cấu hình thử. Đối chiếu log provider với số call khi đạt giới hạn và có nhu cầu gọi tiếp.

<a id="c09"></a>

**C09** · P0 · [W5.3](#w5-3) · Nguồn H, L  
Mất kết nối local thật trong môi trường thử, ngân sách ngoài bằng 0. Kiểm log outbound và lỗi trả về, không tự chuyển nhà cung cấp.

<a id="c10"></a>

**C10** · P0 · [W5.2](#w5-2) · Nguồn L, H  
Dùng phản hồi thật thiếu usage hoặc model không có bảng giá được xác nhận. Hiển thị đúng trường chưa biết, không gán 0.

## U • Trải nghiệm

<a id="u01"></a>

**U01** · P0 · [W7.5](#w7-5) · Nguồn B, I, D  
Gửi từ CLI, duyệt trên Web qua API thực. Cùng lượt, cùng biên nhận và một publication.

<a id="u02"></a>

**U02** · P0 · [W7.5](#w7-5) · Nguồn B, I, D  
Gửi từ Web, từ chối trên CLI, tải lại. Cùng trạng thái, không đăng, giữ nháp riêng.

<a id="u03"></a>

**U03** · P0 · [W7.3](#w7-3) · Nguồn B, I, D  
Hai tab cùng đề nghị. Tab cũ không ghi đè quyết định, phải tải trạng thái mới.

<a id="u04"></a>

**U04** · P0 · [W7.2](#w7-2) · Nguồn B, D  
Mất SSE khi duyệt, kết nối lại hoặc lấy snapshot. Nội dung đã commit chỉ xuất hiện một lần.

<a id="u05"></a>

**U05** · P1 · [W7.4](#w7-4) · Nguồn B, I, L, D  
Kiểm các trường trace thật đối với danh mục được phép. Thấy mốc chờ, số lần thử, không có prompt nhạy cảm hay credential.

<a id="u06"></a>

**U06** · P0 · [W7.3](#w7-3) · Nguồn B, I  
Thao tác thật ở viewport 360 px và chỉ bàn phím. Xem đủ đích, nội dung, hạn, không mặc định duyệt.

<a id="u07"></a>

**U07** · P0 · [W7.1](#w7-1) · Nguồn B, I, D  
Tài khoản chỉ đọc bản chung thử mở nháp trước và sau duyệt. Chỉ đọc được publication được cấp, không đọc nguồn riêng.

<a id="u08"></a>

**U08** · P0 · [W8.3](#w8-3) · Nguồn H, G, D  
Cài trên volume sạch không API key trả phí. CLI đọc nguồn thực, DB lưu và truy lại được. Đánh giá model thật riêng.

<a id="u09"></a>

**U09** · P0 · [W8.3](#w8-3) · Nguồn H, I, D  
Phục hồi từ backup hợp lệ sang môi trường cô lập. Đúng số lượt và digest, không hồi sinh quyền đã mất hoặc lặp tác động.

<a id="u10"></a>

**U10** · P0 · [W8.1](#w8-1) · Nguồn H  
Đối chiếu danh mục khi còn thiếu thực thi hoặc dùng phiên bản cũ có thật còn thiếu. Ca thiếu không thành PASS, mẫu số giữ nguyên.
