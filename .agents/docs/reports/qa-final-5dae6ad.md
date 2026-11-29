# Báo cáo QA: nghiệm thu cuối source 80777e6 / docs 5dae6ad

**Backend/acceptance và browser journeys đã chạy: PASS. Toàn kế hoạch: NOT READY vì M5 live và differential BT2026 còn thiếu evidence.** QA không merge main hoặc tự bỏ gate.

## 1. Phạm vi và môi trường

- Ngày 29/11/2026, giờ Việt Nam. Source artifact `80777e6ac41051a5cb90ab8a8ed2a851ac27e8e1`; docs-only HEAD `5dae6ad89d348721f9debc4fd04a714f8d07e0fb`.
- `git diff --name-status 80777e6 5dae6ad` chỉ đổi ba tài liệu discuss4/progress/technical-delivery-claude-plan, không source.
- Checkpoint QA `daaca99` sạch trước làm; không listener 3317/5517. `git merge --ff-only 5dae6ad` bị từ chối vì nhánh phân kỳ: integration chưa chứa `cd5a849`, `d600a69`, `daaca99`, merge-base `cca3ac4`. Không reset/rebase/merge thường hay thao tác main/gốc.
- Để tiếp tục verification đúng source, export bằng `git archive 5dae6ad` vào `D:/Learning_Programing/my-project/MyRAG-worktrees/qa-verify-5dae6ad`. Sau test kiểm byte **112 source/frontend files: 0 khác** so archive. Test mới và ba test HTTP/harness QA trước đó được copy thêm; không sửa source export.
- Python `D:/Learning_Programing/my-project/MyRAG/.venv/Scripts/python.exe`, cwd/PYTHONPATH luôn trỏ export khi kiểm final, không trỏ source QA cũ. Branch QA vẫn giữ lịch sử và chỉ commit acceptance/report mới.
- SQLite/DuckDB, workbook và Vault tạm; fake adapter ở boundary model. Không đọc `.env`, secret, gọi provider trả phí, default app/get_settings hoặc chạm Vault/index thật.
- Browser duy nhất QA, UI3317/API5517. Supervisor foreground giới hạn 60–145 giây, finally teardown process tree/temp; cuối kiểm **0 listener**. Không background job/routine. Automation check: bot không có automation.
- Frontend dùng source final, Next 16.4.6 webpack dev, dependencies có sẵn; không copy `.env`. Actual chat RAG/router/resolver và DB thật trong temp; endpoints UI phụ trợ và seeded history là fixture stub ghi rõ tại `tests/e2e/isolated_app.py`.
- Ngoài phạm vi đã chạy: browser production build, PDF image/canvas, mobile responsive đầy đủ, toàn bộ Tab/focus traversal, live provider, dữ liệu BT2026 và rollout index thật. FE lint/build của TechLead là reported evidence, không nhận thành QA-observed lần này.

## 2. Đánh giá rủi ro

| Khu vực | Risk | Lý do | Priority |
|---|---|---|---|
| M5 live | High | Chưa p50/p95/TTFT/cost từ provider thật | P1 |
| M6 dữ liệu thực | High | Synthetic differential/rehearsal không thay BT2026 | P1 |
| SQL identity | High, regression đã đóng | Literal tên B từng đổi nhãn evidence A | P0 |
| Full-document payload | Medium | Trung thực denominator nhưng chưa đo tải payload lớn thực tế | P2 |
| Browser giới hạn | Medium | Dev/excerpt journey không phải production/mobile/PDF rendering | P2 |

## 3. Truy vết Requirement-to-Test

| Requirement | Scenario/Test | Type | Result | Evidence |
|---|---|---|---|---|
| M1 SQL identity | `test_public_literal_identity.py` initial/repair ×2 catalog | Public chat/RAG/DuckDB | PASS4 | Cả A/B được chọn và có mặt trong SQL catalog; SQL đọc A có literal tên B vẫn file A/sheet Data/row2/value11 |
| M1 scope/SQL/hierarchy hồi quy | Acceptance hiện có | Integration/API | PASS | Final acceptance **77 passed / 24.77s**, exit0 |
| M2/M4 resolver/coverage | Resolver, full-doc SSE/persistence, citation budget | API/contract | PASS | Trong acceptance77; browser resolved/invalid/ambiguous và partial reload |
| M5 deterministic | HTTP telemetry và route stream metrics | Integration | PASS | Full203; hai HTTP test QA cũ được overlay từ cd5a849 |
| M3/M6 rehearsal | `tests/ingest/test_track_a_hierarchy.py`, scan-cap và metadata | Temp ingest/DB/rollback | PASS | Relevant82 includes old→new backup/reindex/rollback + byte/semantic assertions |
| M0 full suite | `pytest tests/ -q --tb=short` | Regression | PASS203 | 73.03s, exit0; 196 integrated +4literal +2HTTP +1harness |
| M0 static | Ruff/format/mypy | Static | PASS | All checks;114 files formatted;55 source files; exits0 |
| M5 live | Provider thật | Live | OPEN | Không thực hiện trong nhiệm vụ, không fake metrics |
| M6 BT2026 | Real differential | Live/data | OPEN | Default data/vault không tồn tại, không scan private folders |

