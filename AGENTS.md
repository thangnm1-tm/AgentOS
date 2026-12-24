# AGENTS.md • Quy tắc triển khai AgentOS 2.1

Áp dụng ở gốc và mọi thư mục con cho người viết mã, công cụ tự động, agent chính và tác vụ con. Áp dụng từ khâu lập yêu cầu tới bảo trì. Chỉ dẫn của người dùng và các quy định cấp cao hơn được ưu tiên. Nếu có mâu thuẫn với kế hoạch 2.0, dùng tài liệu 2.1 cho việc thực hiện và nghiệm thu.

## 1. Trước khi làm bất cứ thay đổi nào

1. Đọc tệp này, [kế hoạch](AgentOS-Implementation-Plan.md), [danh mục chuẩn](docs/plan.json) và [cách ghi bằng chứng](docs/EVIDENCE.md). Xác định mã việc, phiên bản cần thử, phạm vi thay đổi, quyền, phụ thuộc và cách lùi.
2. Kiểm tra trạng thái kho, đọc mã và cấu hình hiện có. Ghi phần đã hoạt động và phần còn thiếu. Không xóa thay đổi của người khác, không tự ghi đè dữ liệu nguồn hoặc tự cấp quyền.
3. Chốt kết quả mong đợi, phép so độc lập, ngưỡng nếu cần, dữ liệu thật hợp lệ, ca thành công, ca bất lợi và nguy cơ hồi quy trước khi viết phần xử lý. Nếu thiếu nguồn thì chặn nghiệm thu phần phụ thuộc và tiếp tục việc độc lập.
4. Mọi thay đổi mới, kể cả tài liệu, giao diện, migration, script, prompt, skill và cấu hình phải có mã, bước kiểm thử và bằng chứng. Nếu chưa nằm trong danh mục, mở mục mới có cùng trường, cập nhật kiểm tra phạm vi, liên kết và bản tra cứu trước khi đóng việc. Không dùng tên test thay cho nội dung kiểm tra.

## 2. Dữ liệu thật là điều kiện bắt buộc

- Chỉ dùng dữ liệu phát sinh thật có thể đối chiếu với nguồn đã được phép. Lưu nơi phát sinh, quyền và mục đích, thời điểm lấy kèm múi giờ, kỳ, phiên bản, SHA-256, cách chọn, số lượng, quy tắc biến đổi và thời hạn giữ. Quyền được đọc không tự cấp quyền gửi cho model, chia sẻ hay công bố.
- Cấm bịa số liệu, câu người dùng, lịch sử, nhãn, doanh thu, bằng chứng, kết quả, phản hồi AI, trace và thành tích. Không dùng mock, stub, fake provider, fixture tự sinh, JSON điền tay, dữ liệu ngẫu nhiên, bộ sinh lỗi bằng chỉnh dòng, padding, nội suy hoặc trả lời mã hóa cứng để làm dữ liệu kiểm thử.
- Không dùng dữ liệu ở `pilot/data/`, `pilot/examples/`, `pilot/answers.json`, `AgentOS-Eval-Pack.json` hay bài thử cũ `pilot/test_reconcile.py`. Bản PDF, Excel và ZIP 2.0 được giữ làm lịch sử. Không đem con số trong đó sang báo cáo mới. Script cũ chỉ là mã ứng viên cần kiểm tra với nguồn hợp lệ.
- Mỗi phép biến đổi phải tái lập được. Có thể giảm trường, mã hóa định danh hoặc lọc theo quyền khi còn bản gốc do chủ dữ liệu kiểm soát và có đối chiếu trước sau. Không chắp nối các kỳ, nhân bản hàng, thêm chỉ thị hoặc sửa giá trị để tạo tình huống.
- Dữ liệu công khai chỉ chứng minh được nghiệp vụ của chính nguồn đó. Bản phát hành GitHub không chứng minh đơn hàng, hoạt động cá nhân hay hiệu quả làm việc. Công cụ tạo dữ liệu thử không được tự xác nhận nguồn.
- Cho phép tái hiện sự cố bằng thao tác thật trên môi trường thử biệt lập, như tắt worker, mất kết nối, đổi quyền, hủy, để hết hạn hoặc thay giới hạn cấu hình. Ghi chính xác điều kiện chủ động tạo. Không gọi sự cố chủ động là sự kiện sản xuất. Không sửa giờ máy, DB, file nguồn, request hay phản hồi để ép kết quả.
- Bản ghi thật phát lại chỉ chứng minh phần tiêu thụ bản ghi. Không dùng nó để tính hiệu năng model trực tiếp, tính sẵn sàng dịch vụ hoặc xác nhận E2E. Chưa có mẫu lỗi tự nhiên thì ghi `BLOCKED_DATA` cho ca tương ứng.
- Chỉ tiêu kế hoạch, kết quả quan sát và giả thuyết là ba loại riêng. Thiếu phép đo ghi chưa đo. Không thay bằng 0. Mốc 8 tuần là thứ tự triển khai ước tính, không phải cam kết thời gian hoàn thành.

