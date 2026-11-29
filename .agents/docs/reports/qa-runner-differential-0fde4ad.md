# Báo cáo QA: runner M5 và differential `0fde4ad`

## 1. Phạm vi và môi trường

- Artifact: `0fde4ad7f0e2aee3e259215ca00ee6e43c6f0070`, runner `f121cff`, differential FE `6f54b80`.
- Worktree: `D:/Learning_Programing/my-project/MyRAG-worktrees/claude-qa`; sạch trước khi làm, `git merge --ff-only 0fde4ad` thành công. Không cần export/reset/merge thường.
- Python: `D:/Learning_Programing/my-project/MyRAG/.venv/Scripts/python.exe`; `PYTHONPATH` trỏ worktree.
- Đã đọc AGENTS, technical-delivery-claude-plan, runner, backend-m5-runner, frontend-citation-hardening mục 13, actual container/route wrapper/hierarchy/store.
- CBM gốc ready/watched generation `2026-11-29T11:59:54Z`, sáu path trọng yếu metadata_match/no_recorded_issue. Graph gốc chỉ hỗ trợ định vị; kết luận dựa source đúng worktree và test thực chạy.
- Không sửa `myrag/`, `scripts/`, `frontend/`, không gọi provider, không đọc dotenv/secret, không chạm index hoặc file Vault thật, không push/main/background/routine.
- Shinn vừa xác nhận `.agents/data` là mẫu test; Vault thật `D:\MyRAG_Vault`, cho phép re-index khi cần và credit ba model có kiểm soát. QA kiểm `Test-Path` Vault thật = True, KHÔNG đọc nội dung hoặc re-index vì nghiệm thu offline không cần. Quyền đã có; không còn blocker quyền sử dụng credit.

## 2. Đánh giá rủi ro

| Khu vực | Risk | Lý do | Priority |
|---|---|---|---|
| M5 live | High | Chưa có trace provider thật; cấu hình process chưa export | P0 |
| Planner duration trong artifact runner | Medium | Aggregate bỏ thời gian Planner; temp DB bị dọn | P1 |
| Chi phí | High | Giới hạn repeats không phải hard cap USD; usage/cost unavailable | P0 trước live |
| Differential | Medium | QA kiểm Phase A theo mẫu thật, không tái chạy parity toàn bộ | P1 |

## 3. Truy vết Requirement-to-Test

| Requirement | Scenario/Test | Type | Result | Evidence |
|---|---|---|---|---|
| Dry-run không network | test_m5_live_runner + chạy CLI mặc định | CLI | PASS | Exit 0, JSON network_calls=0; test chặn socket |
| Missing config không dotenv/network | acceptance/test_m5_runner_audit.py | Acceptance | PASS | Chặn settings init, socket, HTTP, run_live; exit 2 |
| Role tách biệt | test_settings_uses_explicit_role_values_and_no_dotenv | Integration | PASS | Actual container, explicit key/base theo role, không settings sources |
| Actual RAG wiring | test_m5_runner_integration.py | Integration | PASS | Actual ingest/temp store/public stream, fake chỉ tại adapter boundary |
| Failure/incomplete không vào latency/TTFT | audit + existing metrics tests | Acceptance | PASS | 20 completed + error/incomplete, null TTFT, missing trace riêng |
| Sample/route, cost trung thực | summarize tests | Unit | PASS | count/completed/failed/samples/small_sample; unavailable không giả zero |
| Error không rò nội dung/secret | test_setup_failure_is_redacted | CLI | PASS trong phạm vi test | Không raw exception trong JSON; provider logs tắt trước gọi |
| Planner duration được giữ ở output runner | probe summarize | Manual | FAIL | Trace có planner_latency_ms=37 nhưng không có planner duration key trong JSON |
| Real-workbook hierarchy | tests/e2e/audit_workbook_differential.py | Integration manual | PASS theo mẫu | 720 real-DuckDB Phase A/B checks / 0 mismatch |
| Upgrade/reindex/rollback temp | test_old_to_new_index_upgrade_reindex_and_rollback_rehearsal | Integration | PASS | Có trong lượt full và acceptance+hierarchy |

## 4. Test Scenario

### Happy Path
- [x] Dry-run mặc định trả exit 0.
- [x] Actual container wiring sử dụng ba adapter riêng và temp storage.
- [x] Full regression và rehearsal temp xanh.

### Validation và Boundary Case
- [x] Missing config dừng trước network/settings sources.
- [x] repeats 0/26/-1 bị argparse từ chối trước live.
- [x] Ngưỡng 20 completed: small_sample=False; failure không làm đủ sample giả.
- [x] TTFT vắng giữ null, không thành 0.

