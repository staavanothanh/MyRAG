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
- Wave 1 đã tích hợp X → Y → Q tại `bc250191071775315777bcb6a64aa3bd1de2d4f4`; chưa merge main. Ba worktree worker đã fast-forward tới cùng artifact này.
- TechLead tự chạy nhóm acceptance/citations/X regressions: 13 failed, 38 passed (31.95s). 13 lỗi gồm 8 sheet identity/scope và 5 hierarchy. Citation/coverage regression hiện xanh, chưa thay thế kiểm chứng full_doc/Inspector.
- Full backend trên artifact này: 14 failed, 92 passed (74.33s). Ngoài 13 lỗi nói trên, test sync job cũ thất bại ở current_file; có sleep 20ms trong test, chưa kết luận race test hay regression source.
- TechLead chạy ruff pass, mypy pass 52 files; frontend lint pass, 4 Node tests pass, npm run build mặc định Turbopack pass. Chưa browser E2E/live providers.
- H2 không tái hiện qua ingest thật/temp DuckDB; không đổi naming hoặc re-index vì giả thuyết collision. H1 được chặn một phần nhưng làm cả 4 ca nguồn hợp lệ không ra evidence; unknown alias và giao scope rỗng vẫn có thể truy xuất rộng. M1 chưa nghiệm thu.
- M5 instrumentation/số đo thật, M6 implementation/differential/re-index thật và các hạng mục gated: chưa hoàn tất.

## Wave 2: sửa theo bằng chứng tích hợp

Ownership dưới đây thay thế phân công cũ cho wave này; mọi người giữ worktree/branch hiện có, không sửa main, không sửa Vault/index thật hoặc đọc secret.

- **BE Dev:** tập trung đóng M1 end-to-end. Sở hữu query_planner.py, tabular_query.py, chat_engine.py, sheet_ref.py, retrieval_budget.py và tests sheet/planner/full_doc mới. SheetRef frozen, S1..Sn adapter, target file giao user scope, unknown/ambiguous không fallback, SQL chỉ được đọc đúng bảng target (không chỉ đưa catalog hẹp vào prompt). Bổ sung full_doc coverage: không báo total chỉ theo 16 citation mẫu nếu đã sử dụng nhiều evidence hơn. Chưa tự làm hierarchy trong tabular_query.py; dành seam gọi helper do FE cung cấp cho bước tích hợp tiếp theo.
- **FE Dev:** mở ownership backend cho M3/M6 độc lập: ingest/track_a_tabular.py, db/tabular_store.py, module rag/hierarchy.py mới, tests hierarchy/ingest mới; giữ ownership citation_ref.py/verifier.py/system_one.py/router chat/frontend. Không sửa tabular_query.py/chat_engine.py/store.py. Cung cấp `async resolve_parent_context(*, tabular_store, table_name, row, scan_cap=10000) -> list[str]` trong hierarchy.py; TechLead nối vào tabular_query sau merge. Pha A quét ngược theo depth, có cap, không radius; pha B 2-pass parent_row_index, note/orphan an toàn và generic. Differential fixture; mẫu BT2026 chỉ đọc nếu có, không commit nội dung tài liệu. Chưa được bỏ đường pha A nếu thiếu differential thực tế.
- **QA:** sở hữu tests/acceptance và mở riêng tests/ingest/test_sync_jobs.py để chẩn đoán race bằng synchronization thay sleep, giữ đầy đủ assertion. Không sửa source. Bổ sung acceptance SQL vượt target, full_doc coverage >16 qua public stream, invalid resolver payload; xác minh M2/M4 trên artifact cố định. Báo Standards riêng với Spec; không đọc nhánh implementation chưa commit và không hạ test để xanh.
- **TechLead:** giữ docs/contract/tích hợp; M5 chuyển TechLead sở hữu store.py, telemetry router và module route_metrics mới. Nối instrumentation chat_engine sau khi BE trả commit, không sửa đồng thời file của BE. Giữ sequential; chưa chọn ngưỡng tối ưu khi chưa có số đo thật.

