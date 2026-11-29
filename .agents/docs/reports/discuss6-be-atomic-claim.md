# Discuss6: giới hạn của atomic sync claim

Base `6913c35`. Hai route `/sync` và `/sync/start` dùng cùng manager; SQLite `BEGIN IMMEDIATE` atomically kiểm tra bất kỳ sync job đang running và ghi claim mới. Claim chưa có lease hoặc takeover: row running còn tồn tại sau process chết sẽ chặn request mới bằng 409 `sync_outcome_unknown`, không tự lặp paid work. Job local đang chạy vẫn được join. Hai request không key tuần tự sau job hoàn tất tạo hai job khác nhau.

Progress/completion cập nhật có điều kiện id + trạng thái running, không thể làm sống lại row terminal. Không có fencing cho index/provider, không có takeover, không chứng minh stale worker không ghi side effect nếu dữ liệu ledger bị thay đổi bởi actor khác. Đây không phải ownership/lease hoàn chỉnh. Không đổi schema, không migration, không bật rebuild.

| Yêu cầu | Evidence / trạng thái |
|---|---|
| Claim đồng thời process | PASS: hai spawned process cạnh tranh DB tạm, một thắng |
| Process sống / process chết | PASS: `/sync` và manager start từ process khác từ chối; sau kill không tự chạy lại |
| Stale progress | PASS: update của job terminal không làm sống lại row sau claim job khác |
| Liveness vs crash outcome | CHƯA ĐẠT: cả hai đều 409 unknown, job chết vẫn hiện running |
| Fencing side effect / recovery | CHƯA ĐẠT: không takeover, không fencing provider hoặc mọi index writer |
| Idempotency key + payload hash | CHƯA LÀM; không hứa exactly-once provider |
| Tất cả writer khác | CHƯA ĐẠT: mirror/docs-update trực tiếp chưa dùng job claim |
| Cancel/failure paid work | CHƯA ĐẠT: status failed/cancelled hiện tại không chứng minh outcome provider; retry thủ công có thể tốn credit |
| KM04/05, KM06 | Ngoài thay đổi này; coverage và rollback rebuild chưa được chứng minh. Rebuild HOLD |

Test: `python -m pytest tests/ -q --tb=short`: 243 passed, 1 warning, exit 0; focused `tests/ingest/test_job_startup_recovery.py tests/ingest/test_sync_jobs.py`: 11 passed, exit 0. `ruff check myrag tests`, `ruff format --check myrag tests`, `mypy myrag`, `git diff --check` pass. Python từ `.venv` tại repo gốc, fixture SQLite/process và fake provider; không dùng Vault/model thật.

Vận hành: không xóa row running hoặc mở khóa thủ công khi chưa điều tra outcome; backup index trước bất kỳ can thiệp recovery. Rollback code không tự giải quyết row cũ và khôi phục race cũ. Không release hoặc merge dựa riêng vào thay đổi này.