## 3. Chu trình bắt buộc cho từng bước

1. **Xác minh đầu vào.** Kiểm tra quyền, hash, thời điểm, hợp đồng và điều kiện trước. Lưu mốc trước thay đổi. Chưa hợp lệ thì không chạy phần sử dụng dữ liệu đó.
2. **Triển khai có giới hạn.** Viết thay đổi nhỏ nhất và test đi kèm. Chạy kiểm tra gần nhất ngay sau thay đổi. Ghi lệnh thực, phiên bản phụ thuộc và kết quả, không ghi một lệnh dự định như thể đã chạy.
3. **Thử đường chính.** Chạy trên nguồn thật với thành phần thật trong phạm vi tuyên bố. So kết quả với đối chứng độc lập, kiểm cả trạng thái bền, quyền, số bản ghi và tác động thực.
4. **Thử lỗi và biên.** Thực hiện nhánh bất lợi của bước. Xác minh cả điều không được xảy ra bằng quan sát độc lập. Không kết luận đã chặn chỉ vì UI hoặc model nói vậy.
5. **Hồi quy.** Chạy lại phần bị ảnh hưởng và luồng liền kề. Sau sửa lỗi phải lưu lần lỗi gốc, chứng minh cách tái hiện, chạy lại chính ca đó và các ca phụ thuộc. Thay mã, cấu hình, model, policy, dữ liệu, nhãn hoặc quyền thì đánh giá lại phạm vi kết quả cũ còn hiệu lực.
6. **Đóng việc.** Lưu chứng cứ theo run riêng, kiểm hash, đối chiếu danh mục và kết quả. Không xóa lần thất bại, không tự phê duyệt thay người có thẩm quyền. Khi phát hành phải có người rà độc lập. Không có người rà thì giữ trạng thái chờ rà.

## 4. Luật kỹ thuật theo thành phần

