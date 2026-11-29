# Báo cáo QA: Claude hardening — wave Q, red baseline

**NOT READY cho nghiệm thu hardening.** Baseline cũ vẫn 54/54 xanh, nhưng acceptance mới có **25 FAIL / 9 PASS** trên 34 trường hợp. Đây là bằng chứng trước sửa, không phải kết quả của nhánh X/Y hoặc bản tích hợp.

## 1. Phạm vi và môi trường

- **Ngày:** 29/11/2026, giờ Việt Nam.
- **Build/commit/version:** source baseline `47cfe5c`; worktree khởi điểm `8889e9e` chỉ thêm tài liệu contract; acceptance commit `c8f36f38ddfe37f5899b0c1226b3892c02403b47`.
- **Nhánh:** `test/claude-hardening-acceptance`.
- **Worktree:** `D:/Learning_Programing/my-project/MyRAG-worktrees/claude-qa`.
- **Environment:** Windows 11, Python 3.12.10; pytest 9.2.0; DuckDB 2.0.1; python-calamine 0.9.1; FastAPI 0.165.0.
- **Python:** `D:/Learning_Programing/my-project/MyRAG/.venv/Scripts/python.exe`, chạy từ cwd worktree QA.
- **Service:** SQLite/sqlite-vec và DuckDB thật trong `tmp_path`; workbook OOXML thật; VaultSync/extract thật. Fake chỉ ở external AI adapter. Không gọi provider thật, không đọc `.env`, không sửa Vault/index thật, không chạy re-index thật.
- **Ngoài phạm vi wave:** source/test sẵn có của X/Y; frontend live/E2E; artifact tích hợp; migration thật; benchmark live. Không có remote nên không push/PR/merge.
- **Nguồn requirement:** `.agents/docs/claude-discuss.md`, `discuss4.md` ở repo gốc; `technical-delivery-claude-plan.md` và ADR-09 ở worktree QA.
- **Khám phá:** CBM gốc tìm được `TabularQueryEngine.query`, `QueryPlanner.plan`, `AnswerVerifier.verify`; trace inbound cho query: `UnifiedChatRAG.stream_answer` -> `TabularQueryEngine.query`, eval runner -> stream_answer. Đây là graph repo gốc, không giả định index worktree mới. Source/test chính xác của worktree QA đã đọc trực tiếp; `.agents` ngoài coverage graph. Generation/coverage gốc theo brief TechLead, không tự tuyên bố đã re-index.

## 2. Đánh giá rủi ro

| Khu vực | Risk | Lý do | Priority |
|---|---|---|---|
| Sheet identity/scope | Critical | Có thể trả đúng kiểu giá trị nhưng sai workbook, phụ thuộc thứ tự catalog | P0 |
| Citation identity/range | High | Range ngoài evidence vẫn được chấp nhận; citation rút gọn bị bỏ qua | P0 |
| Verification coverage | High | Nhãn verified dù 4/20 citation hoặc phần answer chưa được model thấy | P0 |
| Excel hierarchy | High | Note thành cha, mất root sâu, mất context khi >5 kết quả | P1 |
| Backup/rollback | High | Phải giữ cặp SQLite/DuckDB đồng nhất trước re-index thật | P1 |
| Telemetry quyết định router | Medium | Fake duration không thay thế được p50/p95 live/cost | P1 |

## 3. Truy vết Requirement-to-Test: M0–M6

Đường dẫn test bên dưới tương đối worktree QA. PASS/FAIL là kết quả **observed baseline**. Các điều kiện sau tích hợp vẫn OPEN, không đổi FAIL thành xfail.