## 4. Test Scenario

### Happy Path
- [x] Public chat chọn cả A/B; SQL đọc A có tên bảng B trong literal: identity/value đúng cả hai thứ tự.
- [x] Valid repair sau binder error vẫn giữ đúng file/sheet/row/value.
- [x] UI gửi `List all entries in manual.pdf` → actual API/RAG/SSE → persisted assistant message → reload giữ `16/20 nguồn · 38/38 ký tự`, nhãn partial.
- [x] Complete history có coverage đầy đủ hiện `Đã đối chiếu nguồn`; legacy thiếu coverage chỉ hiện `Mới đối chiếu một phần`.

### Validation và Boundary Case
- [x] Browser `[Trang 5]` mở Inspector đúng manual.pdf/trang5/excerpt; `[Trang 50]` báo ngoài evidence, không mở nhầm.
- [x] Hai PDF: hiển thị `Nguồn 1 / 2` và cảnh báo thiếu tên tài liệu, không coi là resolved duy nhất.
- [x] Empty scope, target4, sheet61, unknown/ambiguous, huge interval, malformed location, >16/>4000, metadata/cap đều xanh trong regression.

### Authorization và Security
- [x] SQL source binding/repair không vượt target; đây là source-scope contract, không phải tuyên bố kiểm toàn bộ tenant authorization.
- [x] Temp Vault bytes giữ nguyên theo fixtures; source/frontend export byte-identical.

### Failure và Recovery
- [x] Resolver outage synthetic503: browser POST thất bại503, toast `Synthetic resolver outage`, không Inspector guessed fallback.
- [x] Enter trên citation đã focus mở Inspector; Escape đóng. Focus được đặt bằng DOM focus để kiểm activation, không claim full keyboard navigation audit.
- [x] Bounded supervisor luôn kết thúc, không listener test còn lại.

## 5. Finding và recheck Standards/Spec

### Lỗi literal identity — CLOSED trên source mới
- Precondition: A.xlsx/Data/value11 và B.xlsx/Data/value97; planner chọn cả hai aliases, scope cả hai file; SQL đọc A nhưng WHERE chứa literal tên bảng B.
- Expected: mọi citation gắn A/Data/row2/11; literal không có quyền quyết định source.
- Trên source cũ `cca3ac4` ở branch QA: **2 FAIL / 2 PASS**, 2.58s, exit1; reversed-order initial/repair đều sai file_id. Đây là red thật sau khi fixture planner tuân contract title (không gửi file_id vào target_files).
- Source mới: **4 PASS**, 2.89s, exit0. Full run final tiếp tục xanh. Không sửa test cũ/source để làm xanh.
- Mechanism fix: `myrag/rag/tabular_query.py:62–100,260–342` validator trả tên bảng parser đã xác nhận; evidence/repair/normalization dùng tên đó, không tìm tên trong toàn SQL.

### Standards (recheck source mới, dưới400 từ)
- Finding hard rule custom regex/language keywords cũ **đã đóng**: `citation_ref.py:80–174,463–487` dùng ký tự/ASCII digits; verifier numeric tokens dùng loop; `track_a_tabular.py:56–96` dùng parser cấu trúc. Diff từ47cfe5c không thêm re.compile/re.fullmatch/re.search mới dưới myrag. Regex baseline OOXML/query-code còn tồn tại không được báo lại thành lỗi mới.
- Duplicated resolver page/line đã dùng chung interval helper; hierarchy query dùng helper phaA thay radius6/≤5 cũ. Regression tương ứng xanh.
- Heuristic, không hard violation: `citation_ref.py:175–215` còn 9-tuple cấu trúc vô danh (primitive obsession); `_stream_answer` vẫn nhiều trách nhiệm. Không refactor ngoài scope hay coi smell là defect đã tái hiện.
- Không xác nhận hard standards violation mới trong phần diff/source được kiểm. Không tuyên bố audit mọi lỗi bảo mật hoặc mọi cú pháp DuckDB.