### Authorization và Security
- [x] Không đọc/in giá trị secret hoặc dotenv.
- [x] Không trả raw provider exception trong output runner.
- [x] Phân loại route/action theo allowlist; output không chứa query/answer/title.
- [x] Runner yêu cầu --live; lượt QA chỉ gọi --live với môi trường giả và run_live bị chặn.

### Failure và Recovery
- [x] Error/incomplete/missing trace được đếm riêng, không vào percentile thành công.
- [x] Lỗi setup trả status an toàn, exit không thành công.
- [x] Workbook source/copy giữ hash; temp DuckDB dọn sạch.
- [ ] Provider live, endpoint/model thực, quota và budget USD chưa được xác thực.

## 5. Finding

### [MEDIUM] Runner bỏ thời gian Planner khỏi artifact duy nhất được giữ
- Environment: `0fde4ad`, `scripts/m5_live_runner.py:summarize` khoảng dòng 82–158, run_live dọn TemporaryDirectory trước trả output.
- Precondition: trace có `planner_calls=1`, `planner_latency_ms=37`, outcome completed.
- Repro: gọi summarize với trace này rồi kiểm keys của routes[0].
- Expected: giữ aggregate thời gian Planner và số mẫu tương ứng (hoặc trace an toàn), theo hợp đồng M5 trong technical-delivery-claude-plan.
- Actual: chỉ giữ planner_calls/planner_wasted_calls; không giữ duration hoặc raw traces. `planner_duration_preserved=False`, probe exit 0. Actual store/API có p50_planner_ms/p95_planner_ms nhưng DB runner là temp và bị xóa, nên không dùng API sau chạy để lấy lại.
- Impact: có thể đo latency tổng/TTFT nhưng thiếu phân rã Planner trong kết quả live, gây thiếu evidence M5 ngay cả khi đã có cấu hình.
- Regression đề xuất: summarize trace Planner known value → output duration/sample; Owner TechLead/BE. QA không sửa scripts ngoài ownership.

### Giới hạn vận hành, không gọi là lỗi mới
- repeats 1..25, mỗi vòng 4 câu, 1 ingest trước vòng; không bảo đảm có đủ direct/clarify/retrieve hoặc đủ mẫu theo từng route. 1 vòng là smoke, không phải p95 production đáng tin cậy.
- Adapter timeout hữu hạn; runner không có hard USD cap, không enforce myrag_daily_budget_usd. Usage/cost ghi unavailable là đúng, nhưng không thể dùng output để kiểm chứng chi phí. Trước live cần budget/quota provider-side hoặc mức kiểm soát tương đương; bắt đầu repeats=1, không mặc định 5/25 vòng.
- Logs bị tắt để không lộ raw response; setup/provider error chỉ còn generic reason. An toàn hơn nhưng không chứng minh phân loại lỗi chi tiết.

## 6. Flaky hoặc Blocked Test

| Test/Gate | Status | Cause | Owner |
|---|---|---|---|
| M5 live | BLOCKED | Cả 10 tên biến REQUIRED chưa hiện diện trong process QA; chỉ kiểm boolean, không đọc giá trị. Không kết luận key thiếu ở nơi khác | TechLead cấu hình môi trường an toàn |
| Planner duration artifact | OPEN | summarize bỏ field dù instrumentation có | TechLead/BE |
| Production browser/PDF/mobile | NOT RERUN | Không đổi myrag/frontend so `80777e6`; giữ giới hạn evidence cũ | TechLead quyết định phạm vi release |

Không skip/xfail/quarantine. Cảnh báo có sẵn pytest-asyncio fixture scope và Starlette/httpx được ghi nguyên, không che.

## 7. Tóm tắt Coverage và Regression

### Commands/exits thực chạy

Cwd QA, `$py` và PYTHONPATH như mục 1:

| Command | Result |
|---|---|
| git merge --ff-only 0fde4ad | Exit 0 |
| `$py scripts/m5_live_runner.py` | Dry-run exit 0 |
| pytest runner + metrics + HTTP telemetry + new audit (`-q --tb=short`) | 21 PASS, 3.84s, exit 0 |
| `$py -m pytest tests/ -q --tb=short` cuối | 215 PASS, 1 warning, 84.66s, exit 0 |
| `$py -m pytest tests/acceptance/ tests/ingest/test_track_a_hierarchy.py -q --tb=short` | 87 PASS, 1 warning, 28.26s, exit 0 |
| `$py -m ruff check myrag tests scripts/m5_live_runner.py` cuối | PASS exit 0 |
| `$py -m ruff format --check myrag tests scripts/m5_live_runner.py` cuối | 119 files formatted, exit 0 |
| `$py -m mypy myrag` | 55 source files, exit 0 |
| git diff --check | Exit 0 |
| git diff --name-only 80777e6 0fde4ad -- myrag frontend | Rỗng |
| git diff --name-only 0fde4ad -- myrag frontend scripts | Rỗng |