- **Lõi và DB.** Giữ quy tắc miền tách adapter. Mọi truy vấn mang phạm vi chủ thể, kể cả cache, tìm kiếm, event, trace và tải tệp. Kiểm tra khóa ngoại theo workspace, revision, thời gian DB và quyền tại lúc ghi. Ghi trạng thái, sự kiện và khóa chống lặp nguyên tử. Không giữ transaction chờ model hoặc người duyệt.
- **Worker.** Mọi ghi kiểm tra owner, epoch, lease và state. Chỉ thử lại có giới hạn ở bước an toàn. Khi chưa rõ tác động bên ngoài, dừng ở NEEDS_REVIEW, tra biên nhận rồi mới quyết định. Không tuyên bố bảo đảm gửi ngoài đúng một lần từ riêng DB.
- **HTTP và client.** Kiểm tra schema, danh tính, quyền tài nguyên và chống lặp trên server. Không tin actor do model hoặc client tự khai. Không đặt khóa trong URL. Bảo vệ ghi dùng cookie, tách nội dung chưa commit và sự kiện đã lưu, xác minh lại quyền khi nối luồng.
- **Nghiệp vụ.** Tiền dùng số nguyên đúng đơn vị do nguồn xác nhận. Xác minh mã, trạng thái, kỳ, hoàn tiền và quan hệ đơn với dòng hàng trước khi cộng. Không tự quy đổi, làm tròn, thay cột thiếu, bỏ dòng hoặc tự quyết định đơn xung đột. Đối chứng không được gọi lại chính hàm đang kiểm.
- **Mô hình và bộ nhớ.** Model đề xuất, runtime xác minh. Phép tính do mã xác định, mọi kết luận nghiệp vụ phải truy được nguồn. Bỏ kết luận thiếu bằng chứng hoặc ghi rõ chưa xác minh. Không ghi fact dài hạn khi chưa xác nhận. Tách tập phát triển và giữ lại theo tài liệu hoặc kỳ. Thu hồi nguồn phải loại ngay khỏi quyền đọc và kiểm tra cả dẫn xuất.
- **Công cụ, MCP và tác vụ con.** Chặn mặc định. Chỉ mở schema, đích và phiên bản đã duyệt. Dữ liệu đọc vào không cấp thêm quyền. Giới hạn thời gian, dung lượng, số bước và chi phí. Quyền con là giao với quyền cha. Không cấp shell host, quyền sửa policy hoặc truy cập bí mật cho model.
- **Phê duyệt.** Đóng băng chủ thể, đích, call, phiên bản, hash, quyền và hạn. Đổi nội dung hoặc đích phải xin quyết định mới. Kiểm lại khi thực thi. Không tự bấm thay người dùng, kể cả qua Telegram và lịch nền. Chỉ thực hiện gửi ra ngoài khi đã có quyền rõ ràng cho hành động và đích đó.
- **Triển khai.** Dùng môi trường thử tách khỏi sản xuất, tài khoản quyền tối thiểu và dữ liệu được cấp đúng phạm vi. Backup và thử khôi phục trước thay đổi có nguy cơ mất dữ liệu. Không chạy thao tác phá hủy, mở công khai, gửi thông tin, đẩy mã hay phát sinh phí ngoài phạm vi được phép.
- **Cấu hình.** Mặc định không chi tiền API, không tự chuyển cloud. Khóa phiên bản, cấu hình nhạy cảm ở kho bí mật, không commit .env hoặc credential. Không để API và worker truy cập Docker socket. Không thực thi script nhận từ nguồn chưa tin cậy.
- **Phiên bản công nghệ.** Khi chọn hoặc nâng cấp thành phần, kiểm bản ổn định mới nhất ở nguồn chính thức ngay tại lúc làm. Dùng phiên bản mới nhất tương thích, cô lập môi trường, khóa phiên bản và hash khi hệ sinh thái hỗ trợ. Ghi phiên bản đã chạy, thử tương thích, hồi quy và cách lùi. Khi phải giữ bản thấp hơn, nêu lỗi tái hiện được, phạm vi và điều kiện nâng lại. Không tự đổi môi trường toàn máy hoặc thay nguồn dữ liệu đã khóa để chạy theo bản mới.
- **Nhật ký.** Chỉ ghi trường cho phép, không lộ token, cookie, prompt thô, danh tính riêng, tệp nghiệp vụ hoặc suy luận nội bộ. Đặt thời hạn giữ, quyền đọc, quy trình xóa và phê duyệt riêng cho bằng chứng chia sẻ.

## 5. Điều kiện tích hợp và phát hành