Điều kiện fan-in: BE đóng các ca M1, FE bàn giao helper + pha B, QA bàn giao regression/review. TechLead merge, nối helper và M5, chạy lại toàn bộ gate, rồi giao QA nghiệm thu artifact cuối. Báo cáo nhánh xanh không đồng nghĩa release-ready; hiện release HOLD.

## Wave 3 — fan-out đang thực hiện

- Shinn đã yêu cầu tiếp tục tới hoàn thành, verify đầy đủ và merge main. Quyền merge đã có; quality gate không thay đổi.
- Artifact wave 2 đã tích hợp: `f7b7ed3`. Ba worktree worker cùng baseline này. TechLead đã chạy acceptance 58/60 pass; còn 2 query hierarchy.
- Assignment đang có: BE `2f220b2c-1ce6-4ff0-9a58-e6f987162965` (scope rỗng, đủ sheet, nối hierarchy); FE `0e561861-b988-4d84-989d-9f732f249fda` (parser phi-ngôn-ngữ, migration/rollback bản sao); QA `5d76b961-a0e5-4e36-8852-183126ee3164` (acceptance xuyên luồng, review). Không giao trùng, không sửa file đang được worker sở hữu.
- TechLead đã thêm `RouteTrace`, persistence không chứa query, route summary `/api/telemetry/routes`. Sử dụng bảng telemetry sẵn có với gate riêng `route_request`; loại gate này khỏi số call System One/calibration. Summary có p50/p95 end-to-end, TTFT, planner duration/calls/wasted theo executed action; số đo không có là null, request chưa hoàn tất không được tính percentile latency.
- Kiểm chứng TechLead: `pytest tests/rag/test_route_metrics.py -q --tb=short` 3 passed (3.09s); ruff trên các file metrics pass; mypy toàn myrag pass 55 files. RED trước implementation là thiếu module. Các số trong unit test là synthetic, không phải live benchmark.
- M5 CHƯA hoàn tất: chưa nối RouteTrace vào chat_engine (đợi BE bàn giao file); chưa có trace provider thật/TTFT/p50/p95 thực tế. Không gọi provider, không đọc secret, không chạm index/Vault thật. Không kết luận không có key.
- Fan-in tiếp: review/merge BE và FE, nối M5 vào stream và thêm test public seam; merge QA, chạy toàn bộ gates, giao artifact cuối cho QA kiểm độc lập; chỉ merge main khi các acceptance bắt buộc đủ evidence. Live/dataset thực tế thiếu phải ghi rõ blocker, không dùng unit metrics thay benchmark.

## Final fan-in — 2026-11-29

- TechLead đã tích hợp BE `b750ae9` / report `58b70c1` và FE `1517993` / report `7c007c5`. Artifact source cố định: `80777e6ac41051a5cb90ab8a8ed2a851ac27e8e1`.
- BE sửa lỗi literal SQL mang tên bảng khác làm gắn nhầm file: identity evidence lấy từ bảng được DuckDB parser xác nhận, không tìm chuỗi trong SQL. FE thay toàn bộ custom regex mới trong ownership bằng structural character parser; giữ regression đa ngôn ngữ, malformed, hierarchy.
- TechLead trực tiếp chạy trên artifact đó: **196 passed**, 1 warning, **89.03s**; ruff PASS; format **109 files** PASS; mypy **55 source files** PASS. Frontend lint PASS, **4 Node tests PASS**, default production build Turbopack PASS (gồm TypeScript). Các lượt Python đầu bị lỗi đường dẫn command và không chạy; số kết quả trên thuộc lượt chạy lại bằng executable tuyệt đối thành công.
- M5 public-chat instrumentation đã nối ở `cca3ac4`; kiểm deterministic không phải live benchmark. Kiểm tra duy nhất sự tồn tại tên biến provider trong shell cho thấy cả ba chưa được export. Không đọc `.env`, giá trị secret hoặc xác nhận thiếu credential ở nơi khác. Chưa gọi provider thật.
- Default `data/vault` không tồn tại tại gốc; không kết luận về Vault custom chưa được kiểm. BT2026 differential thực tế chưa có evidence, tiếp tục giữ pha A; rehearsal schema cũ → mới và rollback dùng bản sao temp đã có regression.
- **Gate mở:** QA độc lập artifact cuối, browser E2E/Inspector, p50/p95 provider thật, differential BT2026 nếu mẫu được cung cấp. Payload citation đã có count/bytes telemetry nhưng chưa có profile tải provider thật. Không thay đổi router theo suy đoán.
- **Release HOLD, chưa merge main.** Shinn đã cho phép merge khi nghiệm thu đủ; không cần xin lại quyền Git. Không có remote, không tự tạo remote/push. Không re-index thật hoặc chạm Vault để làm xanh gate.