Lượt targeted đầu dùng nhầm tên `test_route_telemetry_api.py`: exit 4, no tests ran; đã sửa command sang file thật `test_route_telemetry_http.py`. Lượt lint đầu thấy E501 một dòng mới trong harness: exit 1, đã chia chuỗi; lượt lint/format cuối xanh. Full đầu 215 PASS/83.34s là trước edit wrap chuỗi không đổi giá trị; đã chạy lại full cuối 215 PASS/84.66s sau edit, không còn code test/harness thay đổi sau lượt cuối.

### Differential tái lập độc lập

Command:

```powershell
& $py tests/e2e/audit_workbook_differential.py --workbook 'D:/Learning_Programing/my-project/MyRAG/.agents/data/BIEU THUE XNK 2026.04.05 up.xlsx' --output 'D:/Learning_Programing/my-project/MyRAG-worktrees/claude-qa/.agents/docs/reports/qa-differential-0fde4ad.json'
```

Exit 0. Harness không output nội dung workbook, chỉ aggregate; source read-only, load DuckDB từ copy temp; temp storage được dọn.

| Chỉ số QA tự chạy | Result |
|---|---|
| Bytes / SHA-256 | 34,981,208 / `58b22987b2587a90e9cf277e54dade9702fad58fe4f98809f8cbea4b507d9517` |
| Source/copy hash trước/sau | Không đổi |
| Extract/load | Toàn bộ 38 sheets / 417,485 rows |
| Phân loại toàn bộ | 349,438 dash; 53,448 root; 14,599 note; 7 orphan |
| Pointer tồn tại/phía trên/depth giảm | 0 lỗi toàn bộ dữ liệu |
| Max root distance | 618 |
| Phase A actual resolver + real DuckDB vs Phase B | **720 mẫu / 38 sheets / 0 mismatch** |
| Chọn mẫu | First/middle/last mỗi sheet theo class/depth, hàng xa root nhất mỗi sheet và toàn bộ orphan |

**Phân biệt bằng chứng:** FE báo 0/417,485 Phase A/B parity và 1,226 DuckDB checks. QA xác minh counts/hash khớp và tự chạy **720** real-DuckDB checks, không nhận 417,485 hoặc 1,226 là số QA tự chạy. Phase B classification/pointer kiểm toàn bộ; Phase A parity chỉ stratified sample. Cả hai phía dùng chung structural classifier nên parity không phải chứng minh ngữ nghĩa tài liệu tuyệt đối.

Commit test/harness: `3f3f5b9616091245d013c597a2d93ab36ae9c8b5`.

Artifact mới: `tests/acceptance/test_m5_runner_audit.py` (5 cases), `tests/e2e/audit_workbook_differential.py` (manual opt-in), JSON aggregate và báo cáo này. Không commit workbook data.

## 8. Kết luận Release

**NOT READY cho tuyên bố hoàn thành toàn bộ plan.** Offline runner safety/regression và tái lập differential theo mẫu PASS; application source/frontend giữ nguyên bản đã nghiệm thu.

Gate còn mở có hành động cụ thể, không đề nghị vòng fake tiếp:
1. Bổ sung thời gian Planner vào artifact runner hoặc cơ chế giữ trace đã lọc.
2. Export cấu hình riêng ba role qua môi trường an toàn; không đọc dotenv hoặc đưa key vào chat/log.
3. Chạy live có kiểm soát, đánh giá routes/sample thật và budget provider-side; báo usage/cost unavailable nếu vẫn không có nguồn đáng tin.

Mẫu BT2026 đã có evidence; không còn blocker 'thiếu workbook'. Vault thật đã được người dùng chỉ định và cho phép re-index nếu cần, nhưng không cần re-index thật để nghiệm thu runner temp; giữ fallback Phase A. Không merge main.

## 9. Follow-up Action

- [ ] TechLead/BE đóng planner-duration artifact, chuẩn bị cấu hình an toàn và chạy live smoke nhỏ với credit/quota có giới hạn; chỉ mở rộng mẫu sau khi xem kết quả và chi phí. Quyền sử dụng credit đã được Shinn cho, không xin lại quyền Git/credit chung.