- Chạy `python -X utf8 -B tools/check.py` để kiểm cấu trúc tài liệu, danh mục và bản chụp. Chạy `python -X utf8 -B tools/releases.py online` khi kiểm chứng lại nguồn GitHub. Hai lệnh này không kiểm thử backend AgentOS.
- Mỗi thay đổi mã cần kiểm tra định dạng, kiểu, unit, tích hợp DB hoặc dịch vụ nếu liên quan, E2E khi đổi hành vi người dùng, kiểm tra phân quyền và hồi quy. Test không được thu thập, bị bỏ qua hoặc chưa có môi trường đều chưa đạt.
- Chạy `python -X utf8 -B tools/check.py --review <thư_mục_bằng_chứng> --revision <mã_phiên_bản>` trước đề nghị phát hành. Ghi đầy đủ phạm vi P1 và X đang bật. Máy chỉ kiểm cấu trúc, độ phủ và tính toàn vẹn tệp. Người rà xác nhận nguồn, quyền, kết quả nghiệp vụ và phạm vi thực tế. Không tự động phát hành từ mã thoát 0.
- Toàn bộ P0, mọi phần đang bật và phụ thuộc của chúng phải đạt. Nếu lỗi riêng tư, ghi sai quyền, ghi hai lần, xung đột tiền, sai nguồn hoặc thiếu bằng chứng thì dừng nhánh liên quan, bảo toàn dấu vết và báo chủ sở hữu. Không giảm yêu cầu hoặc đổi loại test sau khi thấy kết quả.
- Báo cáo cuối nêu thay đổi thực, lệnh đã chạy, số ca đã chạy trên số đã đăng ký, các ca còn thiếu, rủi ro, vị trí chứng cứ và việc có thể làm tiếp. Cấm dùng câu “đã kiểm thử đầy đủ” khi không có phạm vi và biên bản.

## 6. Kho chính, thay đổi và sao lưu

- Kho chính là [thangnm1-tm/AgentOS](https://github.com/thangnm1-tm/AgentOS), remote `origin`, nhánh tích hợp `main`. Dùng kho này cho các thay đổi, bản lưu và lần đẩy của dự án từ đây về sau. Đối chiếu URL, nhánh, thay đổi cục bộ và lịch sử từ xa trước khi làm. Giữ lại công việc của người khác. Không đẩy cưỡng bức hay sửa lịch sử đã chia sẻ.
- Bản đầu gồm 40 việc P0, W6.3, W6.4, W7.4 và toàn bộ 60 ca. Xem thứ tự làm ở [README](README.md). Danh mục D, W, X giữ nguyên mã. Chỉ nghiệm thu sau khi có đủ điều kiện. Việc viết mã và kiểm riêng một thành phần có thể tiếp tục khi chưa đủ điều kiện nghiệm thu tích hợp.
- Mỗi đợt làm dùng mã D/W/X hoặc DOC. Cập nhật [nhật ký](CHANGELOG.md) với ngày, mã việc, nội dung, lệnh và kết quả thật, phần chưa kiểm, vướng mắc, mốc có thể quay lại và bước tiếp. Commit theo nhóm thay đổi có thể kiểm lại. Dùng lịch sử Git để tra mã commit và các tệp của từng mốc.
- Với mốc cần sao lưu, tạo commit và dùng tag có tên rõ nghĩa hoặc nhánh lưu riêng trên cùng kho. Ghi mã mốc và kết quả kiểm tra phục hồi. Sao lưu DB và hồ sơ riêng vào vùng được phép bên ngoài Git. Chỉ ghi tham chiếu đã làm sạch và tình trạng thử khôi phục trong nhật ký.
- Kho công khai. Chọn từng đường dẫn, rà cả nội dung đã stage, tệp nhị phân và diff trước khi đẩy. Cấm đưa token, tệp cấu hình bí mật, hồ sơ cá nhân, đơn hàng, log thô, dump DB hay bản Excel đã nhập nội bộ lên kho. Bản Excel trong Git chỉ chứa thông tin công khai. Tách bản làm việc riêng trước khi nhập thông tin hạn chế.
- Sau mỗi mốc đã kiểm tra, đẩy commit tới đúng nhánh trên origin. Ghi phạm vi kiểm thử vào nhật ký cùng commit. So SHA của ref từ xa với commit đã đẩy. Khi có xung đột, thiếu quyền hoặc lỗi mạng, giữ commit cục bộ và báo rõ trạng thái. Chỉ xác nhận sao lưu trực tuyến sau khi đã kiểm tra ref trên GitHub.