## Final QA fan-in — kiểm lại trên bản tích hợp

- Đã merge toàn bộ nhánh QA bằng merge commit `08b6377726ed6ab6bbb3884c81265b75e252a31b`, gồm HTTP telemetry, harness browser cô lập và regression public-chat SQL literal initial/repair. Không còn thiếu lịch sử QA `cd5a849` → `d600a69` → `daaca99` → `9908b3b` → `3efe035`.
- TechLead kiểm `git diff --name-only 80777e6 HEAD -- myrag frontend`: rỗng. Source/frontend byte giữ nguyên so với artifact QA đã nghiệm thu; chỉ thêm tests/harness/reports.
- TechLead trực tiếp chạy trên `08b6377`: **203 passed**, 1 warning, **87.66s**, exit 0. Ruff PASS; format **114 files** PASS; mypy **55 source files** PASS. Frontend lint PASS, **4/4 Node tests PASS**, default `npm run build` Turbopack/TypeScript PASS. Lượt static đầu không chạy vì lỗi escape đường dẫn; lượt chạy lại executable tuyệt đối đã thành công.
- QA báo independent acceptance **77 PASS**, browser Inspector/partial/legacy/reload/error/keyboard PASS trong phạm vi desktop/dev/excerpt. TechLead đã đọc báo cáo `reports/qa-final-5dae6ad.md`; không nhận browser đó thành lượt tự chạy. Production-build browser, PDF canvas và mobile/full focus audit chưa được xác minh.
- Kiểm hiện diện biến trong process (không đọc/in giá trị): cả `LLM_API_KEY`, `DECISION_MODEL_API_KEY`, `EMBEDDING_MODEL_API_KEY` chưa export. Không suy ra credential không tồn tại ở nơi khác. Không đọc `.env` hoặc tự khởi tạo settings mặc định để tìm key/path. Default `data/vault` vẫn không tồn tại; BT2026 custom path chưa được cung cấp/xác minh.
- **Chưa merge main.** Main vẫn ở `47cfe5c`. M5 live p50/p95/TTFT và M6 differential BT2026 chưa đủ evidence; giữ sequential routing và pha A. Synthetic tests không thay hai gate này. Không re-index DB thật.
- Bước tiếp theo: BE chuẩn bị runner benchmark opt-in, foreground, dùng actual adapters/RAG với DB/Vault tạm, cấu hình từng role độc lập chỉ từ môi trường export; không đọc `.env`, không tự gọi provider trong nhiệm vụ chuẩn bị. Runner phải báo missing prerequisites an toàn, có sample count theo route, trace thật, p50/p95/TTFT và payload count/bytes, không log nội dung hoặc secret; đo chi phí chỉ khi provider trả usage/price, nếu thiếu giữ unavailable. Thêm deterministic tests cho runner, không ghi fake metrics thành live. TechLead giữ quyết định chạy live, xử lý đầu vào còn thiếu và merge main sau khi gate đạt.

## Runner M5 fan-in và phát hiện fixture thực tế

