# Nhật ký AgentOS

[Kho chính và lịch sử commit](https://github.com/thangnm1-tm/AgentOS/commits/main/) · [Phạm vi bản đầu](README.md) · [Quy tắc lưu mốc](AGENTS.md)

Mỗi lần làm ghi ngày, mã việc, thay đổi, phép kiểm đã chạy và kết quả, phần còn thiếu, mốc lùi và hành động tiếp. Đối chiếu SHA của lần đẩy bằng lịch sử Git. Chỉ ghi tham chiếu được phép công khai. Tách bằng chứng nội bộ khỏi nhật ký này.

## 2026-12-25 · W5.1 · Ghi trạng thái khi thiếu Ollama hoặc cổng bận

- Sửa W51-02 và W51-03. Thiếu lệnh ghi `OLLAMA_CLI_MISSING`. Cổng bận ghi `PORT_IN_USE`. Hai nhánh đều ghi `BLOCKED_ENV` với mã thoát 2. Hồi quy hai ca thiếu tệp model vẫn đạt điều kiện.
- Chạy `python -X utf8 -B tools/releases.py online` và runner `tools/w5_1_ollama.py --tag 0.168.4` với câu hỏi thật, thư mục chứng cứ riêng và cổng loopback. Đối chiếu 3/3 lượt Ollama và kiểm phục hồi sau mất kết nối. Điểm lùi `aa93b89`.
- [Báo cáo W5.1](docs/W5.1.md) và Excel ghi kết quả REVIEW từ hồ sơ W51-ENV-20261225T083846Z. Phạm vi sửa là W5.1, chờ rà độc lập.

## 2026-12-25 · W5.1 · Ghi đúng trạng thái khi thiếu model Ollama

- Sửa W51-01. Runner ghi `BLOCKED_ENV` với lý do thiếu manifest hoặc thiếu blob và mã thoát 2. Chặn ở bước kiểm đầu vào trước khi mở Ollama.
- Chạy `tools/releases.py online` và `tools/w5_1_ollama.py` với cùng câu hỏi FastAPI 0.168.4. Hai kho thử thiếu tệp đều ghi chặn đúng. Với model gốc, 3/3 lượt khớp nguồn và đường mất kết nối phục hồi đúng. Mã lượt W51-FIX-20261225T081651Z, đối chiếu 18 hash.
- [Báo cáo W5.1](docs/W5.1.md) và Excel ghi kết quả kiểm kỹ thuật ở REVIEW. Phạm vi sửa thuộc W5.1. Điểm lùi `fc8c758`.

## 2026-12-25 · W5.1 · Kiểm model cục bộ và mất kết nối

- Ollama 0.34.1 chạy `llama3.2:1b` trên loopback. Câu hỏi thật do người dùng chọn về FastAPI 0.168.4 trả đúng tag, thời điểm và URL ở lần nguội, lần giữ model và sau khởi động lại.
- Dừng tiến trình riêng làm request gặp lỗi kết nối 10061, ghi `MODEL_UNAVAILABLE`. Khởi động lại đưa luồng kiểm về trạng thái hoạt động. Hồ sơ W51-20261225T075541Z giữ số đo và hash ngoài Git.
- Chạy `python -X utf8 -B tools/releases.py online` và `python -X utf8 -B tools/w5_1_ollama.py --tag 0.168.4 --question-file <tệp-riêng> --evidence <thư-mục-riêng>`. Cả 4 phép kiểm kỹ thuật qua. Excel giữ REVIEW và chờ rà độc lập. Xem [báo cáo W5.1](docs/W5.1.md).
- Điểm lùi `bac690a`. Sau rà, bước kế tiếp theo plan là W5.2 khi W3.2 đủ điều kiện.

## 2026-12-25 · W3.1, W3.2 · Dọn tệp đúng phạm vi giao dịch

- G123-13 và G123-14. Sửa việc rollback savepoint xóa tệp của giao dịch cha và việc đóng session bỏ lại tệp. Savepoint commit chuyển trách nhiệm giữ tệp cho giao dịch cha.
- Chạy trên PostgreSQL 17.11 trong Docker bằng `python -X utf8 -B tools/w3_pipeline.py --pg-port 56311 --api-port 56312`. Bốn ca so trạng thái PostgreSQL, tệp và SHA-256 đều lỗi trên bản trước sửa và qua trên bản sửa. Hồi quy W31-20261225T063621Z thu đủ 32 test, 29 qua, 0 lỗi và 3 BLOCKED_DATA. Mã thoát 1 do thiếu nguồn cho R02, T08, A10.
- Xem phép đo trước và sau trong [hồ sơ GĐ1–3](docs/GD1-3.md). Excel ghi hai lỗi đã sửa và chờ rà độc lập. Điểm lùi mã 335dafa, không có migration mới.

## 2026-12-25 · DOC · Kiểm lại GĐ1–3 tại b8a0870 và đồng bộ Excel

- **G123-20261224T170501Z** trên clone sạch bằng `python -X utf8 -B tools/w3_pipeline.py --pg-port 56191 --api-port 56192`. Thu đủ 28 test, 25 qua, 0 thất bại, 0 lỗi và 3 BLOCKED_DATA. Mã thoát 1 đúng điều kiện chặn. R02, T08, A10 chưa có nguồn nguyên bản được phép. Nguồn I cần người có thẩm quyền xác nhận.
- Lượt qua `tools/w2_pipeline.py --check-compose-stack` có bộ lọc chỉ chọn T07, T09, A09. Cả 3 qua, 25 bị lọc, kết quả tổng vẫn trả 1. Lượt không chọn test nào trả mã pytest 5. Đã đối chiếu 70 hash log thuộc 5 lượt chạy, gồm cả lượt lỗi. Không thay đổi dữ liệu nguồn.
- [Báo cáo theo từng mã](docs/GD1-3.md) và [Excel](outputs/01a2a6da-623f-7971-93e9-194eb37f8aac/AgentOS-2.1-Tien-do.xlsx) ghi 12 mục sửa chờ rà và 11 ca bị chặn toàn dự án. Giữ nguyên hồ sơ cũ bên ngoài kho. Chưa chuyển giai đoạn. Khi cần khôi phục mã ứng viên, dùng b8a08706bdaa33968d38cecfe74fd68a1b8aec62. Không hạ DB có lịch sử thu hồi.

## 2026-12-25 · W1.1–W1.5, W2.1–W2.5, W3.1–W3.2 · Rà lại trên DB dùng một lần

- Lưu mã GĐ1–3 đang có trên máy cùng các sửa đổi sau kiểm tra. Mốc nền trước đó là a4be32c, chỉ có GĐ0. Các mục ngày 24/12 bên dưới là lịch sử tự báo cáo. Rút kết luận đủ nguồn thật đối với R02, T08, A10. Không dùng số 32/32 cũ để duyệt.
- Sửa đồng bộ R04, phiên bản DB, kiểm checkpoint, hủy khi mất nguồn, hiệu lực membership, SSE, giới hạn byte và giao dịch ghi audit. Thay runner W2 trùng bằng lệnh tương thích. Dùng migration 0004 bảo toàn biên nhận. Xem [cách chạy và lùi](docs/GD1-3.md).
- Đã chạy `python -X utf8 -B tools/w3_pipeline.py --pg-port 56191 --api-port 56192` trên bản làm việc. Lần đầu 18 qua, 1 lỗi tải lại ORM và 3 thiếu nguồn. Sau sửa và bổ sung kiểm tra, 25/28 qua, 3 BLOCKED_DATA, mã thoát 1. Lượt giới hạn T07, T09, A09 trả 1 dù 3/3 được chọn qua. Đã kiểm Ruff, mypy, 5 ID trực tuyến bằng tools/releases.py online và 7.269 đơn kỹ thuật bằng tools/d02.py cùng tools/d02_sql.py.
- Tách thông tin đăng nhập khỏi .env.example và dùng một bộ tài khoản kỹ thuật cho API và CLI trong DB riêng. Tiếp tục chạy lại trên commit sạch. Chưa duyệt nguồn I, chưa nghiệm thu hay chuyển sang GĐ4.

## 2026-12-24 · W3.1–W3.2, T07–T09, A09, A10 · Hoàn tất triển khai Giai đoạn 3 (chờ rà độc lập)

Triển khai trọn vẹn Giai đoạn 3 (`W3.1`, `W3.2`) trên nền GĐ1–GĐ2 (HEAD cơ sở [a4be32c](https://github.com/thangnm1-tm/AgentOS/commit/a4be32cc0173035f2fb4ad18ad23401e3eed1e6c)). Không chạm phạm vi `W3.3–W3.5`, `W4+`, không dùng mock, stub, dữ liệu giả, đệm byte hay `pilot/*`, không in/lưu text đánh giá hay mã đơn Olist gốc, và không có mật khẩu cứng trong mã nguồn hay log bằng chứng. Trạng thái hiện tại: **REVIEW** (chạy cục bộ `local_execution`, không gắn nhãn CI từ xa, chưa điền tên người rà và chưa ghi PASS).

- **W3.1 (Tiếp nhận tệp bất biến & cách ly quyền — T07):**
  - `backend/alembic/versions/0003_w3_artifacts_tools.py` (`down_revision = "0002_w2_runtime"`): tạo `artifacts` (`UNIQUE(workspace_id, id)`, FK ghép `memberships`) và `tool_audit_logs` (`BIGSERIAL`, FK ghép `memberships`, `turns`, `artifacts`), bật `ENABLE` + `FORCE ROW LEVEL SECURITY` với policy `FOR ALL TO agentos_app`, cấp riêng `SELECT/INSERT` cho `agentos_app` (không có `UPDATE`/`DELETE`), không cấp quyền mới cho `agentos_worker`.
  - `backend/app/db/models.py`, `backend/app/config.py` (mặc định kho artifact ngoài repo, cấm đường dẫn trong `REPO_ROOT`, `artifact_max_bytes`, `tool_max_output_bytes`, `policy_version`), `backend/app/core/errors.py`.
  - `backend/app/core/artifact_service.py`: stream chunk 64 KB vào `.tmp/`, băm SHA-256 tại chỗ, kiểm MIME (`application/json`, `text/csv`, `text/plain`, `text/markdown`), lọc path traversal, ngắt và xóa tạm ngay khi vượt `artifact_max_bytes` (`413`, 0 tệp mồ côi), thay nguyên tử + `chmod 0o444` (POSIX), dọn blob qua `db.info` khi transaction rollback, đối chiếu SHA-256 bằng `hmac.compare_digest` khi đọc.
  - `backend/app/api/artifacts.py` (`POST`, `GET`, `GET .../download` dùng `request.stream()`, không lộ `storage_relpath`, header `X-Artifact-SHA256`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`), `backend/Dockerfile` (`/app/var/artifacts` thuộc `appuser` UID `10001`), `compose.yaml` (volume `agentos_w1_artifacts`).
- **W3.2 (Danh mục công cụ, chính sách mặc định chặn & cắt UTF-8 — T08, T09, A09, A10):**
  - `backend/app/policy/engine.py`: `POLICY_VERSION = "w3.2-default-deny-v1"`, mặc định chặn toàn bộ ngoại trừ `public_release_lookup` và `artifact_read_text` (`read_only`, `creates_approval=False`).
  - `backend/app/tools/builtin/read_tools.py`: schema Pydantic `strict=True, extra="forbid"`, bộ đếm điểm vào handler an toàn luồng, bọc dữ liệu đọc là `untrusted_data: true`, `privilege_escalation_allowed: false`.
  - `backend/app/tools/registry.py`: `truncate_utf8_bytes` lùi qua byte nối tiếp `0x80 <= b < 0xC0` kèm marker `\n...[TRUNCATED]`, lưu spillover bất biến khi vượt ngưỡng (bỏ qua an toàn cho vai trò `reader` để giữ nguyên RBAC ghi), ghi `tool_audit_logs` trước khi ném `403`/`422`, không lưu đầu vào/nội dung thô trong `metadata_json`.
  - `backend/app/api/tools.py` (`GET /tools`, `POST /tools/invoke`, `GET /tools/audit`) và gắn router/error handlers vào `backend/app/main.py`.
- **Kiểm thử thật & pipeline GĐ3:** `backend/tests/conftest.py`, `backend/tests/integration/test_w3_1_artifacts.py`, `backend/tests/integration/test_w3_2_tools_policy.py`, `tools/w3_pipeline.py` (tách project Compose riêng, tạm dừng/bật lại worker trong `pytest`, roundtrip DB trống `0001–0003`, quét rò mật khẩu trên toàn bộ log JSON).

### Phép kiểm đã chạy

- `python -X utf8 -B tools/w3_pipeline.py` (Docker Desktop + PostgreSQL 17, 4 dịch vụ Compose mới, mật khẩu động) → **exit `0`**, `checks_ok: true`, `missing_source_blocked: true`, `olist_source_verified: true`, `snapshot_unchanged: true`, **`EVIDENCE_SECRET_LEAK=false`** (14 JSON), `COMPOSE_DOWN_EXIT=0`, **14/14 bước đạt điều kiện**, **32/32 pytest passed, 0 failed, 0 errors, 0 skipped** (`94.702s`), `ruff format --check`, `ruff check`, `mypy app/` (38 tệp).
- Schema PG17 ở `0003_w3_artifacts_tools`: **13** bảng (`tables_base=1`), **8** bảng bật `FORCE RLS`, `w2_w3_public_policies=[]`; xác minh runtime `agentos_app` bị chặn `UPDATE`/`DELETE` và `agentos_worker` bị chặn `SELECT` trên `artifacts` và `tool_audit_logs`.
- Chi tiết ca biên `T09` (`docs/D02.md`, 8.353 B, tiếng Việt UTF-8): ngưỡng `512` B (`budget=497`) rơi vào byte ASCII `0x73`; ngưỡng thực nhỏ nhất `>= 512` cắt ngang ký tự đa byte là **`616` B** (`budget=601`, byte nối tiếp `0xb4`) — xác nhận `crossed_multibyte_boundary=true`, UTF-8 hợp lệ, spillover tải lại khớp từng byte.
- Bằng chứng cục bộ mới nhất (ngoài Git): `%LOCALAPPDATA%\AgentOS\evidence\G3-20261224T160648Z\summary.json` (giữ nguyên các lần chạy cũ gồm `G3-20261224T160359Z` lỗi gọi `tools/check.py` trên bản sao thiếu `outputs/*.xlsx`, đã sửa chạy chỉ đọc trên `repo_root`).

### Lưu ý kỹ thuật & bước tiếp

- Ghi nhận trung thực: 3 policy đóng băng từ `0001_w1_core.py` (`sessions`, `messages`, `idempotency_requests`) vẫn mang scope `public` (không ảnh hưởng `agentos_worker` vì role này không có grant trên 3 bảng đó); không sửa `0001`.
- Đã cập nhật Excel tiến độ cho GĐ3 (`W3.1`, `W3.2` = `Đã làm` / `REVIEW`; `T07–T09`, `A09`, `A10` = `REVIEW`). Chờ người rà độc lập đối chiếu chứng cứ. Bước tiếp theo: GĐ4 (`W5.1–W5.4`: kết nối LLM/Ollama thật, adapter phản hồi, tool calling và quản lý ngữ cảnh).

## 2026-12-24 · W2.1–W2.5, R03, R04, R09, R10 · Hoàn tất triển khai Giai đoạn 2 (chờ rà độc lập)

Triển khai trọn vẹn Giai đoạn 2 trên nền GĐ1 (HEAD cơ sở [a4be32c](https://github.com/thangnm1-tm/AgentOS/commit/a4be32cc0173035f2fb4ad18ad23401e3eed1e6c)). Không chạm phạm vi W3+, không dùng mock, stub, dữ liệu giả, `pilot/*`, và không có mật khẩu cứng trong mã nguồn hay log bằng chứng. Trạng thái hiện tại: **REVIEW** (chạy cục bộ `local_execution`, không gắn nhãn CI từ xa, chưa điền tên người rà và chưa ghi PASS).

- **W2.1 (State machine & event atomic — R10):** `backend/alembic/versions/0002_w2_runtime.py` (`turns` mở rộng 13 cột runtime, `turn_step_results`, `turn_events`, `FORCE RLS`, role-scoped policy tách `agentos_app` và `agentos_worker`), `backend/app/db/models.py`, `backend/app/core/state_machine.py` (cập nhật `status`/`revision` nguyên tử và ghi `turn_events` cùng giao dịch, chặn cạnh ngoài bảng luật và chuyển ra khỏi trạng thái terminal).
- **W2.2 (Worker, lease, heartbeat & fencing — R03, R04):** `docker/postgres/init-roles.sh` (LF, thêm role ít quyền `agentos_worker` động), `compose.yaml` (đủ 4 dịch vụ: `postgres`, `migrate`, `api`, `worker`), `backend/app/db/session.py` (`WorkerSessionLocal`), `backend/app/core/worker.py` (`FOR UPDATE SKIP LOCKED`, giao dịch ngắn không giữ khóa xuyên I/O, heartbeat gia hạn có điều kiện, kiểm tra `lease_owner`/`lease_epoch`/`clock_timestamp()` dưới row lock trước mỗi lần ghi).
- **W2.3 (Checkpoint & resume 2 bước):** Lưu `turn_step_results` (`result_id`, `result_digest`, `source_id`) và `checkpoint_json` an toàn giữa `fetch_release_metadata` → `render_technical_report`; kiểm thử dừng sau commit bước 1 (`os._exit(92)`) tái dùng `result_id` với đúng 1 lượt đọc nguồn và dừng trước commit (`os._exit(91)`) không để lại dữ liệu dở.
- **W2.4 (SSE nối lại theo cursor — R09):** `GET /api/v1/workspaces/{workspace_id}/turns/{turn_id}/events` ưu tiên header `Last-Event-ID`, kiểm tra ACL/RLS trước khi mở stream (`404`, 0 byte SSE rò) và ở mỗi vòng poll, tách event đã commit (`committed: true`) khỏi `heartbeat` (`committed: false`), đóng luồng sạch ở trạng thái terminal.
- **W2.5 (Hủy hợp tác, mất worker & phục hồi):** `POST /api/v1/workspaces/{workspace_id}/turns/{turn_id}/cancel` (`200` khi `queued`/đã hủy, `202` đặt `cancel_requested` khi `running`, `409 TURN_ALREADY_FINALIZED` sau commit); worker kiểm tra `cancel_requested` dưới khóa trước mỗi commit và phục hồi lượt crash ở bước 2 tái dùng `result_id`. Cập nhật CLI (`turn cancel`, `turn create --wait`, `turn get` hiển thị `revision` và `cancel_requested`).
- **Pipeline & hồi quy:** `tools/w2_pipeline.py` (bản sao sạch, chặn thiếu nguồn `exit 2`, roundtrip DB trống `0001+0002` kiểm 11 bảng / 6 `FORCE RLS` / 3 FK `memberships` / quyền tối thiểu hai role, kiểm end-to-end 4 dịch vụ Compose, redact toàn bộ `command`/`stdout`/`stderr`, đối chiếu hash snapshot trước/sau). Cập nhật `test_w1_3_turns_idempotency.py`, `test_w1_4_cli.py` chạy với `WorkerProcess` thật.

### Phép kiểm đã chạy

- Đã dọn 3 chi tiết audit cuối của Phần 1: xóa script cũ `tools/w1_pipeline.py` (gỡ khỏi `RUFF_TARGETS` trong `tools/w2_pipeline.py`), bỏ cạnh chưa dùng `("running", "queued")` khỏi `state_machine.py` (cả 6/6 cạnh còn lại đều có bằng chứng thực), và nâng cấp `test_w2_5_cancel_recovery.py` dùng **2 session riêng** cùng kiểm chứng thật `queued → cancelled` và `running → failed` (`MAX_ATTEMPTS_EXCEEDED` tự nhiên sau 3 lần crash).
- `python -X utf8 -B tools/w2_pipeline.py --check-compose-stack` (stack 4 dịch vụ build mới từ volume trống với mật khẩu động cho 3 role; đã `docker compose -f compose.yaml down`) → **exit `0`**, `checks_ok: true`, `missing_source_blocked: true`, `snapshot_unchanged: true`, **`EVIDENCE_SECRET_LEAK=false`**, **13/13 bước đạt điều kiện**, **27/27 pytest passed, 0 failed, 0 errors, 0 skipped**, `ruff format --check` (47 tệp), `ruff check`, `mypy` (32 tệp nguồn).
- Lịch sử các lần chạy trước được giữ nguyên: `G2-20261224T150651Z` (exit `1`, 23/27 do Compose `worker` tranh lượt với host `pytest`, đã sửa) và `G2-20261224T150952Z` (exit `0`, 27/27 pass).
- Bằng chứng cục bộ mới nhất (ngoài Git): `%LOCALAPPDATA%\AgentOS\evidence\G2-20261224T154022Z\summary.json`.

### Còn thiếu & bước tiếp

- Đã cập nhật Excel tiến độ cho cả GĐ1 (`W1.1–W1.5`, `R01–R02`) và GĐ2 (`W2.1–W2.5`, `R03`, `R04`, `R09`, `R10`) ở trạng thái `Đã làm` / `REVIEW`. Cần người rà độc lập đối chiếu chứng cứ và commit mốc GĐ1+GĐ2. Bước tiếp theo: GĐ3 (`W3.1–W3.2`: tiếp nhận tệp & cách ly quyền, danh mục công cụ và chính sách).

## 2026-12-24 · W1.1–W1.5, R01, R02 · Hoàn tất & gia cố sau audit Giai đoạn 1 (chờ rà độc lập)

Triển khai và gia cố trọn vẹn Giai đoạn 1 trên nền [a4be32c](https://github.com/thangnm1-tm/AgentOS/commit/a4be32cc0173035f2fb4ad18ad23401e3eed1e6c) (mốc lùi trước giai đoạn `a4be32c`). Không chạm phạm vi W2+, không dùng mock, stub, dữ liệu giả, `pilot/*`, và **không có mật khẩu cứng trong mã nguồn hay log bằng chứng**. Trạng thái hiện tại: **REVIEW** (chạy cục bộ `local_execution`, không gắn nhãn CI từ xa, chưa điền tên người rà và chưa ghi PASS).

- **W1.1 (Compose đủ 3 dịch vụ & sức khỏe):** `compose.yaml` (`postgres:17`, `migrate`, `api` non-root `appuser` chỉ dùng role `agentos_app`), `backend/Dockerfile`, `docker/postgres/init-roles.sh` (LF, nhận `AGENTOS_APP_PASSWORD` động từ env), `.env.example`, `backend/pyproject.toml` + `uv.lock`. Đã bỏ toàn bộ mật khẩu mặc định khỏi `backend/app/config.py`, `backend/tests/`, `tests/e2e/` và `tools/w1_pipeline.py`.
- **W1.2 (Danh tính, phiên, FK thành viên & RLS):** `backend/alembic/versions/0001_w1_core.py` và `backend/app/db/models.py` (8 bảng, thêm 3 FK ghép `(workspace_id, identity_id) → memberships`, `ENABLE` + `FORCE ROW LEVEL SECURITY`), `backend/app/db/{session,bootstrap}.py` (`set_config(..., true)` cục bộ theo transaction chống rò pool).
- **Tách lớp miền khỏi HTTP Adapter (`AGENTS.md §4`):** `backend/app/core/{errors,auth_service,session_service,turn_service,releases,security,idempotency}.py` (`auth_service` chống timing-attack bằng scrypt giả; `api/{auth,sessions,turns}.py` chỉ là thin adapter).
- **W1.3 (Idempotency siết chặt — R01, R02):** `route` dùng template cố định `TURN_CREATE_ROUTE_TEMPLATE` để chặn cả trường hợp tái dùng `Idempotency-Key` sang session khác trong cùng workspace (`409 IDEMPOTENCY_KEY_CONFLICT`), khóa `pg_advisory_xact_lock`, gắn nhãn `direct_lookup_no_ai`, `ai_used: false`.
- **W1.4 (CLI đọc dữ liệu thật):** `backend/app/channels/cli.py` (Typer + httpx, lưu state ngoài repo, chặn token trong URL, hiển thị nhãn `Truy vấn trực tiếp từ nguồn công khai (chưa dùng AI)`). Bổ sung test ngắt TCP thật **sau khi server đã commit `202`** và nối lại đúng `turn_id` bằng khóa cũ.
- **W1.5 (Pipeline bản sao sạch & kiểm thử thật):** `tools/w1_pipeline.py --check-compose-api` (bản sao sạch, chặn thiếu nguồn `exit 2`, lưu `git status --short` + manifest file copy, `ruff format --check`, `ruff check`, `mypy`, roundtrip `alembic` trên DB **trống hoàn toàn**, kiểm tra full Compose `api` `/live`/`/ready`/ngắt & phục hồi DB, toàn bộ `pytest` với `--rootdir` hiển thị đúng đường dẫn thật, redact toàn bộ `command`/`stdout`/`stderr`, đối chiếu hash snapshot trước/sau). Bỏ unit test tự sửa byte bản sao nguồn để bám nghiêm ngặt `AGENTS.md §2`.

### Phép kiểm đã chạy

- `python -X utf8 -B tools/check.py` → `CATALOG_OK steps=55 cases=60 public_rows=5` (exit `0`).
- `python -X utf8 -B tools/check_tracker.py` → `TRACKER_OK` (exit `0`, bảng Excel chưa cập nhật trạng thái nghiệm thu).
- `python -X utf8 -B tools/releases.py check` → 5 bản ghi (exit `0`).
- `python -X utf8 -B tools/w1_pipeline.py --check-compose-api` trên stack build mới từ volume trống với mật khẩu động (`postgres` healthy, `migrate` exit `0`, `api` ready; đã `docker compose -f compose.yaml down`) → **exit `0`**, `checks_ok: true`, `missing_source_blocked: true`, `snapshot_unchanged: true`, **`EVIDENCE_SECRET_LEAK=false`**, **13/13 bước đạt điều kiện**, **21/21 pytest passed, 0 failed, 0 errors, 0 skipped**, SHA-256 `data/public/fastapi-releases.json` giữ nguyên `198c8f2110a49ae19ad5852c9b40c34fc9c3b4e62f989fc515f74be4c2d95cb0`.
- Bằng chứng cục bộ mới nhất (ngoài Git): `%LOCALAPPDATA%\AgentOS\evidence\G1-20261224T144701Z\summary.json` (giữ lịch sử các lần chạy trước gồm `G1-20261224T142911Z`, `G1-20261224T142942Z`, `G1-20261224T143124Z`, `G1-20261224T143257Z`, `G1-20261224T144417Z`, `G1-20261224T144559Z`).

### Còn thiếu & bước tiếp

- Cần người rà độc lập đối chiếu chứng cứ, commit mốc GĐ1 và cập nhật trạng thái Excel khi được duyệt. Docker Desktop/Compose đã dừng sạch sau khi thu thập chứng cứ. Bước tiếp theo: rà GĐ1 hoặc bắt đầu GĐ2 (`W2.1–W2.5`: state machine, lease/epoch worker, checkpoint/resume, SSE).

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
