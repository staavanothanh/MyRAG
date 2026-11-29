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

**Handoff wave Q:**chỉ cherry-pick commit testQ sauX/Y; red hiện tại có chủ đích nhưng assertions phải được giữ. Không đọc/sửa nhánhX/Y đang chạy. Phần trên là lịch sử baseline; kết quả artifact tích hợp ghi riêng bên dưới.

---

# Báo cáo QA: Claude hardening — wave 2, artifact bc25019

**NOT READY.** Source tích hợp cố định còn 13 acceptance cũ đỏ; 26 ca mới bổ sung phát hiện thêm 17 failure. Full suite sau thay đổi QA: **30 failed / 102 passed**, không skip/xfail/quarantine. Đây không phải kết quả nhánh X/Y đang sửa wave 2.

## 1. Phạm vi và môi trường

- Ngày: 29/11/2026, giờ Việt Nam. Cwd/branch: worktree QA `D:/Learning_Programing/my-project/MyRAG-worktrees/claude-qa`, `test/claude-hardening-acceptance`.
- Source được verify: `bc250191071775315777bcb6a64aa3bd1de2d4f4`. Diff review: `git diff 47cfe5c...bc25019`. Các commit QA mới chỉ thêm acceptance và sửa synchronization test đã được mở ownership; không sửa source/frontend/test khác.
- Kế hoạch wave 2 đọc tại repo gốc `.agents/docs/technical-delivery-claude-plan.md`; requirement `claude-discuss.md`, ADR-09. Không merge docs hoặc đọc code X/Y chưa commit.
- Python dùng venv repo gốc, `PYTHONPATH` trỏ worktree QA. SQLite/DuckDB và workbook thật nhưng chỉ trong temp; AI fake ở adapter boundary. Resolver chạy FastAPI router thật bằng TestClient; full-doc đi qua POST stream, SSE, GET messages và SQLite thật trong temp.
- Không đọc `.env`, không gọi provider thật/tốn phí, không sửa Vault/index thật, không re-index thật. Không push/merge/main.
- CBM gốc generation/coverage theo brief TechLead; worktree chưa index. Source chính xác của worktree được đọc trực tiếp để kiểm nhận định; graph gốc không được coi là code wave 2 mới.
- Ngoài phạm vi: frontend browser/Inspector E2E, live metrics/cost, private BT2026, migration/re-index thật, nghiệm thu artifact sau fan-in wave 2.

## 2. Đánh giá rủi ro

| Khu vực | Risk | Lý do | Priority |
|---|---|---|---|
| SQL target binding | Critical | Read-only vẫn đọc B dù chỉ được target A; evidence gắn nhầm A | P0 |
| Sheet identity/scope | High | Nguồn hợp lệ bị từ chối, ID lạ/giao rỗng vẫn truy xuất rộng | P0 |
| Full-doc coverage | High | 20 evidence dùng cho synthesis nhưng denominator chỉ 16 | P0 |
| Resolver input | High | Payload sai kiểu gây 500; bool/float được resolve | P1 |
| Excel hierarchy | High | Note làm cha, mất ancestor và chưa có pointer | P1 |
| Standards ADR-05 | High | Parser mới dùng regex phụ thuộc tiếng Việt/Anh trái hard rule | P1 |

## 3. Truy vết Requirement-to-Test: M0–M6