- Đã fast-forward integration tới `f121cff021b4cf5d05cd4513617b948d9e90b1f1`, gồm runner opt-in và 6 regression mới. TechLead tự chạy dry-run: exit 0, `network_calls=0`; full backend **209 passed**, 1 warning, **71.13s**, exit 0. Ruff PASS, format **117 files** PASS, mypy **55 source files** PASS. `git diff --name-only 08b6377 HEAD -- myrag frontend` rỗng; không đổi source ứng dụng/frontend đã nghiệm thu.
- Chỉ kiểm sự hiện diện, không đọc/in giá trị: cả 10 biến bắt buộc của runner chưa được export trong process này. Chưa chạy `--live`; không đọc `.env`, không suy ra credential không có ở nơi khác. M5 vẫn OPEN; usage/cost unavailable, percentile từ fixture không đại diện production.
- Khám phá bounded tại `.agents/data` tìm thấy workbook `BIEU THUE XNK 2026.04.05 up.xlsx`. Đây là ứng viên cho differential thực tế; chưa mở nội dung hoặc xác nhận chính là mẫu BT2026 theo spec. Nhận định cũ chỉ về `data/vault` mặc định không tồn tại, không chứng minh không có workbook mẫu trong repo.
- FE tiếp nhận kiểm tra ứng viên này read-only, so sánh pha A/B trên bản sao temp và xác minh bytes nguồn không đổi. Không sửa dữ liệu thật hoặc loại pha A khi chưa có bằng chứng parity. Không in/commit nội dung workbook; chỉ ghi hash, số sheet/dòng/case và mismatch location tối thiểu.
- Chưa merge main. Cần differential mẫu thực tế, nghiệm thu runner độc lập và live M5 khi có cấu hình an toàn. Không có automation/monitor đang bật trên TechLead.

## BT2026 fan-in — đóng differential, còn M5 live

- Đã fast-forward integration từ `120f879` tới `6f54b800055e1ccadeac32d6cc947a3617861bc3`, gồm regression `3ba866b` và báo cáo FE. `git diff --name-only 120f879 HEAD -- myrag frontend` rỗng: không đổi source/frontend đã được QA nghiệm thu.
- TechLead tự chạy full suite trên artifact này: **210 passed**, 1 warning, **71.52s**, exit 0. Ruff PASS; format **117 files** PASS; mypy **55 source files** PASS. Không chạy lại frontend vì không thay đổi frontend/source ứng dụng; giữ bằng chứng build/lint trước, không nhận là lượt chạy mới.
- Đã đọc báo cáo differential FE: workbook có sheet BT2026, 38 sheets / 417,485 rows; **0 mismatch** pha A/B, **1,226** đối chiếu trực tiếp DuckDB / **0 mismatch**, không pointer error hoặc note leak. Đây là bằng chứng FE thực hiện, không phải TechLead tự chạy lại toàn bộ differential. TechLead xác minh trực tiếp file nguồn **34,981,208 bytes**, SHA-256 `58b22987b2587a90e9cf277e54dade9702fad58fe4f98809f8cbea4b507d9517`, khớp báo cáo; regression mới xanh trong full suite.
- Differential M6 trên mẫu thực tế đã có evidence. Giữ pha A vì không tự re-index DB thật; diễn tập upgrade/rollback temp đã xanh, rollout index thật không được thực hiện và không phải điều kiện để thay đổi dữ liệu người dùng trong nhiệm vụ này.
- **M5 vẫn OPEN:** kiểm hiện diện 10 biến bắt buộc của runner trong process đều False; không đọc `.env` hay giá trị secret, không suy ra credential vắng ở nơi khác. Chưa live provider, usage/cost unavailable; không dùng thời gian extract/DuckDB hoặc fixture fake thay p50/p95/TTFT thật.
- QA tiếp nhận nghiệm thu độc lập runner (dry-run, missing-config, actual adapter wiring, aggregation, failure handling, không rò secret) và tính tái lập evidence differential. Chỉ sửa tests/harness/report thuộc ownership; không gọi provider hoặc sửa source đang tích hợp. Sau lượt này, nếu chỉ thiếu cấu hình/chi phí live thì báo đúng blocker cần người dùng, không tiếp tục vòng kiểm giả lập để trì hoãn.
- **Release HOLD, chưa merge main.** Không thay đổi quality gate, không tự tạo remote/push, không sửa Vault/index thật.

