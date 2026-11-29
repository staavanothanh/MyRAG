# Discuss6 KM02 — chặn recovery không có bằng chứng ownership

Base `2e08687`; branch `feature/discuss6-be-p0p1`. Chưa đạt KM02, release HOLD, rebuild khóa.

## Behavior và evidence

Startup trước đây chạy UPDATE toàn bộ `vault_sync` đang `running`, không phân biệt process sống và process chết. Test mới dùng process spawn chạy job thật với sync fixture chờ event, process thứ hai đi qua lifespan FastAPI trên cùng SQLite. Trước sửa test FAIL: status thực tế `failed`, kỳ vọng `running`. Sau sửa test PASS; sau đó thả event, job hoàn tất `completed`. Không có provider hoặc Vault thật.

Đã loại bỏ UPDATE và phương thức không an toàn. Startup không còn quyết định job nào đã chết. Test thứ hai terminate process đang chạy và xác nhận startup để nguyên `running`: đây là trạng thái không chắc chắn, **không phải bằng chứng job còn sống**, không tự retry hoặc tự đánh dấu thất bại. API hiện vẫn trả `running` cho hàng cũ; UI/operator có thể hiểu nhầm. Không có cơ chế tự phục hồi hay terminal interrupted cho crash cứng. Shutdown có kiểm soát vẫn dùng đường `failed/cancelled` sẵn có.

## AC / hạn chế

| Mục | Trạng thái | Bằng chứng / thiếu |
|---|---|---|
| Startup không làm fail job process khác | PARTIAL | Test process thực + lifespan; chưa kiểm mọi timing/startup đồng thời, mọi hệ điều hành hoặc DB filesystem. |
| Crash/recovery, fencing, race, retry | BLOCKED | Crash fixture xác nhận giữ nguyên `running`; chưa có ownership hoặc recovery có fencing và chưa kiểm retry xuyên process. |
| Durable idempotency | BLOCKED | Chưa có key/payload hash/ledger; hai request không key không mặc định trùng; cùng key và payload, khác payload, thay nguồn chưa kiểm. |
| Provider exactly-once | NOT VERIFIED | Crash sau provider thực hiện nhưng trước commit có outcome không chắc chắn; local lock/ledger không đủ chứng minh exactly-once bên provider. |
| Điều phối writer, root | PARTIAL | Lock đang bao sync/docs-update; mirror, ingest và writer khác chưa chứng minh cùng protocol; root identity bền vững chưa có. |
| KM04–05 coverage/lifecycle | PARTIAL | Không có thay đổi trong commit này; revision pair, scope, fingerprint và invalidation còn thiếu. |
| KM06 rebuild | BLOCKED | Chưa có rollback/cutover bảo toàn chat/citation, cancel/failure và model dimension; không bật rebuild. |

## Thiết kế tiếp theo

Cần claim/ownership bền vững theo job, với primitive process-liveness đáng tin cậy trên filesystem local được hỗ trợ, fencing cho từng lần ghi job, và atomic transaction gắn key + payload hash + job. Phải xử lý cửa sổ tạo row/nhận ownership, process chết, process tái sử dụng ID, shutdown và tranh chấp; legacy row thiếu owner không thể tự suy ra đã chết. Phải quyết định cách biểu diễn `unknown/interrupted` trong API/FE và chính sách xử lý provider outcome không chắc chắn trước khi tự retry. Giải pháp lease theo đồng hồ đơn thuần có thể hết hạn khi worker còn sống và không tự ngăn side effect cũ; không triển khai giả an toàn.

## Migration / vận hành

Không đổi schema, endpoint, auth hay config; không có migration mới. Legacy `running` sẽ vẫn là `running` kể cả sau crash, cần xử lý thủ công thận trọng ngoài phạm vi commit; không trực tiếp sửa database khi chưa có quy trình/backup. Rollback code khôi phục lỗi false-failed nên không khuyến nghị khi có nhiều process. Không merge hay đụng dữ liệu thật.

## Kiểm thử

Chạy tại worktree, Python `.venv` repo root, `PYTHON_DOTENV_DISABLED=1`. Regression trước sửa: 1 failed, exit 1. Sau sửa focused `pytest tests/ingest/test_job_startup_recovery.py tests/ingest/test_sync_jobs.py -q --tb=short`: 8 passed, exit 0. Full `pytest tests/ -q --tb=short`: 240 passed, 1 warning, exit 0. `ruff check myrag tests`, `ruff format --check myrag tests`, `mypy myrag`: exit 0. Test giả, không đọc secret, không gọi model thật hay reindex.
