# Technical delivery — Claude hardening

- Ngày: 2026-11-29. Owner: TechLead.
- Yêu cầu: thực hiện toàn bộ kế hoạch `claude-discuss.md`, xác minh tiến độ thực tế, chia BE/FE/QA song song.
- Gốc tích hợp: `47cfe5c`; nhánh `integration/claude-hardening`. Không sửa trực tiếp `main`.
- Git chưa cấu hình remote. Dùng branch, worktree, commit và review cục bộ; chưa có GitHub PR. Không tự tạo remote.

## Sự thật đã kiểm

- Worktree gốc sạch trước khi làm. `1519553` đã triển khai Unified Planner / Deep Tabular / Budget-Aware Verifier của discuss4. Không coi toàn bộ discuss4 là chưa làm.
- `cff11b0`, `65397de`, `47cfe5c` triển khai ba chặng UX liên quan discuss5. Commit là bằng chứng triển khai, không thay thế nghiệm thu.
- Baseline: `python -m pytest tests/ -q`: 54 passed, 1 warning, 44.95s; thêm cảnh báo pytest-asyncio về fixture loop scope. `ruff check myrag tests`: pass; `mypy myrag`: pass, 50 source files. Chưa chạy frontend gate ở TechLead.
- `QueryPlan.target_sheets` còn list[str], catalog chọn sheet còn dict theo tên, prompt cắt 60 sheet. H1 cần test tái hiện; chưa kết luận H2.
- `_make_table_name` hiện có hash đường dẫn file và slug sheet. H2 va chạm giữa hai đường dẫn khác nhau chưa được quan sát; vẫn cần kill-test qua ingest và DuckDB.
- Verifier chưa có coverage, giới hạn 16 citation. Code-check có nhánh chấp nhận bất kỳ số nào trùng. UI có nhãn xanh chỉ theo status.
- `judge_input_gate` gọi adapter System One; đây không phải cổng không suy luận. Chưa đo độ trễ/cost thật.
- CBM: project `D-Learning_Programing-my-project-MyRAG`, generation `2026-11-27T11:01:55Z`, watched/ready; coverage exact backend paths metadata_match/no_recorded_issue. Có gap CSS; .agents bị ignore nên tài liệu phải đọc trực tiếp.

## Hợp đồng và invariant

Nguồn kế hoạch: `claude-discuss.md`; kiến trúc nền: discuss3 + ADR-01..08; đối chiếu discuss4 mục 3 sau M2/M4. Không viết lại router; không vector shortlister; không map-reduce verifier trong đợt này. ADR-05, SQL read-only, async-first, fail-loud System One, cấu hình ba provider riêng và Vault read-only giữ nguyên.

- SheetRef frozen `(file_id, sheet_name)`; ID ngắn chỉ tại adapter LLM. ID lạ hoặc tên sheet cũ mơ hồ không được tự chọn. Scope là giao scope người dùng với target file của planner, không nới khi rỗng. 100% cột khi đã target sheet.
- RetrievalBudget gom giới hạn truy xuất/prompt; mọi bỏ bớt catalog phải có truncated, không che sheet thứ 61. FTS5 shortlister chỉ khi điều kiện kích hoạt được xác minh.
- CitationRef / resolver chung trả resolved, ambiguous hoặc invalid; luôn ràng buộc evidence của lượt hiện tại. API mới dùng POST `/api/chat/resolve-citation`, body `{label, citations}`; chỉ resolve các bản ghi evidence, không cấp quyền đọc file. FE không tự suy đoán riêng bằng regex.
- SSE giữ status cũ `verified|caution`; thêm `coverage {checked,total,answer_checked_chars,answer_total_chars}`. checked/total đếm citation có excerpt được gửi đầy đủ cho kiểm chứng ngữ nghĩa; citation bị cắt excerpt không được tính đầy đủ. Answer bị cắt cũng phải chặn verified. `verified` chỉ khi phủ hết và không có cảnh báo. `coverage` vắng ở dữ liệu cũ phải hiển thị thận trọng, không suy ra đã phủ hết.
- Mọi vị trí citation kiểm bằng code; chọn tối đa 16 citation theo claim/code-check có số liệu. Không hard-code miền hoặc thêm regex ngôn ngữ riêng.
- M5 giữ route nối tiếp. Chỉ đo, không tự chốt ngưỡng đổi router. Phân biệt chot1.action/route, executed_route, TTFT, planner duration/call/wasted, p50/p95.