## M5 audit fan-in — Planner duration và cấu hình live

- Đã fast-forward integration tới QA `2992d07`, gồm `3f3f5b9`: 5 acceptance runner/audit cases và harness differential tái lập. Đã đọc finding QA: trace giữ planner duration nhưng runner không xuất duration trước khi dọn DB tạm.
- TechLead thêm regression `test_summary_preserves_planner_duration_without_inventing_missing_samples`: RED `KeyError: planner_latency_samples`, rồi sửa runner xuất số mẫu, p50/p95 Planner theo executed route. Chỉ completed tham gia percentile; missing giữ null, failed không nhập percentile thành công. Không đổi instrumentation hoặc source/frontend ứng dụng.
- TechLead trực tiếp chạy full backend sau sửa: **216 passed**, 1 warning, **71.82s**, exit 0; ruff PASS; format **119 files** PASS; mypy **55 source files** PASS. QA differential 720 mẫu trên 38 sheet / 417,485 dòng có 0 mismatch, hash nguồn không đổi; đây là lượt QA, không nhận là lượt TechLead.
- Shinn xác nhận `.agents/data` là mẫu test; Vault thật `D:/MyRAG_Vault`. TechLead xác minh thư mục Vault tồn tại nhưng không đọc nội dung. Shinn đã cho phép re-index khi cần và credit 3 model có kiểm soát. Không cần re-index thật để đóng M5 nên chưa thay đổi index/Vault thật.
- Kiểm hiện diện cấu hình runner, không in giá trị: **0/10** tại từng scope Process/User/Machine. Không đọc `.env`, secret store không liên quan hoặc suy ra không có credential ở nơi khác. Live chưa chạy. Bước bị chặn là cấp cấu hình 3 role qua kênh an toàn, không phải xin lại quyền credit.
- Giữ release HOLD và chưa merge main. Pilot dự kiến tối đa 1 ingest fixture tạm + 4 câu (`--repeats 1`), không tự mở rộng mẫu; chưa có hard cap USD hay định giá, usage/cost vẫn unavailable. Không xem giới hạn lượt là giới hạn USD. Cần quota provider hoặc đủ thông tin giá/budget trước khi mở rộng. Không có automation/monitor của TechLead đang bật.

## Live M5 pilot — cấu hình đã được bổ sung

- Cấu hình an toàn đã có đủ chín trường provider; chiều embedding dùng mặc định schema dự án `1024`. Không đọc `.env`, không in/copy/commit secret. Blocker cấp cấu hình cũ đã được giải quyết; không tiếp tục báo thiếu key.
- TechLead đã chạy actual adapters/public RAG trên source `159eda2`, một ingest workbook tổng hợp trong temp và bốn câu hỏi. Wrapper foreground giới hạn 180 giây, tối đa 30 HTTP send attempts; không phải hard cap USD. Lượt chạy hoàn tất **4/4**, **4 traces**, **0 missing/failure**, **17 HTTP 200**, **29.18 giây**. Không mở rộng paid samples.
- Evidence: `reports/m5-live-pilot.json` và `reports/m5-live-pilot.md`. Direct **n=2**, p50/p95 total **2931.57/3018.72 ms**, TTFT **2852.36/2906.18 ms**. Tabular SQL **n=2**, p50/p95 total **9587.22/10740.20 ms**, TTFT **7383.45/8028.31 ms**, Planner **1705.12/1970.06 ms**, 2 Planner calls / 0 wasted. Citation count/payload bytes retrieve **3/1829**.
- Đây là provider thật trên dữ liệu tổng hợp, không phải production workload. Mẫu nhỏ; `clarify` và các route retrieval khác chưa xuất hiện, usage/cost vẫn unavailable. Không suy diễn traffic mix, SLA, chi phí hoặc semantic answer correctness. Không có cơ sở đổi sequential router/ngưỡng.
- TechLead chạy lại trên cùng source: **216 passed**, 1 warning, **84.27s**, exit 0; Ruff PASS; mypy **55 files** PASS. Source/frontend không đổi. Không chạm Vault/index thật hoặc re-index.
- Chuyển QA kiểm bằng chứng live và bản sửa Planner duration để kết luận gate theo measurement-only scope gốc; phải nêu rõ unobserved clarify và cost unavailable, không âm thầm hạ gate. Tại checkpoint này chưa merge main; kết luận cuối được cập nhật bên dưới.