| Mốc/Requirement | Scenario/Test | Type | Result | Evidence |
|---|---|---|---|---|
| M0: baseline cũ xanh | `pytest tests/ -q` trước thêm test | Regression | PASS | 54 passed, 1 warning, 59.56s; exit 0 |
| M0: static | `ruff check myrag tests`; `mypy myrag` | Static | PASS | final: All checks passed; 50 source files; exit 0 |
| M1a H2: hai workbook cùng Data | `test_sheet_identity.py::test_h2_two_workbooks_keep_distinct_tables_rows_and_values` ×2 thứ tự | Ingest/DB integration | PASS | 2 table khác nhau; A row2=11, B row2=97, metadata file/sheet đúng |
| M1a/b H1: đúng workbook kể cả đảo catalog | `test_h1_planner_target_file_drives_correct_same_name_sheet` ×2 title ×2 thứ tự | RAG integration | FAIL 2 / PASS 2 | forward hỏi A ra B; reversed hỏi B ra A; đối chứng ngược lại xanh |
| M1b: ID lạ/tên cũ mơ hồ hỏi lại | `test_invalid_or_ambiguous_sheet_does_not_execute_broad_sql` ×2 thứ tự ×2 target | RAG integration | FAIL 4 | SQL vẫn nhận catalog rộng hoặc sheet bị chọn theo thứ tự |
| M1b: scope giao rỗng không mở rộng | `test_empty_planner_user_scope_intersection_never_returns_other_workbook` ×2 | RAG integration | FAIL 2 | planner chọn A, user scope chỉ B: vẫn trả citation B |
| M1b: sheet61 không khuất | `test_sheet_61_is_available_to_planning_without_silent_truncation` | Planner contract | FAIL | model boundary không thấy Sheet_61; plan.target_sheets=[] |
| M2: Trang5, 1 PDF | `test_short_page_resolves_only_with_single_pdf` | Verifier contract | FAIL | actual cited=0/matched=0; expected 1/1 |
| M2: Trang5, 2 PDF | `test_short_page_with_two_pdfs_is_not_silently_ignored_or_assigned` | Verifier contract | FAIL | actual cited=0, không có cảnh báo ambiguous |
| M2: Trang50 !=5; range toàn phần | `test_unsupported_pages_and_partial_ranges_are_invalid` ×3 | Verifier contract | PASS 1 / FAIL 2 | 50 invalid đúng; 5-99 và 5-999999999 vẫn matched=1 |
| M2: range hợp lệ không bị reject hết | `test_fully_supported_page_interval_is_accepted` | Verifier contract | PASS | evidence trang5+6 chấp nhận range5-6 |
| M2: mọi range resolve là subset | `test_every_accepted_page_interval_is_subset_of_turn_evidence` ×3 tập evidence | Bounded exhaustive property | FAIL 3 | nhãn4-5 pass trên evidence chỉ5; vòng start4..8/end..9, không bung huge range |
| M3: context qua30 siblings và >5 kết quả | `test_hierarchy.py::test_query_hierarchy_survives_thirty_siblings_and_result_size` ×1/6 rows | Ingest/SQL/RAG integration | FAIL 2 | row34 hoặc29 thiếu Warehouse/Mechanical/Gear ancestors |
| M4: >16 evidence, số sai cuối | `test_twenty_citations_with_wrong_final_number_never_fully_verified` | Verifier integration | FAIL | 20 citations, trang20=999 nhưng evidence=10; optimistic boundary -> verified |
| M4: answer>4000, số sai cuối | `test_answer_tail_after_4000_chars_cannot_get_full_verification` | Verifier integration | FAIL | tail999 bị cắt khỏi model state, report vẫn verified |
| M4: excerpt cắt không tính full | `test_truncated_evidence_excerpt_is_not_counted_fully_checked` | Verifier integration | FAIL | excerpt dài, report vẫn verified |
| M4: coverage đầy đủ có schema đúng | `test_fully_checked_short_answer_has_complete_coverage` | Serialization contract | FAIL | coverage=None, expected 1/1 và đầy đủ answer chars |
| M5: Chốt1 có inference call | `test_operational_safety.py::test_chot1_is_an_actual_adapter_call_not_a_zero_inference_gate` | Adapter boundary contract | PASS | ask count=1, retrieve; không suy ra giá tiền/thời gian thật |
| M5: TTFT, route executed, calls/wasted, p50/p95 | Chưa có artifact tích hợp/live safe environment | Live/instrumentation | OPEN | chưa đo; không dùng fake score làm live evidence |
| M6: note/orphan | `test_ingest_note_does_not_become_parent_of_orphan` | Extract contract | FAIL | parent_context='Maintenance note only' |
| M6: 3 cấp, root4 cột, ngoài thuế | `test_ingest_three_depths_excludes_note_and_uses_all_structural_ancestors` | Extract contract | FAIL | note giữ trong parent, root Warehouse bị bỏ |
| M6: direct parent_row_index | `test_ingest_parent_row_index_identifies_direct_parent` | Extract contract | FAIL | actual None, expected row3; contract mới chưa triển khai baseline |
| M6: backup/rebuild/rollback bản sao | `test_backup_rebuild_and_rollback_on_copied_temp_index` ×2 | DB operations integration | PASS 2 | SQLite backup API + copy DuckDB đã đóng kết nối; rebuild trên copied Vault; restore pair vào destination mới; semantic rows bằng nhau, bytes Vault giữ nguyên |
| M6: phaseA/B differential BT2026, migration/re-index thật | Chưa chạy trên mẫu thật | Live/data migration | OPEN | synthetic mới chứng minh fixture safety, không chứng minh BT2026 hoặc migrate old->new |

