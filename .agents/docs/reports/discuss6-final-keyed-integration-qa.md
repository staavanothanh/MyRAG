# Báo cáo QA: Discuss6 artifact tích hợp Idempotency-Key

## 1. Phạm vi và môi trường

- **Build/commit/version:** QA integration commit `41170b1`; base `main` `b1efd1c`; BE artifacts `080e008` + `6634d25` + `a2750e1`; FE artifacts `c95f4bf` + `7317b23`.
- **Worktree:** `.agents/worktrees/discuss6-final-keyed-integration`.
- **Environment:** Windows PowerShell, Python 3.12, Node.js 24.22.1; SQLite temporary test databases; fake adapters/temporary Vault fixtures.
- **Browser/device/service:** FE unit/static/build only; live browser E2E chưa chạy.
- **Ngoài phạm vi:** Vault thật, provider/credit thật, rebuild thật, KM06 generation safety, external side-effect fencing/takeover, production latency/cost.

## 2. Đánh giá rủi ro

| Khu vực | Risk | Lý do | Priority |
|---|---|---|---|
| Durable Idempotency-Key | Low trong phạm vi artifact | Ledger + payload hash + replay/conflict đã có test backend; FE key lifecycle đã có test | P0 |
| Process crash / stale running | High | Thiết kế fail-closed, không takeover side effect chưa xác định | P0 |
| KM06 generation safety | High | Chưa có evidence WAL/DuckDB/tree/cache/rollback end-to-end | P0 |
| FE live/browser journey | Medium | Chưa chạy server tích hợp và browser/accessibility runtime | P1 |

## 3. Truy vết Requirement-to-Test

| Requirement | Scenario/Test | Type | Result | Evidence |
|---|---|---|---|---|
| Tạo worktree từ main, không sửa main | Git status/pointer check | Integration | PASS | Worktree `test/discuss6-final-keyed-integration`; `main=b1efd1c` |
| BE nhận `Idempotency-Key` ở `/sync/start` và `/sync` | API route tests | API | PASS | `tests/ingest/test_sync_jobs.py`; focused suite |
| Cùng key + cùng payload replay bền vững | Cross-process/restart replay | Integration | PASS | `tests/ingest/test_job_startup_recovery.py` |
| Cùng key khác payload/endpoint trả 409 | Payload hash conflict | API | PASS | `tests/ingest/test_sync_jobs.py`; `idempotency_key_reused` |
| Chỉ một process thắng claim | Cross-process race | Integration | PASS | `test_keyed_claim_is_single_winner_across_processes` |
| Stale running không auto-retry/takeover | Crash/foreign running tests | Integration | PASS | `test_sync_route_does_not_retry_foreign_running_job`, `test_startup_preserves_unknown_after_process_crash` |
| `409 sync_outcome_unknown` fail-closed | Route + FE guard tests | API/Unit | PASS | `tests/ingest/test_job_startup_recovery.py`; `frontend/tests/knowledgeMaintenance.test.mjs` |
| FE gửi key, retry giữ key, operation mới key mới | Mock fetch tests | Unit/Contract | PASS | `frontend/tests/apiIdempotency.test.mjs` — 6 passed |
| Endpoint không liên quan không gửi key | API client contract | Unit | PASS | `unrelated endpoints never send Idempotency-Key header` |
| Backend regression | Full suite | Regression | PASS | `pytest tests/ -q --tb=short` — 243 passed |
| FE regression/static | Unit/lint/tsc/build | Regression | PASS | 25 FE focused passed; lint, tsc, Next webpack build pass |

## 4. Test Scenario

### Happy Path

- [x] `/api/vault/sync/start` tạo job và trả `202`.
- [x] `/api/vault/sync` chờ đúng job, trả kết quả completed.
- [x] Cùng key cùng payload replay đúng job/result sau restart.
- [x] FE tạo key hợp lệ, giữ key trong transient retry và tạo key mới cho operation mới.

### Validation và Boundary Case

- [x] Key rỗng, quá 255 ký tự hoặc control character bị từ chối.
- [x] Payload hash khác với cùng key trả `409 idempotency_key_reused`.
- [x] Header chỉ gắn cho hai sync mutation, không lan sang endpoint khác.
- [x] FE phân biệt `idempotency_key_reused` với `sync_outcome_unknown`.