## Quyết định bàn giao cuối — 2026-11-29

- Đã fast-forward tích hợp báo cáo QA `16b43b2c0a7b4dcc64da0dba3e6fa015ae0cccd4`. Diff `159eda2..16b43b2 -- myrag frontend scripts tests` rỗng. Các báo cáo wave cũ có finding đỏ là lịch sử; không mở lại issue đã có regression/kiểm độc lập trên artifact sau.
- TechLead trực tiếp kiểm cuối artifact `16b43b2`: **216 passed**, 1 warning, **78.46s**, exit 0; Ruff PASS; format **119 files** PASS; mypy **55 source files** PASS. Frontend lint PASS, **4/4 Node tests** PASS, default production build/TypeScript và 5 static pages PASS, tất cả exit 0. Không có source change sau lượt live.
- QA cuối: **21 kiểm thử hẹp PASS**, JSON/count audit PASS; Planner duration finding đã đóng. Đã đọc báo cáo `.agents/docs/reports/qa-m5-live-final-48bdf92.md` và đối chiếu spec gốc. M5 yêu cầu đo route thật, không quy định cỡ mẫu tối thiểu. Pilot có p50/p95 cho hai route đã thực thi; instrumentation ba action đã có deterministic evidence.
- **Quyết định TechLead: chấp thuận merge local main cho hardening và measurement-only, READY WITH RISKS.** Không diễn giải thành hoàn tất mọi phép đo live: clarify/retrieval khác chưa quan sát, n=2 không đại diện production p95, usage/cost unavailable, không thể tái tính percentile độc lập từ raw request trace đã dọn. Giới hạn này tiếp tục OPEN cho kết luận tối ưu router/SLA/chi phí, không phải bằng chứng code defect. Không đổi acceptance hoặc ghi PASS giả cho route thiếu mẫu.
- M0–M4 và M6 trong phạm vi nghiệm thu đã có evidence; M5 pilot đo thật được chấp nhận có giới hạn nêu trên. Giữ sequential router và fallback pha A. Các tối ưu gated không được kích hoạt. Không re-index Vault thật, không mở rộng paid run, không đọc secret hoặc gọi provider trong lượt bàn giao cuối.
- Browser desktop/dev/excerpt giữ evidence QA trước đó, không nhận thành lượt TechLead chạy mới. Production-build browser, PDF canvas và full mobile/focus audit chưa kiểm; merge không phải chứng nhận deployment/production readiness.
- `main` cũ là `47cfe5c88dd802ba239520c1c2cdc6db2ea40413`; merge không squash để giữ lineage và khả năng revert merge commit. Không rollback DB thật vì không thay đổi DB/Vault thật. Nếu triển khai re-index sau, bắt buộc backup SQLite/DuckDB và áp dụng rehearsal đã kiểm.
- Bàn giao Git: commit trạng thái trên nhánh tích hợp, merge sang main, xác minh ancestry/content/tree sạch sau merge. Không có remote nên không tạo PR/push hoặc tự thêm remote. Automation TechLead đã kiểm: không có; không cần dừng monitor. Shinn đã ủy quyền merge, không xin lại quyền.
- Nguồn bằng chứng hiện tại: `progress.md`, `reports/qa-m5-live-final-48bdf92.md`, `reports/m5-live-pilot.{md,json}`, `reports/qa-runner-differential-0fde4ad.md` và `reports/qa-final-5dae6ad.md`; các báo cáo QA ghi đầy đủ phạm vi differential và browser. Git là bằng chứng thực tế của thao tác merge.