## 4. Test Scenario

### Happy Path
- [x] Hai workbook/Data giữ 2 bảng và đúng row/value sau ingest thật.
- [x] Range PDF5-6 được chấp nhận khi evidence5+6 có đủ.
- [ ] Planner target luôn trả đúng workbook cả hai thứ tự — FAIL 2/4.
- [ ] Short citation1 PDF được ghi nhận — FAIL.

### Validation và Boundary Case
- [x] Trang50 không khớp5.
- [ ] Unknown alias/ambiguous legacy name không chạy SQL — FAIL.
- [ ] Sheet61 còn khả dụng — FAIL.
- [ ] Huge range và partial range bị reject — FAIL.
- [ ] >16 citation, answer>4000, excerpt dài phải caution/partial — FAIL.

### Authorization và Security
- [x] Fixture độc lập; kiểm bytes Vault sau test; không đọc settings/secret.
- [ ] Giao planner/user scope rỗng không đổi sang workbook khác — FAIL. Đây là evidence-boundary, không phải khẳng định leak ngoài scope user.
- [ ] HTTP resolver không cấp quyền đọc file; persisted old/new coverage, Inspector — OPEN sau tích hợp.

### Failure và Recovery
- [x] Backup cặp SQLite/DuckDB, rebuild bản sao và restore kiểm semantic equality.
- [ ] Parent note/orphan,3depth/30 siblings,6-result context — FAIL.
- [ ] Migration/re-index/rollback phiên bản mới và differential BT2026 — OPEN.

## 5. Finding

### [CRITICAL] H1: workbook target bị bỏ khi nhiều workbook có sheet Data
- **Environment:** baseline47cfe5c, tmp SQLite/DuckDB, fake SQL boundary chọn từ catalog thực được đưa vào prompt.
- **Precondition:** A.xlsx/Data row2=11; B.xlsx/Data row2=97; cả hai ingested thật.
- **Các bước tái hiện:** chạy test H1; planner chọn A; thứ tự catalog A,B. Đảo catalog và hỏi B để kiểm đối xứng.
- **Expected:** citation file_id/title/sheet/row/content đúng workbook planner.
- **Actual:** forward chọn B cho A; reverse chọn A cho B. Cặp đối chứng xanh, loại giả thuyết fixture luôn hỏng.
- **Impact:** trả dữ liệu sai nguồn. Source đường đi: chat_engine truyền scoped_file_ids thay vì target intersection; tabular_query chọn dict khóa sheet_name nên bản cuối thắng.
- **Evidence:** `test_sheet_identity.py`, test H1 FAIL2/PASS2. H2 PASS2 chứng minh fixture này không hỏng ở tầng ingest/DuckDB.
- **Regression test đề xuất:** giữ 4 case H1; không đổi table naming/re-index vì H2 chưa tái hiện.

### [HIGH] Scope/target invalid bị fallback thành truy xuất rộng
- **Environment/precondition:** cùng fixture hai workbook; target S999 hoặc Data không target file; ca khác planner A nhưng scope chỉB.
- **Các bước tái hiện:** chạy 2 test invalid/ambiguous và empty intersection.
- **Expected:** hỏi lại/không SQL/không citation không được định danh đúng.
- **Actual:** cả4 invalid/ambiguous vẫn gọi SQL; cả2 empty intersection trảB.
- **Impact:** làm mất intent/scope giao; dữ liệu không thuộc target planner có thể được trình bày như đáp án.
- **Evidence:** 6 failure tại `test_sheet_identity.py`.
- **Regression test đề xuất:** giữ các ca với cả2 thứ tự, thêm valid alias khi adapter mới có contract cụ thể.

