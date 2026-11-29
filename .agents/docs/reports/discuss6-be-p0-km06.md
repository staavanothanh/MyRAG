# Discuss6: bổ sung P0 và spike KM06 — CHƯA ĐẠT GATE

Phạm vi: fixture tạm, SQLite/DuckDB thật, adapter giả; không đọc secret, không gọi provider, không thao tác Vault hay index thật. Nhánh `feature/discuss6-be-p0p1`, nền `70f8457`.

## P0 thực hiện trong lượt này

- `VaultSyncJobManager.start_sync` có khóa asyncio trước lần ghi job đầu tiên. Tám lời gọi đồng thời qua **cùng một instance** trả cùng job và chỉ thực hiện một sync. Đây không phải khóa xuyên process, không là idempotency bền vững và không bảo vệ các route bỏ qua manager.
- Lưu `scan_complete` và `outcome` vào kết quả sync job; scan không đầy đủ không được đánh dấu `completed`, kể cả connector không đưa lỗi cụ thể. Kết quả đọc lại từ DB giữ nguyên. Các route sync/conflict/mirror trả thêm trường tương ứng; job legacy thiếu trường giữ `null`, không tự cho là thành công.
- Bổ sung test scan không đầy đủ, không suy ra xóa, không gọi embedding; kiểm root thiếu đã có ở commit nền. Test chỉ là fixture, không chứng nhận kiểm quyền NTFS thực, root identity hoặc symlink/junction.

## KM06: evidence và phản ví dụ

`tests/acceptance/test_operational_safety.py::test_snapshot_preserves_operational_data_but_full_restore_rewinds_new_chat` thực hiện snapshot SQLite qua backup API và copy DuckDB khi fixture không có writer. Snapshot được mở lại và so sánh nội dung chat/citation JSON và memory; sau snapshot thêm một chat vào DB gốc và đối chiếu: bản snapshot không chứa chat mới. Vì vậy **phục hồi cả SQLite về snapshot sau khi mở ghi sẽ làm mất chat mới**. Đây là phản ví dụ có kiểm thử, không phải proof phương án phục hồi chọn lọc.

Test `test_backup_rebuild_and_rollback_on_copied_temp_index` trước đó diễn tập một index mới và phục hồi cặp SQLite/DuckDB trên fixture; chỉ so tabular semantics và bytes nguồn. Cả hai test **không** thực hiện cutover hoặc chứng minh citation thực tế an toàn, source ID/lifecycle/decision, cache/tree đồng bộ, WAL có writer, Windows open handles, request/SSE drain, crash/restart, journal, fail injection, rollback chọn lọc hay bảo vệ writes mới. Không có measurement hash/row-count và không đủ bốn bài spike §13.1. KM06 vẫn BLOCKED, rebuild production HOLD.

## Các blocker cần TechLead quyết định/điều phối

1. KM02: lock theo index root thực sự xuyên process và mọi writer, crash recovery, idempotency key bền vững, route sync đồng bộ/GDrive/docs-update và background dùng chung facade. `asyncio.Lock` chỉ sửa race một instance, không nên nhận là KM02 hoàn chỉnh.
2. KM01: plan/fingerprint/embedding space, root identity và bảo vệ khi root thay thế; durable last-successful-sync, hợp nhất lỗi từ mọi route; không khẳng định compatibility/integrity khi chưa kiểm.
3. KM04–05: hàng đợi revision/detector, scope/lifecycle, retry typed errors và persistent dedupe. Sync trước rồi scan vẫn bỏ sót.
4. KM06: chọn thiết kế duyệt trước; cần thêm prototype/test bốn bài spike, đặc biệt bảo toàn writes mới khi rollback, citation theo revision và drain Windows; không có bằng chứng để cho phép KM08–10 hoặc bật nút.
5. QA test `test_sync_then_scan_deduplicates_the_same_sync_request` gọi tuần tự hai lần nhưng không có idempotency key; cần chốt contract: hai lần hoàn tất độc lập không mặc định là một request. Cần cả test request trùng key/payload và hai request độc lập sau khi nguồn đổi.

## Kiểm chứng

Cwd worktree BE, Python từ `.venv` repo root:

- `python -m pytest tests/ -q`: 223 passed, 1 warning, exit 0.
- `python -m ruff check myrag tests`: pass, exit 0.
- `python -m ruff format --check myrag tests`: 121 files formatted, exit 0.
- `python -m mypy myrag`: no issues in 56 source files, exit 0.
- `git diff --check`: exit 0; Git báo chuyển LF/CRLF cho một file test.

Không claim nghiệm thu AC01–27, không claim production readiness hoặc P0 hoàn tất. Không migration mới trong lượt này; `005_knowledge_maintenance.sql` của commit trước vẫn additive.
