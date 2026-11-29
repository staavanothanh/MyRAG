# Backend hardening — wave 2 checkpoint

Branch `fix/sheet-hierarchy-hardening`, code commit `deecf97201d2044618e410f27fb3acac17470500`, base `bc250191071775315777bcb6a64aa3bd1de2d4f4`. NOT RELEASE READY.

## Đã làm
- SheetRef frozen theo file_id/sheet_name; planner cấp alias S1..Sn, reject alias lạ, tên mơ hồ, tên file không hợp lệ/không duy nhất; duplicate catalog identity raise. Planner áp target file khi resolve legacy name.
- Chat từ chối plan không hợp lệ, truyền file IDs đã chọn vào tabular. DuckDB parser kiểm table references trước mỗi lần execute, retry; chỉ một bảng trong catalog đã chọn; từ chối table function, bảng qualified, bảng ngoài scope. Chưa khẳng định security audit toàn bộ SQL DuckDB.
- Full-document gửi toàn bộ safe_chunks dưới dạng citations tới verifier và SSE để coverage không chỉ tính mẫu. Thay đổi payload có thể lớn; chưa có public stream regression >16 và chưa đo performance.

## Kiểm thử
- Trước sửa: `pytest tests/acceptance/test_sheet_identity.py -q --tb=no`: 8 failed, 5 passed (21.69s).
- Sau sửa: `pytest tests/rag/test_sheet_scope_sql.py tests/rag/test_sheet_ref_planning.py tests/acceptance/test_sheet_identity.py -q --tb=short`: 30 passed (40.36s). Temp DB/Vault, fake model; acceptance 2 thứ tự workbook.
- `ruff check myrag tests`: pass. `mypy myrag`: pass 53 files.
- `pytest tests/ -q --tb=no`: 108 passed, 8 failed (175.03s). Năm hierarchy ngoài ownership, một sync job đang QA điều tra, hai test planner cũ không tương thích contract SheetRef/reject unknown. Không sửa test cũ để che regression: `test_planner_inventory_regression.py::test_planner_sees_sheet_61` chờ list[str]; `test_query_planner.py::test_unified_query_planner_selects_mode_target_sheets_and_multi_source` fixture thiếu file_id và đòi bỏ qua FAKE_SHEET. Cần cập nhật fixture/expectation theo contract hoặc quyết định tương thích trước release.

## Gate còn mở
- Chưa có public stream full_doc >16 regression; chưa xác minh integration Y ngoài suite hiện có. Chưa test adversarial SQL qua public chat end-to-end, mới unit parser và acceptance nguồn. Cần review DuckDB table/function/access và test SQL alias/CTE shadowing trước coi M1 an toàn.
- `file_ids=[]` vẫn bị chuẩn hóa thành None ở boundary hiện có; semantics scope rỗng từ caller chưa được giải quyết. Planner fallback khi lỗi JSON vẫn về text; cần review fail-closed liên tuyến và scope collection. Danh sách nhiều sheet có thể bị cắt `picked[:3]`; cần báo truncation hoặc reject, không coi hoàn tất M1.
- Hierarchy M3/M6, metrics M5, live measurements và rollout/re-index thật ngoài wave này. Không đụng Vault/index thật, không gọi provider thật, không push/merge main.