### [HIGH] Citation range ngoài evidence vẫn matched; short labels bị bỏ qua
- **Environment/precondition:** chỉ evidence manual.pdf trang5; hoặc thêm second.pdf trang5.
- **Các bước tái hiện:** gọi check_inline_citations với Trang5, range5-99/5-999999999, range4-5.
- **Expected:** short1PDF resolve,2PDF ambiguous; mọi khoảng phải nằm trọn evidence.
- **Actual:** short cited_count=0; range sai matched=1. Trang50 đối chứng invalid đúng.
- **Impact:** code-check không bảo đảm ràng buộc nguồn.
- **Evidence:** 7 FAIL/2 PASS citation-location cases; property hữu hạn3 tập evidence.
- **Regression test đề xuất:** test chung resolver/verifier/API/Inspector sau tích hợp; không chỉ nới regex.

### [HIGH] Verification vẫn xanh khi chưa kiểm toàn phần
- **Environment/precondition:** model boundary optimistic;20 citation; hoặc answer>4000; hoặc content>3600.
- **Các bước tái hiện:** chạy 4 test cuối `test_citation_coverage.py`.
- **Expected:** thiếu coverage phải caution; semantic citation tính chỉ khi excerpt được gửi đầy đủ; answer phải phủ hết trước verified.
- **Actual:**3 partial case trả verified; full short case không có coverage. Model fake cố ý optimistic để kiểm invariant bằng code, không đánh giá chất lượng model thật.
- **Impact:** nhãn toàn phần quá mức bằng chứng.
- **Evidence:**4FAIL. Số999 cuối đối nghịch evidence10; chưa khẳng định model thật sẽ bỏ sót.
- **Regression test đề xuất:** coverage serialized/SSE/persisted UI; tail errors không bao giờ full-green.

### [HIGH] Phân cấp nhận note làm root và mất cha sâu
- **Environment/precondition:** generic inventory/parts, không dùng quy tắc miền thuế; note sparse, root4cột,3depth,30siblings.
- **Các bước tái hiện:** chạy `pytest tests/acceptance/test_hierarchy.py -q`.
- **Expected:** note/orphan không cha giả; đủ Warehouse > Mechanical > Gear ngay cả6results; direct parent_row_index đúng.
- **Actual:** note vào context, root4cột bị bỏ, row34/29 query không có ancestors; parent_row_index chưa có.
- **Impact:** semantic context sai; M6 pointer là contract thiếu mới, phân biệt với defect cũ đã tái hiện.
- **Evidence:**5FAIL.
- **Regression test đề xuất:** giữ fixture này và differential A/B trên dữ liệu được duyệt; không nâng cửa sổ tùy ý.

## 6. Flaky hoặc Blocked Test

| Test/gate | Status | Symptom | Cause/Issue | Action/Owner |
|---|---|---|---|---|
| 25 red acceptance | Expected red, không skip/quarantine | Assertion sai behavior baseline, không import/error fixture | Source chưa tích hợp sửa | X/Y sửa, TechLead tích hợp, QA chạy lại |
| Live benchmark M5 | Blocked/OPEN | Chưa có p50/p95 thật | Chưa xác minh safe live config; không đọc key để đoán thiếu | TechLead cung cấp safe run context/cho phép chi phí trước live |
| Resolver HTTP/Inspector/SSE/persisted old/new/UI lint/build | OPEN | Chưa chạy wave này | Chờ artifact X/Y đã commit | QA rework sau merge |
| BT2026 differential + M6 migration thật | OPEN | Không có bằng chứng mới/cũ tương đương | Không đọc dữ liệu private/thật hay re-index thật trong wave Q | BE/TechLead chuẩn bị mẫu được duyệt và bản sao |
| Warnings | Không flaky được chứng minh | pytest-asyncio fixture loop unset; Starlette httpx deprecation | Dependency/config hiện có | TechLead tách maintenance; không sửa trong QA scope |

Không retry để che failure; không xfail/skip/quarantine. Các lần chạy acceptance trước định dạng khác nhau nhưng lỗi cùng cơ chế. Không công bố flaky rate/E2E stability từ điều này.

## 7. Tóm tắt Coverage và Regression

### Lệnh đã chạy (cwd worktree QA)

