# Backend hardening — review artifact cca3ac4

## Review Spec và SQL adversarial

- **Sai nguồn [đã sửa `b750ae9`]:** `claude-discuss.md` tiêu chí bắt buộc “Không trả số từ sai nguồn mà không báo” và Issue 2 yêu cầu đúng file/sheet/dòng. Ở `cca3ac4`, `myrag/rag/tabular_query.py` `_pick_target_sheet` quét chuỗi SQL thay vì bảng parser xác nhận: literal chứa tên bảng B khiến giá trị A gắn evidence B khi đảo catalog và cả hai sheet cùng target. Regression qua `TabularQueryEngine.query` trên workbook thật/DB tạm: RED 1 failed/1 passed; GREEN 2/2. Sau sửa, parser trả bảng đã validate cho mọi nhánh đầu/repair/normalization retry, không suy từ literal.
- **Partial M5:** `claude-discuss.md` M5 đòi p50/p95 trên truy vấn thật; `route_metrics.py` và chat instrumentation là code/fixture, không phải benchmark thực. Chưa có số đo provider thật; giữ sequential, chưa quyết định router.
- **Partial M6:** spec M6 đòi differential BT2026 và chỉ bỏ phase A khi khớp; `hierarchy.py:28-95` vẫn giữ phase A, `track_a_tabular.py:115-140` có parent pointer hai pha. Chưa có mẫu BT2026, chưa thể xác minh parity thực hoặc rollout index thật.
- **Rủi ro chưa có nghiệm thu tải:** full-doc `chat_engine.py:833-837` gửi mọi safe chunk trong citations, bảo toàn denominator nhưng chưa có budget/kết quả đo payload lớn; không khẳng định sai spec hoặc an toàn tải.
- **Scope creep:** không xác nhận độc lập. Review có chọn lọc, không thay thế Standards review của FE/QA.

### Kiểm thử độc lập sau sửa
- Cú pháp qualified schema/catalog, CTE shadowing, join/subquery vượt bảng, table function bị từ chối; CTE/subquery hợp lệ vẫn chạy: `tests/rag/test_backend_review_sql.py` qua engine public seam và DuckDB/fixture workbook thật ở thư mục tạm, hai thứ tự catalog.
- `pytest tests/rag/test_backend_review_sql.py tests/rag/test_sheet_scope_sql.py tests/acceptance/test_public_scope_boundaries.py tests/acceptance/test_sql_scope.py tests/acceptance/test_sheet_identity.py -q --tb=short`: **58 passed 23.03s**, exit 0. Bao gồm public chat initial/repair sẵn có; chưa thêm test public chat cho lỗi literal mới.
- `ruff check myrag tests`: exit 0. `mypy myrag`: exit 0, 55 files. Full suite, browser và live provider không chạy ở wave review này.
- Giới hạn: schema/database-qualified SQL và table function cố tình fail-closed; không khẳng định bao phủ mọi cú pháp DuckDB. Không sửa Vault/index thật, không gọi provider, không merge main.

## Trạng thái lịch sử wave 3 và wave 2

Các checkpoint bên dưới không phản ánh các gate đã đóng tại `cca3ac4`.

## Wave 3 — 3659ad26859ff87f9aee3983a5c995cbbb40aecc
- `file_ids=[]` bị từ chối trước khi retrieval; executor trực tiếp cũng từ chối scope rỗng. Không còn cắt danh sách sheet đã target ở ba sheet; giữ toàn bộ cột.
- Nối resolver phân cấp async pha A cho mọi dòng có index, loại bỏ context lưu cũ khỏi summary và bỏ helper radius 6. Hai acceptance hierarchy RED trước sửa, GREEN sau sửa.
- Hai planner regression cập nhật fixture có file_id và kết quả SheetRef; unknown target vẫn được kiểm bởi test planner độc lập.
- Full suite: `python -m pytest tests/ -q --tb=short`: 156 passed, 1 warning, 119.82s. `python -m ruff check myrag tests`: pass; `python -m mypy myrag`: pass, 54 source files. Python từ venv repo gốc, PYTHONPATH worktree X. Bao gồm acceptance SQL và full-doc từ artifact tích hợp.
- Chưa chứng minh parser DuckDB an toàn với mọi syntax; chưa bổ sung public chat adversarial ngoài QA sẵn có hoặc regression retry mới. Full-document vẫn gửi tất cả citation: payload chưa có budget/đo độ lớn; không khẳng định an toàn tải lớn. Chưa verify live/provider, BT2026 hay rollout DB thật. Cần TechLead review, tích hợp và QA xác minh trước release. `chat_engine.py` đã ổn định và bàn giao.

## Wave 2 checkpoint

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