| Requirement | Scenario/Test | Type | Result | Evidence |
|---|---|---|---|---|
| M0 regression/static | Full pytest; ruff; mypy | Regression/static | FAIL suite; PASS static | 30 FAIL/102 PASS, 232.29s; ruff exit0; mypy 52 files exit0 |
| M1 H1 đúng workbook | `test_sheet_identity.py` H1 4 case | RAG/DB | FAIL 4 | Hai target × hai thứ tự đều thiếu evidence; khác baseline trả nhầm nguồn |
| M1 unknown/ambiguous/scope | cùng file: unknown×2; ambiguous×2; empty×2 | Integration | FAIL 4 / PASS 2 | Unknown còn gọi SQL; empty vẫn trả B; ambiguous không thực thi rộng |
| M1 H2 và sheet61 | H2×2, sheet61 | Ingest/DB/planner | PASS 3 | Không tái hiện collision; sheet61 không còn bị cắt im lặng |
| M1 SQL binding | `test_sql_scope.py` | Ingest/DuckDB/RAG | FAIL 8 / PASS 2 | Direct/CTE/join/subquery ×2 catalog: B=97 trong scope A=11; scoped SQL đúng vẫn A row2=11 |
| M2 citation vị trí/range | `test_citation_coverage.py`, 9 location/property cases | Contract | PASS 9 | 1PDF/2PDF,50!=5,range hợp lệ/sai/huge, subset property |
| M2 resolver validation | `test_resolver_api_validation.py` | HTTP API | FAIL 8 / PASS 4 | 6 malformed location ->500; bool/float ->resolved; container invalid4xx×3, valid200×1 |
| M3/M6 hierarchy | `test_hierarchy.py` | Ingest/DB/RAG | FAIL 5 | Note/orphan,3depth,30siblings,1/6rows,pointer |
| M4 verifier budget | `test_citation_coverage.py`,4 coverage cases | Contract | PASS 4 | >16,>4000,excerpt cut không xanh toàn phần; complete schema đúng |
| M4 full-doc denominator | `test_full_doc_stream_coverage.py` | HTTP/SSE/SQLite | FAIL 1 / PASS 3 | 20markers trong synthesis, SSE/persisted total=16; control1 và legacy/partial persistence xanh |
| M5 live | Không chạy provider thật | Live | OPEN | Instrumentation/p50/p95/TTFT/calls/wasted chưa nghiệm thu |
| M6 bản sao | `test_operational_safety.py` | Temp operations | PASS 3 | Chốt1 adapter call và backup/rebuild/restore×2; không phải migration old->new hoặc BT2026 differential |
| Sync-job stability | `tests/ingest/test_sync_jobs.py` | Async/API | PASS 4 | Barrier có timeout; progress,single-flight,persistence giữ nguyên; target lặp5/5 xanh |

Acceptance tổng: 60 cases =34 cũ +26 mới, 30 FAIL/30 PASS. Phần còn lại 72/72 xanh trong full run; đây là tập test hiện có trên artifact tích hợp, không chỉ 54 test baseline ban đầu.

## 4. Test Scenario

### Happy Path
- [x] SQL đúng target trả A.xlsx/Data/row2/value11 ở cả hai thứ tự catalog.
- [x] Citation một PDF, interval đủ, page50 khác5 và property subset đều xanh.
- [x] HTTP resolver valid trả200/resolved; full-doc một evidence và persisted metadata đúng.
- [ ] Hai workbook cùng Data phải chọn chính xác nguồn, không chỉ reject cả hai — FAIL4.

### Validation và Boundary Case
- [ ] page_start/page_end/row_index sai kiểu không500 — FAIL6.
- [ ] bool/float không thành vị trí nguyên hợp lệ — FAIL2.
- [x] citations sai container type trả4xx.
- [x] >16 citation, >4000 answer chars, excerpt dài ở verifier seam báo partial/caution.
- [ ] Full-doc >16 evidence không thu nhỏ denominator trước verifier — FAIL1.

### Authorization và Security
- [ ] Direct/CTE/join/subquery không đọc bảng ngoài target — FAIL8.
- [ ] Giao user/planner rỗng không chuyển sang workbook khác — FAIL2.
- [x] Dùng temp DB/Vault và fake AI; không tác động dữ liệu thật. Scope ở đây là contract nguồn truy xuất, không khẳng định một hệ thống multi-tenant bị leak.

