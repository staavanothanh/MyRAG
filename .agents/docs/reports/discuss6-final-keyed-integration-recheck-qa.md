# Báo cáo QA: Discuss6 artifact tích hợp Idempotency-Key — recheck

## 1. Phạm vi và môi trường

- **Worktree:** `.agents/worktrees/discuss6-final-keyed-integration-recheck`
- **Branch:** `test/discuss6-final-keyed-integration-recheck`
- **HEAD:** `18f187a834ff4a5c6b2f98f6ab6b31b328003161`
- **Main tại thời điểm kiểm tra:** `c70a2811fc807ea08e104e54a7ac4a14d103eddf` — không thay đổi
- **Runtime:** Windows PowerShell, Python 3.12, Node.js 24.22.1
- **Phạm vi:** BE `a2750e1` (bao gồm `6634d25` và `080e008`), FE `7317b23` (bao gồm `c95f4bf`), docs lineage `b948530`
- **Ngoài phạm vi:** không dùng Vault thật, provider thật, credit thật, rebuild thật hoặc production data.

## 2. Assembly/tree gate trước test

| Kiểm tra | Kết quả | Evidence |
|---|---|---|
| `080e008` ancestor HEAD | PASS | `git merge-base --is-ancestor` |
| `6634d25` ancestor HEAD | PASS | `git merge-base --is-ancestor` |
| `a2750e1` ancestor HEAD | PASS | `git merge-base --is-ancestor` |
| `c95f4bf` ancestor HEAD | PASS | `git merge-base --is-ancestor` |
| `7317b23` ancestor HEAD | PASS | `git merge-base --is-ancestor` |
| `b948530` ancestor HEAD | PASS | `git merge-base --is-ancestor` |
| `myrag/db/migrations/008_sync_idempotency.sql` | PASS | `Test-Path=True` |
| Durable ledger/store/routes/tests | PASS | `sync_idempotency`, `claim_vault_sync_request`, `Idempotency-Key` tồn tại trong tree |
| FE keyed tests | PASS | `frontend/tests/apiIdempotency.test.mjs` tồn tại |
| Worktree clean trước báo cáo | PASS | `git status --short --branch` chỉ hiển thị branch |

Lưu ý: do `main` chứa commit revert, merge ancestry đơn thuần không khôi phục tree. QA đã phát hiện và sửa assembly bằng cách khôi phục **toàn bộ path** từ exact artifact commits, không cherry-pick thiếu nền. Không sửa `main`.

## 3. Đánh giá rủi ro

| Khu vực | Risk | Lý do | Priority |
|---|---|---|---|
| Durable same-key idempotency | High | Bảo vệ duplicate sync/replay sau restart và process race | P0 |
| Recovery/fail-closed | High | Không takeover side effect khi outcome không xác định | P0 |
| FE-to-BE contract | High | Retry UI phải giữ key; endpoint khác không được gửi key | P0 |
| KM06 generation safety | High | Chưa kiểm chứng SQLite WAL/DuckDB/tree/cache/rollback | P0 |
| Live/browser integration | Medium | Chưa chạy server thật, browser E2E, accessibility/responsive runtime | P1 |

## 4. Truy vết Requirement-to-Test

| Requirement | Scenario/Test | Type | Result | Evidence |
|---|---|---|---|---|
| Same key + same payload replay durable | sync job keyed replay/restart | Integration | PASS | `23 passed` focused backend |
| Same key + different payload/endpoint rejected | `idempotency_key_reused` | API/Integration | PASS | `tests/ingest/test_sync_jobs.py` |
| Cross-process claim has one winner | ledger/process race | Integration | PASS | focused backend |
| Stale/foreign running job is not taken over | no auto-retry/takeover | Integration | PASS | startup recovery tests |
| Unknown outcome is fail-closed | HTTP 409 `sync_outcome_unknown` | API/FE contract | PASS | backend focused + FE tests |
| FE sends `Idempotency-Key` to sync mutations | header assertion | FE unit | PASS | 6 keyed tests in 29 total |
| FE retry keeps key; new operation gets new key | controller stability/new operation | FE unit | PASS | `apiIdempotency.test.mjs` |
| Unrelated FE endpoints omit key | header isolation | FE unit | PASS | `apiIdempotency.test.mjs` |
| Backend regression | full `pytest tests/ -q --tb=short` | Regression | PASS | `245 passed`, 1 warning, 92.19s supervisor duration |
| FE static quality | lint, TypeScript, webpack build | Static | PASS | all exit 0 |
| Python static quality | Ruff check/format, mypy | Static | PASS | all exit 0 |

