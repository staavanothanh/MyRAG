# Discuss6 — root thay đổi trong lúc quét: một phần, chưa đạt P0

Base `fbc31fc`, branch `feature/discuss6-be-p0p1`. Chỉ fixture tạm; không đọc secret, chạy Vault thật hoặc gọi model. Rebuild tiếp tục HOLD.

## Regression và giới hạn

`tests/ingest/test_knowledge_maintenance.py::test_root_replaced_during_scan_does_not_delete_index` thay thư mục fixture bằng thư mục rỗng ngay khi bắt đầu `os.walk`. Trước sửa, test FAIL: `scan_complete=True`, `deleted=1`. Sau sửa scan so sánh đường dẫn resolve và `(st_dev, st_ino)` trước/sau traversal, báo incomplete; sync không xóa manifest và không gọi embedding. Đây là kiểm tra best-effort, không phải snapshot hoặc file handle bảo vệ toàn bộ khoảng thời gian sử dụng.

**Blocker:** thay root giữa hai lần sync vẫn có thể bị hiểu là xóa toàn bộ dữ liệu cũ. Thay root sau khi scan kết thúc, giữa các thao tác stat/resolve, thay rồi trả lại, inode reuse, và Windows junction/handle race chưa được loại trừ. Chưa lưu root identity bền vững, chưa có cơ chế pin root/snapshot và chưa kiểm every writer. Không tuyên bố AC05/20 đạt; không dùng thay backup.

## Ma trận AC/evidence theo phạm vi

| AC | Trạng thái | Bằng chứng/thiếu |
|---|---|---|
| AC01–04 | PARTIAL / NOT VERIFIED | Inspection không gọi model và lỗi scan có fixture; health/fingerprint/compatibility và UI chưa chứng nhận. |
| AC05, AC20 | NOT VERIFIED | Regression root đổi trong scan là một trường hợp; identity bền vững, root swap ở thời điểm khác, snapshot/cutover chưa được bảo vệ. |
| AC06–10, AC18–19, AC25–26 | NOT VERIFIED | KM06 chưa đạt bốn bài spike; không có rollback chọn lọc, journal, drain hoặc tương thích embedding space. Test snapshot trước đây cho phản ví dụ full restore làm mất chat mới. |
| AC11–12, AC21–22 | NOT VERIFIED | Queue/backfill và một số test retry tồn tại; revision pair, scope, lifecycle, crash/chi phí provider và mọi nhánh retrieval chưa đầy đủ. |
| AC13–17, AC23–24, AC27 | NOT VERIFIED | Outcome sync/partial chỉ có bằng chứng backend một phần; idempotency bền vững, budget/provider ledger, FE/usability và recovery chưa được nghiệm thu. |

## Kiểm tra

Trong worktree BE, dùng Python `.venv` repo root. `pytest tests/ -q`: 236 passed, 1 warning, exit 0. `ruff check myrag tests`: exit 0. `mypy myrag`: exit 0, 57 source files. `ruff format --check myrag tests` lần đầu exit 1 do format file sửa, đã chạy formatter; kiểm lại sau đó theo báo cáo bàn giao. `git diff --check`: exit 0 (cảnh báo LF/CRLF). Test trên chỉ dùng filesystem tạm/adapter giả.

## Phần chưa làm

- KM02: durable idempotency key và conflict payload, điều phối toàn bộ writer, root identity bền vững, race nhiều process toàn luồng. Không tự coi hai request không key là trùng.
- KM04–05: coverage và invalidation revision/collection/lifecycle, dedupe bền vững sau resolve/crash, provider outcome ledger và mọi đường retrieval.
- KM06: thiếu các thử nghiệm snapshot/cutover/restore, cancellation, citation revision, model-space/dimension và Windows/SSE như §13.1. Chưa có ADR/runbook. Cấm mở rebuild production.
- Các migration additive đã có trên branch chưa được áp vào dữ liệu thật; không rollback code/schema tùy tiện khi chưa có backup và plan tương thích.