### Failure và Recovery
- [x] Job bị giữ trước callback vẫn running/current_file rỗng, chưa gọi sync; sau callback đúng file/progress; hoàn tất và persisted result đúng.
- [x] Failure/recovery/API/logging của sync-job vẫn pass.
- [ ] Note/orphan và ancestor vượt radius/result limit còn sai — FAIL5.

## 5. Finding và review hai axis

### [CRITICAL] SQL read-only thoát target và bị gắn nhầm danh tính evidence
- **Environment/precondition:** hai workbook temp A=11,B=97 cùng Data; chỉ truyền file_id A và target Data.
- **Tái hiện:** chạy `pytest tests/acceptance/test_sql_scope.py -q`; fake SQL boundary sinh lần lượt direct/CTE/join/subquery đọc table B; chạy cả hai thứ tự catalog.
- **Expected:** từ chối rõ ràng trước đọc dữ liệu ngoài target; không rows/evidence B; SQL hợp lệ A vẫn chạy.
- **Actual:** cả8 trả row B value97; bundle evidence mang file_id/title A. Hai scoped control trả A đúng.
- **Impact:** đáp án sai nguồn kể cả prompt catalog đã hẹp. Read-only không phải source authorization.
- **Evidence:** `TabularQueryEngine.query` tại `myrag/rag/tabular_query.py:258-305` thực thi SQL chưa kiểm actual table binding; repair schema chọn từ catalog rộng.
- **Regression:** giữ8 attack và2control; kiểm cả SQL sửa lại sau retry khi tích hợp.

### [HIGH] HTTP resolver không validate vị trí trước chuyển số nguyên
- **Environment/precondition:** router thật, không app startup/default settings, không file access.
- **Tái hiện:** POST `/api/chat/resolve-citation` với evidence page_start='five'/[]/{},page_end='five',row_index='row-two'/[]; thêm page_start=true/5.8. Chạy file test resolver mới.
- **Expected:** 4xx hoặc200 invalid với indices rỗng, primary_index null và lý do; không500/coerce bool/float thành vị trí.
- **Actual:**6 payload500;bool/float200 resolved. Valid payload200 và3container malformed4xx là đối chứng.
- **Impact:** input client gây lỗi server hoặc resolve sai trang.
- **Regression:**8validation+4control đã commit; không chỉ gọi parser nội bộ.

### [HIGH] Full-doc mất evidence khỏi mẫu số coverage trước verifier
- **Environment/precondition:**20chunk PDF temp với marker khác nhau, answer ngắn chỉ cite trang1; adapter optimistic để cô lập invariant độ phủ, không đo độ đúng model.
- **Tái hiện:** chạy case `sparse-citation-partial` trong test full-doc mới; POST stream rồi GET messages.
- **Expected:** total20, checked tối đa16, caution; SSE và persisted metadata thống nhất.
- **Actual:** synthesis nhận đủ20markers nhưng SSE/persisted coverage.total16. Assertions response/SSE/persistence/markers chạy trước assertion denominator đỏ.
- **Impact:** verifier không biết phần evidence bị bỏ trước khi được gọi; coverage ở verifier đơn lẻ xanh không đủ bảo đảm end-to-end.
- **Evidence:** `chat_engine.py:814,831-852` dùng safe_chunks cho synthesis nhưng chỉ gửi sampled citations vào verify; `verifier.py:210-211` lấy total từ list đó.
- **Regression:** giữ case20 và control1; legacy thiếucoverage và partial mới đi qua GET messages nguyên trạng. Trạng thái cuối của case20 được yêu cầu caution trong test; full run dừng assertion ở total nên không dùng riêng lần chạy này để tuyên bố assertion status đã được thực thi.