```powershell
$py = 'D:/Learning_Programing/my-project/MyRAG/.venv/Scripts/python.exe'
& $py -m pytest tests/ -q
# Trước thêm tests: 54 passed,1 warning,59.56s; exit0
& $py -m ruff check myrag tests
# All checks passed; final exit0
& $py -m mypy myrag
# Success: no issues found in50sourcefiles; final exit0
& $py -m pytest tests/ -q --tb=no --junitxml=tests/acceptance/baseline-results.xml
# Final: 25failed,63passed,1warning in95.63s; exit1
```

- Final total88 =54existing +34acceptance. Existing54 vẫn pass. Acceptance34 gồm25FAIL/9PASS.
- Breakdown: citation13(11FAIL/2PASS); hierarchy5(5FAIL); operations3(3PASS); sheet13(9FAIL/4PASS).
- JUnit đã dùng kiểm đếm theo suite; file sinh tạm chứa đường dẫn máy đã xóa, không commit. Evidence failure ngắn và command reproducible được giữ ở báo cáo này. Không thêm raw application/private output.
- **Coverage:** behavioral matrix trên; không chạy line/branch coverage, không tuyên bố đạt80%.
- **Regression suite:**54/54xanh, nhưng không chứng minh5trade-off đã sửa.
- **E2E stability:** chưa chạy.
- **Artifact:**5file Python dưới `tests/acceptance/`, báo cáo này. Source/oldtests/frontend so với47cfe5c: `git diff --exit-code 47cfe5c -- myrag frontend tests/ai tests/api tests/db tests/eval tests/ingest tests/rag tests/utils tests/fakes.py` exit0.
- Rà soát diff staged/check sạch; chỉ ownership QA. Không sửa hoặc xóa test có sẵn.

### Kiểm kê eval/live an toàn

- `myrag/eval/golden_eval_100.json`:100cases,4groups×25; `tests/eval/test_golden_eval_harness.py` trong54regression đã PASS, bao gồm chạy100offlinecases.
- `myrag/eval/harness.py::run_golden_eval(mode='offline')`:tempVault/tempDB/fakeadapters; có thể chạy an toàn, nhưng không là livebenchmark.
- `mode='live'` tạo default container, initialize store và gửi câu hỏi qua provider thật; không chạy trong waveQ. Chưa xác minh isolation/cost/readiness nên không kết luận thiếu key, cũng không báo livepass.
- Chốt1 thật sự gọi adapter được chứng minh bằng fake boundary count=1 và đọc code; chưa đo paidcall/latency thật, chưa đặt ngưỡng đổi router.

## 8. Kết luận Release

**NOT READY**

- **Blocking issue:**25acceptance đỏ trên baseline; chưa có verify integrated X+Y+Q. H1/range/coverage/hierarchy có bằng chứng tái hiện độc lập.
- **Accepted risk:**không có rủi ro nào được QA tự chấp nhận cho release. H2 hạ ưu tiên theo kế hoạch: không tái hiện trên2workbook fixture ở cả2thứtự; không suy rộng thành bảo đảm không va chạm cho mọi tên/đườngdẫn.
- **Giới hạn evidence:**thiếu liveM5/p50/p95,fullM6migration/differentialBT2026,HTTPresolver/UI/persistenceE2E. Backup/rebuild synthetic không là migrationold->new.

## 9. Follow-up Action

- [ ] Tích hợp X rồiY rồi acceptance commitQ — Owner:TechLead — Due:trước nghiệm thu.
- [ ] Chạy acceptance34 + regression54 + ruff/mypy + frontendlint/build trên cùng artifact; kiểm alias/resolver API/persistence/Inspector — Owner:QA — Due:khi được giao verify integrated artifact.
- [ ] Lấy trace thật theo route + TTFT/plannerduration/count/wasted; chốt threshold sau số đo — Owner:BE/TechLead — Due:trước đổi router.
- [ ] Differential A/B trên mẫu BT2026 được duyệt; backup/migrate/re-index/rollback bản sao phiên bản mới — Owner:BE/QA — Due:trước re-index thật.

**Handoff:**chỉ cherry-pick commit testQ sauX/Y; red hiện tại có chủ đích nhưng assertions phải được giữ. Không đọc/sửa nhánhX/Y đang chạy. Báo cáo này chốt observed baseline; mọi sửa source mới vẫn unverified cho tới rework QA.