## 5. Test evidence và timeout

Tất cả command test/check được chạy qua supervisor PowerShell với process timeout; timeout sẽ `taskkill /PID /T /F` và kiểm tra cleanup.

| Check | Timeout | Kết quả |
|---|---:|---|
| Backend focused | 120s | **23 passed**, 1 warning, 24.48s |
| FE focused | 120s | **29 passed**, 0 failed, 0.36s |
| Ruff check | 120s | PASS, exit 0, 0.14s |
| Ruff format check | 120s | PASS, 124 files, 0.06s |
| Mypy | 120s | PASS, 57 files, 11.59s |
| FE lint | 120s | PASS, exit 0, 7.92s |
| FE TypeScript | 120s | PASS, exit 0, 4.83s |
| Next webpack build | 120s | PASS, exit 0, 26.49s |
| Backend full suite | 180s | **245 passed**, 1 warning, pytest 91.13s / supervisor 92.19s |
| `git diff --check` | bounded | PASS, exit 0 |
| Process cleanup | after checks | PASS, không còn Python/pytest/Node thuộc worktree |

Các lượt invocation sai hoặc thiếu dependency:
- Backend focused lượt đầu dừng ở collection error vì assembly thiếu `KnowledgeInspectionResponse`; ghi nhận là integration assembly defect, không dùng làm pass.
- FE static lượt đầu dùng sai Node argument path; **INCONCLUSIVE**, không dùng làm pass.
- FE static lượt hai thiếu dependency resolution trong worktree; **INCONCLUSIVE**, không dùng làm pass.
- Sau đó QA khôi phục đủ BE tree, gắn dependency junction chỉ tới `frontend/node_modules` hiện có, và chạy lại command đúng với evidence ở bảng trên.

## 6. Finding

### [RESOLVED BEFORE FINAL TEST] Integration tree thiếu BE schema và FE/BE files sau revert

- **Hiện trạng:** tree ban đầu từ `main` có ancestry FE/BE nhưng không có durable BE schema/migration và không có FE keyed test files vì `main` chứa revert.
- **Expected:** integration tree phải chứa content của exact artifacts, không chỉ ancestry.
- **Action:** khôi phục toàn bộ changed paths từ `a2750e1` và `7317b23`; xác minh migration 008, schema, ledger, routes, FE controller/tests trước khi test.
- **Final:** resolved; tree gate và toàn bộ bounded checks PASS.

## 7. Chưa xác minh / giới hạn evidence

- Live FastAPI + Next.js integration và browser E2E chưa chạy.
- Accessibility, responsive runtime và network-failure browser journey chưa verify.
- KM06 generation safety qua SQLite WAL, DuckDB, tree/cache và rollback vẫn **NOT VERIFIED**.
- External side-effect fencing/safe takeover chưa chứng minh; thiết kế hiện tại fail-closed, stale running không auto-retry/takeover.
- Provider cost/latency/quality production chưa verify.

## 8. Kết luận Release

**READY WITH RISKS — đủ điều kiện để TechLead review artifact và cân nhắc merge vào `main`; chưa phải production release sign-off.**

- Artifact tích hợp cuối đã xác minh trực tiếp tại HEAD `18f187a`.
- `main` không bị sửa hoặc merge trong lượt QA này.
- Không được suy diễn các mục live/browser, KM06 hoặc external fencing thành PASS.

## 9. Follow-up Action

- [ ] TechLead review diff `main..18f187a` và merge có kiểm soát nếu chấp nhận các risk nêu trên.
- [ ] Chạy live/browser E2E trước production release — Owner: QA/FE.
- [ ] Hoàn tất KM06 generation safety evidence — Owner: BE/TechLead.
- [ ] Thiết kế/chứng minh fencing external side effect hoặc giữ fail-closed — Owner: BE.