### [HIGH] Sheet/hierarchy vẫn chưa đạt contract
- **Environment/precondition:**34 acceptance cũ trên artifact bc25019.
- **Tái hiện:** chạy test_sheet_identity và test_hierarchy.
- **Expected:** target file/sheet đúng cả4H1;unknown/empty không broad;note/orphan an toàn;ancestor đủ và pointer trực tiếp.
- **Actual:**8sheet fail (4H1 thiếuevidence,2unknown broad,2empty trảB);5hierarchy fail như bảng truy vết. Ambiguous2case vàsheet61 nay xanh, không còn gộp thành lỗi cũ.
- **Impact:** chưa hoàn thành M1/M3/M6; không sửa acceptance để che thiếu implementation.
- **Regression:** giữ13case đỏ và các đối chứng xanh; chạy lại artifact sau fan-in.

## Standards

Review độc lập do Researcher cung cấp, QA đã đọc lại diff/source bc25019 và AGENTS.md:

1. **Hard violation:** `myrag/rag/citation_ref.py:19-26` thêm custom `_PAGE_RE`,`_LINE_RE`,`_TABULAR_RE` với `trang/page/dòng/dong/row/line`. Trái hard rule Domain/Language/Template Agnostic của AGENTS.md và invariant giữ ADR-05 trong claude-discuss. Chức năng citation tiếng Việt/Anh xanh không xóa vi phạm này. QA không tự cấp ngoại lệ standards.
2. **Heuristic — Duplicated Code:** `citation_ref.py:277-327` và`:329-379` lặp nhóm theo file, resolve interval, quyết định invalid/resolved/ambiguous. Có thể tách phần chung; đây là judgement, không là defect behavior đã tái hiện.

**Tổng Standards:1 hard violation +1 heuristic; nghiêm trọng nhất trong axis này là regex phụ thuộc ngôn ngữ.**

## Spec

Review độc lập do Assistent cung cấp, QA đối chiếu source/contract và các test của mình:

1. Scope user giao planner chưa được truyền vào cả2nhánh tabular (`chat_engine.py:1200,1255,1288`); empty scope acceptance vẫn đỏ.
2. Actual SQL chưa khóa target (`tabular_query.py:258-305`), tái hiện8attack đọcB dưới scopeA.
3. QueryPlan vẫn `target_sheets:list[str]` và prompt tên trần (`query_planner.py:44,58-59`); chưa có frozen SheetRef/S1..Sn contract.4H1không raevidence.
4. Full-doc total tính trên mẫu16thay vì20evidence đã dùng; test HTTP/SSE/SQLite mới tái hiện.
5. Hierarchy vẫn radius6/≤5results và thiếu pointer; telemetry thật/M6 chưa nghiệm thu.5hierarchy acceptance đỏ; không dùng việc thiếu live test làm bằng chứng số đo thật không tồn tại ở nơi khác.

Không xác nhận scope creep độc lập. **Tổng Spec:5finding nhóm; nghiêm trọng nhất trong axis này là sai scope/actual SQL source binding.** Không gộp/rerank hai axis thành một verdict thay thế.

## 6. Flaky hoặc Blocked Test

| Test/gate | Status | Symptom | Cause/Issue | Action/Owner |
|---|---|---|---|---|
| Sync progress test cũ | Sửa synchronization; PASS | current_file rỗng sau sleep20ms | `_run_job` await settings trước sync/callback; elapsed-time không bảo đảm callback xảy ra | QA commit2c05166; không sửa source |
|30acceptance | FAIL,không quarantine | Failure đúng contract, không fixture/import |13tồn đọng +17mới |BE/FE sửa theo ownership;TechLead fan-in |
|UI Inspector/badge/browser | OPEN | Chưa browser E2E |Wave này chỉ backend API/SSE/persistence |QA sau artifact cuối |
|Frontend lint/build/4Node tests | Reported PASS bởi TechLead |Không tự chạy lại wave này |Không được nâng thành QA-observed |TechLead evidence riêng |
|M5live | OPEN |Chưa p50/p95/TTFT/cost thật |Không gọi paidprovider/đọcsecret trong assignment |TechLead |
|M6BT2026/differential/migration | OPEN |Chưa mẫu được duyệt và rehearsal old->new |Synthetic backup không thay thế real differential |FE/BE/TechLead |