## Ownership và thứ tự

| Luồng | Owner | Worktree và branch | Phạm vi độc quyền |
|---|---|---|---|
| X | BE Dev | `D:/Learning_Programing/my-project/MyRAG-worktrees/claude-x`, `fix/sheet-hierarchy-hardening` | query_planner.py, tabular_query.py, chat_engine.py, track_a_tabular.py, tabular_store.py, store.py, telemetry router; module sheet_ref/retrieval_budget/hierarchy mới; test các module này |
| Y | FE Dev | `D:/Learning_Programing/my-project/MyRAG-worktrees/claude-y`, `fix/citation-coverage-hardening` | verifier.py, system_one.py, api/routers/chat.py, frontend; module citation_ref mới; tests/rag/test_verifier.py, tests/ai/test_system_one.py, tests/citations mới |
| Q | QA | `D:/Learning_Programing/my-project/MyRAG-worktrees/claude-qa`, `test/claude-hardening-acceptance` | chỉ tests/acceptance mới, báo cáo QA riêng; không sửa test/source của X/Y |
| T | TechLead | worktree gốc, `integration/claude-hardening` | ADR-09, README/progress/discuss4/plan, contract decisions, tích hợp và nghiệm thu |

X: M1a red trước, M1b, M3 pha A, M5 instrumentation, M6 pha B. Y: M2 rồi M4. QA chạy baseline và kill-test trước, sau đó kiểm thử độc lập artifact từng nhánh. Không merge/push từ nhánh worker; commit một thay đổi logic, gửi hash và evidence về TechLead. Không xóa worktree đang hoạt động.

## Gate nghiệm thu

- M0: baseline xanh; cập nhật progress 54 thay vì 28; ADR-09 accepted về contract, chưa tuyên bố implementation done.
- M1: hai workbook cùng Data, đảo catalog, đúng file/sheet/dòng/giá trị; ID lạ/mơ hồ hỏi lại; sheet 61 tìm được; giao scope rỗng không fallback rộng; test table collision qua ingest thật ở thư mục tạm.
- M2: Trang 5 trong 1 PDF đúng; 2 PDF ambiguous; 50 không khớp 5; 5-99 không pass; property mọi kết quả là tập con evidence, range xử lý bằng khoảng.
- M3/M6: ghi chú đầu bảng, ba cấp, 30 anh em, miền không thuế, con mồ côi. Differential pha A/B trên fixture và BT2026 nếu mẫu có sẵn; chỉ bỏ pha A khi khớp.
- M4: >16 citation hoặc >4000 ký tự có sai số cuối phải phát hiện hoặc partial; không có nhãn xanh toàn phần. Kiểm chứng SSE, persisted old/new, Inspector và frontend lint/build.
- M5: có instrumentation và kiểm thử deterministic; p50/p95 từ truy vấn thật chỉ ghi done khi có trace thật. Không dùng fake score làm live benchmark.
- M6 vận hành: không sửa Vault. Không tự chạy re-index DB thật. Thử backup/migrate/re-index/rollback trên bản sao; báo phần cần chạy có kiểm soát. Backup SQLite/DuckDB trước thay đổi index thật.
- Sau merge X rồi Y rồi QA: full pytest, ruff, mypy, frontend lint/build; code review cả Standards và Spec. Không bỏ/xfail test để làm xanh.
- Dừng khi mọi acceptance có evidence; thiếu key, dữ liệu thật, quyết định ngưỡng hoặc rollback chưa kiểm phải ghi blocker/open, không tuyên bố release ready.

## Trạng thái

- M0 baseline backend: DONE. ADR/plan được chuẩn bị bởi TechLead.
- X/Y/Q: chuẩn bị giao đồng thời.
- M5 số đo thật, M6 re-index thật và các hạng mục gated: chưa thực hiện.
