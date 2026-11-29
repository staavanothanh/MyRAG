# Backend Claude hardening — checkpoint X

Ngày 2026-11-29. Worktree `D:/Learning_Programing/my-project/MyRAG-worktrees/claude-x`, branch `fix/sheet-hierarchy-hardening`. Baseline `7b3eec9` (source baseline `47cfe5c`). Đây là checkpoint chưa nghiệm thu toàn bộ M1/M3/M5/M6.

## Đã làm

- `36e2f6e`: từ chối tên sheet trần không tồn tại hoặc mơ hồ tại `TabularQueryEngine._select_candidate_catalog`; query có target nhưng không resolve trả bundle lỗi thay vì chạy SQL. Thêm fixture hai workbook `.xlsx` cùng sheet `Data`, ingest thực tế vào SQLite/DuckDB tạm.
- `a2fa032`: `RetrievalBudget.max_planner_sheets` mặc định 256, không còn cắt 60 sheet im lặng. Nếu inventory vượt budget, `QueryPlan.catalog_truncated=True`, không gọi planner LLM, chat yêu cầu người dùng thu hẹp phạm vi. Không bật FTS shortlister. Giới hạn 256 là giới hạn tạm, chưa dựa trên benchmark và không giải quyết mọi catalog lớn.

## Red/green

- Trước `36e2f6e`: `pytest tests/ingest/test_sheet_identity_regression.py -q` có 2 failed / 1 passed. Cả hai thứ tự catalog đều chọn nhầm workbook đối diện khi truyền `Data` mơ hồ. Sau sửa: cùng test kết hợp `tests/rag/test_input_router_and_tabular_rag.py`: 6 passed.
- H2 kill-test: 2 workbook khác đường dẫn, cùng sheet `Data`, ingest qua `VaultSync`, hai bảng DuckDB riêng và giá trị khác nhau: passed trước sửa. Đây chỉ là bằng chứng cho fixture này, không chứng minh không bao giờ va chạm hash/slug. Không đổi naming hoặc re-index.
- Trước `a2fa032`: `pytest tests/rag/test_planner_inventory_regression.py -q` fail do prompt không có entry Sheet61 (test kiểm tra entry, không nhầm với chữ Sheet61 trong câu hỏi). Sau sửa, test mới và `tests/rag/test_query_planner.py`: 8 passed.
- Full `python -m pytest tests/ -q`: 59 passed, 1 Starlette deprecation warning, 50.86s; thêm cảnh báo pytest-asyncio fixture loop scope. `python -m ruff check myrag tests`: pass. `python -m mypy myrag`: pass, 51 source files. Dùng Python venv repo gốc, cwd worktree X; DB/vault trong pytest tmp_path, fake adapter.

## Chưa hoàn thành — không coi là nghiệm thu

1. M1 chưa đóng: chưa có `SheetRef(file_id, sheet_name)`, alias LLM `S1..Sn`, từ chối alias lạ, scope giao `target_files` với user scope hoặc test đúng file/sheet/dòng/giá trị với hai thứ tự qua end-to-end. Planner baseline vẫn có thể loại target sheet lạ/mơ hồ thành danh sách rỗng trước khi tới chốt mới; khi đó fallback rộng vẫn có nguy cơ. Chốt ở executor chỉ bảo vệ khi target trần thực sự được truyền xuống. Model SQL cũng chưa bị ràng buộc thực thi vào tập bảng target.
2. Catalog >256 chỉ hỏi thu hẹp; chưa test chat integration cho nhánh này, chưa thiết kế token-budget theo kích thước từng sheet, chưa gom hết giới hạn retrieval và chưa có FTS shortlister.
3. M3, M5, M6 chưa thực hiện: hierarchy pha A/B, `parent_row_index`, differential, telemetry TTFT/planner/route/p50/p95, kiểm thử backup/re-index/rollback trên bản sao. Chưa đo live, chưa re-index DB thật, chưa xác minh BT2026 fixture.
4. Không sửa file do FE hoặc QA sở hữu; chưa xác minh tích hợp M2/M4 và additive verification sau merge.

## Handoff

TechLead chỉ cherry-pick hai commit nếu chấp nhận checkpoint chưa hoàn chỉnh; không coi fix bảo vệ toàn bộ pipeline và không release dựa trên checkpoint. Tiếp tục M1b end-to-end, M3, M5, M6, sau đó QA độc lập và full gates.