### Authorization và Security

- [x] Không dùng secret, Vault thật hoặc provider thật trong lượt kiểm.
- [x] Không thay đổi `main`; không có migration rollback trên dữ liệu thật.
- [ ] Browser accessibility/responsive runtime chưa verify.

### Failure và Recovery

- [x] Process race chỉ có một winner.
- [x] Foreign running job không bị process khác takeover hoặc chạy side effect lần hai.
- [x] Process crash giữ outcome unknown; không tự retry.
- [x] Queue/writer lock/maintenance regression đạt.

## 5. Finding

Không phát hiện defect blocking mới trong artifact tích hợp sau khi ghép đầy đủ ancestry BE/FE. Một lượt assembly cherry-pick thủ công trước đó thiếu các file nền của BE và gây `ImportError`; QA đã loại bỏ assembly đó, tái tạo integration tree bằng diff đầy đủ từ `080e008` và `7317b23`, sau đó chạy lại focused/full gates thành công. Đây là lỗi quy trình assembly QA, không phải defect release artifact.

## 6. Flaky hoặc Blocked Test

| Test | Status | Symptom | Cause/Issue | Action/Owner |
|---|---|---|---|---|
| Wrapper focused lượt đầu | Inconclusive | Python executable path/argument binding sai, không chạy test | Supervisor invocation lỗi | QA đã sửa wrapper và chạy lại |
| FE wrapper lượt đầu | Inconclusive | Node mở REPL và timeout 120s | Thiếu `--test`/argument invocation đúng | QA đã kill cây process và chạy lại đúng |
| FE lint/tsc/build lượt đầu | Inconclusive | `node_modules` chưa có trong worktree | Worktree không mang dependency directory | QA dùng dependency tree local qua junction, chạy lại pass |
| Live FastAPI + Next/browser E2E | Blocked / NOT VERIFIED | Chưa khởi chạy server/browser trong lượt này | Ngoài evidence hiện có; cần test runtime riêng | QA/FE trước release |

## 7. Tóm tắt Coverage và Regression

- **Focused backend:** 26 passed, 1 warning, 26.04s; supervisor timeout 120s.
- **Focused frontend:** 31 passed (6 Idempotency-Key + 25 knowledge/guard), 0 failed, 0.42s; supervisor timeout 120s.
- **Backend full:** 243 passed, 1 warning, 91.16s test time / 92.21s supervisor; timeout 180s.
- **Ruff:** `ruff check myrag tests` PASS; `ruff format --check myrag tests` PASS — 124 files.
- **Mypy:** `mypy myrag` PASS — 57 files.
- **Frontend lint:** PASS, 8.06s; timeout 120s.
- **Frontend TypeScript:** PASS, 4.93s; timeout 120s.
- **Frontend Next webpack build:** PASS, 26.08s; timeout 120s.
- **Diff/cleanup:** `git diff --check` PASS; sau mỗi lượt không còn Python/pytest/Node thuộc worktree.
- **Regression queue:** PASS trong focused/full backend.
- **E2E stability:** Chưa chạy browser E2E; không suy diễn thành PASS.
- **Artifact:** Báo cáo này; integration commit `41170b1`.

## 8. Kết luận Release

**READY WITH RISKS — cho TechLead review và merge gate; chưa phải production release sign-off.**

- **Blocking issue:** Không còn blocker trong acceptance scope của artifact BE/FE đã giao.
- **Accepted risk:** Live FastAPI + Next integration, browser E2E/accessibility/responsive chưa verify; external side-effect fencing/takeover và KM06 generation safety vẫn NOT VERIFIED.
- **Giới hạn evidence:** Không dùng Vault/provider thật; không chứng nhận production p95/cost/quality; không merge `main` trong lượt QA.

## 9. Follow-up Action

- [ ] TechLead review diff và merge commit `41170b1` vào `main` nếu chấp thuận — Owner: TechLead.
- [ ] Chạy live FE-to-BE và browser E2E/accessibility/responsive trước release — Owner: QA/FE Dev.
- [ ] Giữ fail-closed cho unknown outcome; không mở takeover/fencing production nếu chưa có evidence — Owner: BE Dev/TechLead.
- [ ] Hoàn tất KM06 generation safety spike trước rebuild/Vault thật — Owner: TechLead/BE Dev.