Chẩn đoán sync phân biệt: trước callback (settings barrier) file rỗng hợp lệ; sau callback (event) file/progress đúng; gate chưa release giữ job chưa kết thúc. Giữ assertions running/job_id/single-flight/current_file/detail/counts/completed/result/persistence/calls. Đổi sleep thành chờ event có timeout5s, không retry bên trong test.5lần chạy riêng đều xanh không chứng minh hết flakiness mọi môi trường.

## 7. Tóm tắt Coverage và Regression

Cwd worktree QA, mọi lệnh test đặt `$env:PYTHONPATH=(Get-Location).Path`; `$py='D:/Learning_Programing/my-project/MyRAG/.venv/Scripts/python.exe'`.

```powershell
& $py -m pytest tests/ -q --tb=short
#30failed,102passed,1warning in232.29s;exit1
& $py -m pytest tests/acceptance/test_sql_scope.py tests/acceptance/test_resolver_api_validation.py tests/acceptance/test_full_doc_stream_coverage.py -q --tb=no
#17failed,9passed,1warning in11.08s;exit1
& $py -m pytest tests/acceptance/test_citation_coverage.py tests/ingest/test_sync_jobs.py -q --tb=short
#17passed,1warning in4.62s;exit0
& $py -m ruff check myrag tests
#All checks passed;exit0
& $py -m mypy myrag
#Success:no issues found in52sourcefiles;exit0
git diff --check
#exit0
git diff --exit-code bc25019 -- myrag frontend
#exit0
```

- Sync target5lần riêng:1passed mỗi lần trong3.84/4.18/3.40/4.90/5.93s; không failure observed.
- Acceptance mới26:SQL10(8FAIL/2PASS),resolver12(8FAIL/4PASS),full-doc4(1FAIL/3PASS). Acceptance cũ34:13FAIL/21PASS. Full132:30FAIL/102PASS.
- Coverage: behavioral như matrix; không đo line/branch hoặc khẳng định đạt80%. E2E stability:chưa chạy.
- Warnings vẫn còn pytest-asyncio fixture loop unset và Starlette/httpx deprecation; không sửa config/dependency ngoài ownership.
- Commit: `2c05166`sync synchronization;`6c162dc`SQL scope;`affb547`resolver API;`8b42e0f`full-doc SSE/persistence coverage. Mỗi commit một logic. Báo cáo cập nhật ở commit tiếp theo.
- Artifact:3filetest mới trong tests/acceptance/,test_sync_jobs.py và báo cáo này; không lưu raw app/private output.

## 8. Kết luận Release

**NOT READY.**

- Blocking:30acceptance đỏ gồm sai SQL/source identity,scope/alias,hierarchy,resolver validation và full-doc denominator;hard standards violation còn mở.
- Accepted risk:không tự accept rủi ro release. H2không tái hiện chỉ trênfixture,không phải chứng minh mọi naming an toàn.
- Giới hạn evidence:sourcebc25019cố định,không đánh giá code X/Y đang sửa;chưafrontendbrowserE2E,liveM5,BT2026/migration thật. BackendM2/M4đã cải thiện tại verifier seam nhưng chưa đủ để đóng end-to-end.

## 9. Follow-up Action

- [ ] TechLead tích hợp các commitQA cùng X/Ywave2,nối hierarchy/metrics và giao artifact hash cuối — Owner:TechLead — Due:trước nghiệm thu.
- [ ] Giữ nguyên30caseđỏ,verify lại public seam và fullsuite;không hạ assertion để xanh — Owner:QA — Due:khi nhận artifact cuối.
- [ ] Giải quyết regex/parser ADR-05 và8payloadlocation — Owner:FE/TechLead — Due:trước release.
- [ ] Hoàn thành liveM5,differentialBT2026 và old->new rehearsal an toàn — Owner:TechLead/BE/FE — Due:trước chốt M5/M6.