### Spec (recheck source mới, dưới400 từ)
- Đã đóng bằng source và behavioral regression: frozen SheetRef/aliases, giao scope/empty, không cắt target4, parsed SQL identity ở initial/repair, citation authority generic/malformed, full-doc denominator toàn evidence, partial persisted/legacy, hierarchy query + two-pass ingest và temp upgrade/rollback.
- M5 instrumentation có HTTP/public stream tests nhưng **live p50/p95** theo `claude-discuss.md` bảng M5 chưa có evidence trong nhiệm vụ; không nhận số test làm provider trace.
- M6 synthetic differential/rollback xanh nhưng **BT2026** chưa có; giữ `myrag/rag/hierarchy.py:29–104` phaA và call query, không tự bỏ fallback hoặc re-index thật.
- Full-document payload lớn còn cần đo thực tế; không biến risk này thành failure chưa tái hiện. Không xác nhận scope creep độc lập.

## 6. Flaky hoặc Blocked Test

| Test/gate | Status | Symptom | Cause/Issue | Action/Owner |
|---|---|---|---|---|
| QA branch FF | BLOCKED | Git từ chối fast-forward | Ba commit QA cũ chưa tích hợp | TechLead tích hợp QA; verification đã tiếp tục bằng archive đúng hash |
| Browser click sau chat | Lần đầu bị che; đã kiểm lại bằng keyboard | Citation ngoài vùng click bị button che | Không kết luận defect nguồn chỉ từ refusal của lớp browser | Outage rerun freshfixture Enter PASS |
| Hydration warning | Observed, chưa phân loại source | data-__ab-ci khác SSR | Attribute do lớp Browser có thể chèn; chưa đủ chứng cứ quy source | Ghi hạn chế, không claim console sạch |
| Fixture Inspector metrics | Observed | NaN% trong technical details | Seed citation tối giản thiếu numeric score; không dùng làm live output evidence | Chưa kết luận regression source từ fixture này |
| M5live/BT2026 | OPEN | Thiếu trace/mẫu được chỉ định | Không paid call/scan private data | TechLead giữ gate, cung cấp evidence theo quy trình an toàn |

Không skip/xfail/quarantine/hạ assertion. Hai warnings pytest-asyncio/Starlette hiện có vẫn ghi nhận; không sửa dependency ngoài ownership.

## 7. Tóm tắt Coverage và Regression

Các lệnh final chạy tại export, `$env:PYTHONPATH=(Get-Location).Path`, `$py` là Python venv repo gốc:

```powershell
& $py -m pytest tests/acceptance/test_public_literal_identity.py -q --tb=short
# 4passed 2.89s; exit0
& $py -m pytest tests/ -q --tb=short
# 200passed 72.86s; exit0 (196 artifact +4literal)
# Sau overlay cd5a849/d600a69 và format test:
& $py -m pytest tests/ -q --tb=short
# 203passed 73.03s; exit0
& $py -m pytest tests/acceptance/ -q --tb=short
# 77passed 24.77s; exit0
& $py -m pytest tests/acceptance/ tests/e2e/test_isolated_app.py tests/ingest/test_track_a_hierarchy.py -q --tb=short
# 82passed 45.03s; exit0
& $py -m ruff check myrag tests
& $py -m ruff format --check myrag tests
& $py -m mypy myrag
# exit0 / exit0(114files) / exit0(55sourcefiles)
& $py tests/e2e/run_isolated.py --seconds 145
# foreground bounded; actual Browser interactions concurrently; exit0
```

- Static đầu tiên bắt line dài trong **test mới QA**, đã format đúng rồi rerun all static xanh; không phải source defect.
- Test commit: `9908b3b` — public literal identity4cases. Source code không có commit QA mới.
- Browser evidence mới: screenshot-1795951055789.png (ambiguity), screenshot-1795951220311.png (actual stream persisted partial). Bản copy đính kèm cho TechLead; không private content.
- CBM project gốc generation11:01:39Z, exact citation/tabular/ingest metadata_match/no_recorded_issue. Graph dùng định hướng; source archive final đọc trực tiếp, không coi graph gốc là export được index.
- Không đo line/branch coverage hoặc tuyên bố80%; browser một lượt journey/fresh fixture, không khẳng định flaky rate0.

## 8. Kết luận Release

**NOT READY cho tuyên bố hoàn thành toàn plan.**

- Backend203, acceptance77, static, synthetic migration và browser đã nêu **PASS** trên source final được kiểm byte-identical.
- M5live và BT2026 differential vẫn **OPEN**. PhaA phải giữ; không tự waive gate hay nhận release risk thay owner.
- Main chưa merge. Cần TechLead tích hợp lịch sử QA/test/report và quyết định tiếp theo dựa trên evidence thật; verification export không được trình bày là FF worktree đã thành công.

## 9. Follow-up Action

- [ ] TechLead tích hợp `cd5a849 → d600a69 → daaca99 → 9908b3b` và report commit kế tiếp trước final fan-in. Không cần cherry-pick các test đã có tương đương nếu TechLead chọn merge branch đúng lịch sử.
- [ ] TechLead giữ và hoàn tất M5live/BT2026 bằng dữ liệu/credentials được phép; không dùng test fake thay, không bỏ phaA trước differential.
