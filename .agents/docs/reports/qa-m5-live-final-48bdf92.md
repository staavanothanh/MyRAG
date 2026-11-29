# Báo cáo QA: M5 live pilot và nghiệm thu merge

**READY WITH RISKS — QA khuyến nghị merge artifact `48bdf920836d7892196bec7418bf9723a3568063` trong phạm vi telemetry/đo trước, giữ sequential router và fallback pha A. Không chứng nhận benchmark production hoặc live coverage đủ mọi route.**

## 1. Phạm vi và môi trường

- Ngày kiểm: 29/11/2026, Việt Nam. QA fast-forward worktree `D:/Learning_Programing/my-project/MyRAG-worktrees/claude-qa` từ `2992d07` tới đúng `48bdf92`, cây sạch trước kiểm.
- Source đo live: `159eda2`; `git diff --name-only 159eda2 48bdf92` chỉ có hai artifact pilot và tài liệu kế hoạch. Diff `myrag frontend scripts tests` rỗng.
- Python: `D:/Learning_Programing/my-project/MyRAG/.venv/Scripts/python.exe`; `PYTHONPATH` trỏ worktree QA. Kiểm offline, storage test tạm.
- QA không đọc `.env`/credential, không gọi provider, không sửa source/scripts/frontend/tests, không chạm Vault/index thật, không merge/push main. Main quan sát vẫn `47cfe5c88dd802ba239520c1c2cdc6db2ea40413`.
- Không chạy lại M6/full workbook/full suite/browser vì không đổi source ứng dụng. Các evidence trước được giữ nguyên phạm vi, không nhận là lượt chạy mới.

## 2. Đánh giá rủi ro

| Khu vực | Risk | Lý do | Priority |
|---|---|---|---|
| Độ đại diện số đo | High | Hai mẫu mỗi route, fixture tổng hợp; không suy ra production p95/SLA | Không đổi router/ngưỡng |
| Route chưa quan sát | Medium | `clarify` và retrieval ngoài tabular chưa có mẫu live | Ghi OPEN, không bịa percentile |
| Cost | Medium | Usage/giá unavailable; 30 send/180 giây không phải trần USD | Không tự mở rộng paid run |
| Tái tính percentile | Medium | Artifact chỉ giữ summary, không giữ trace từng request | Giới hạn độ độc lập của audit |

## 3. Truy vết Requirement-to-Test

| Requirement | Scenario/Test | Type | Result | Evidence |
|---|---|---|---|---|
| Giữ thời gian Planner trong output | `test_summary_preserves_planner_duration_without_inventing_missing_samples` | Unit | PASS | Suite hẹp bên dưới; probe source cũ/mới |
| Không lấy failed/missing làm latency hợp lệ | Runner audit và route metrics | Unit/API | PASS | 21 tests, exit 0 |
| `direct/clarify/retrieve`, tách Chốt 1 và executed route | Public stream và planner-refusal | Integration offline | PASS | `tests/rag/test_route_stream_metrics.py` |
| Có số đo thật, không dùng fake thay live | Đối chiếu JSON/MD pilot | Audit evidence | PASS có giới hạn | Evidence TechLead, không phải lượt live QA |
| Đếm trace/request/provider/citation nhất quán | Probe JSON schema/arithmetic | Offline validation | PASS | Các phép kiểm mục 7 |

## 4. Test Scenario

### Happy Path
- [x] Hai executed route giữ riêng action/route; Chốt 1 không bị thay bằng executed route.
- [x] Planner duration còn trong summary; direct có 0 ms và 0 call, không phải duration của một call Planner đã thực hiện.
- [x] Public stream ghi đủ telemetry cho direct, clarify và retrieve trong kiểm thử deterministic.

### Validation và Boundary Case
- [x] Dry-run/thiếu cấu hình không khởi tạo settings mặc định hay mở mạng; CLI budget sai bị từ chối.
- [x] Duration thiếu giữ null; failed bị loại khỏi percentile thành công.
- [x] Số mẫu nhỏ giữ `small_sample=true`; không thêm nhóm clarify với số đo giả.

### Authorization và Security
- [x] Chỉ đọc artifact tổng hợp và code; không cần cấu hình bí mật.
- [x] Test redaction và độc lập ba role xanh; đây không phải audit lại credential của pilot.

### Failure và Recovery
- [x] Planner refusal ghi changed action/wasted call.
- [x] Stream failure/close không bị đếm completed; HTTP summary không tăng System One call count.

## 5. Finding

**Không phát hiện blocker code mới. Lỗi mất Planner duration đã đóng.**

Probe thực thi `summarize()` từ source cũ `2992d07` với trace có `planner_latency_ms=37` xác nhận output thiếu trường percentile. Cùng trace trên bản mới trả `p50_planner_latency_ms=37`. Regression hiện tại còn kiểm failed=999 không nhập percentile và missing giữ null.

### Đối chiếu gate gốc, không hạ acceptance

`claude-discuss.md`, Issue 1 yêu cầu telemetry theo `direct`, `clarify`, `retrieve`; bảng M5 ghi “Có p50/p95 theo route trên truy vấn thật”. Kế hoạch delivery yêu cầu instrumentation/deterministic tests và trace thật trước khi ghi done. Không có số mẫu tối thiểu, SLA, ngưỡng USD hoặc điều khoản phải ép model sinh đủ ba route trong một pilot.

QA diễn giải: **implementation telemetry đủ ba action đã có test; pilot có số đo provider thật cho hai route đã thực thi, nên đủ evidence cho merge thay đổi measurement-only, không đủ cho tuyên bố live coverage toàn bộ route.** Không yêu cầu gọi trả phí thêm chỉ để ép `clarify`. `clarify live` phải tiếp tục ghi chưa quan sát, không ghi PASS live hoặc suy từ fixture. Đây là khuyến nghị merge có rủi ro công khai, không phải miễn trừ ngầm hoặc chứng nhận hoàn tất mọi phép đo.

Cost unavailable không chặn scope gốc vì không có acceptance phải cung cấp giá, và kế hoạch runner đã quy định thiếu usage/price thì ghi unavailable. Cost vẫn chặn mọi kết luận tối ưu kinh tế hoặc mở rộng benchmark không kiểm soát. Không có cơ sở chọn B/C hay ngưỡng mới.

## 6. Flaky hoặc Blocked Test

| Test/hạng mục | Status | Symptom | Cause/Issue | Action/Owner |
|---|---|---|---|---|
| Live clarify và retrieval khác | Chưa quan sát | Không có mẫu trong pilot | Model thực sự chọn direct/tabular | TechLead giữ OPEN; không forced route |
| Tái tính live percentile từ raw trace | Unavailable | JSON chỉ có aggregate | Trace temp không nằm trong artifact | Ghi rõ giới hạn; nếu đo sau, lưu timing-only trace đã lọc |
| Live usage/cost | Unavailable | Không có usage/price | Adapter/runner chưa xuất | Không suy từ HTTP count |

Không có test skip/xfail/quarantine trong suite hẹp. Có deprecation warning pytest-asyncio loop scope và Starlette TestClient/httpx; không quy chúng thành regression mới.

## 7. Tóm tắt Coverage và Regression

Lệnh chạy từ worktree QA, với Python/PYTHONPATH mục 1:

```powershell
& $py -m pytest tests/test_m5_live_runner.py tests/acceptance/test_m5_runner_audit.py tests/rag/test_route_metrics.py tests/rag/test_route_stream_metrics.py tests/acceptance/test_route_telemetry_http.py -q --tb=short
# 21 passed, 1 warning in 4.69s; exit 0
& $py -m ruff check scripts/m5_live_runner.py tests/test_m5_live_runner.py tests/acceptance/test_m5_runner_audit.py
# All checks passed; exit 0
& $py -m ruff format --check scripts/m5_live_runner.py tests/test_m5_live_runner.py tests/acceptance/test_m5_runner_audit.py
# 3 files already formatted; exit 0
```

Probe offline riêng, exit 0, xác minh schema route khớp `summarize()` và các bất biến:
- `attempted=traces=sum(route.count)=sum(chot1_decisions)=4`, missing/failed/incomplete=0.
- `repeats=1 × 4 questions`; 3 embedding + 14 shared-endpoint = 17 HTTP 200, dưới request_limit=30; elapsed=29,18 giây dưới 180 giây.
- Mỗi route n=2, latency/TTFT/Planner p50≤p95, hữu hạn và không âm; TTFT không vượt total theo cùng percentile. Các aggregate tương thích với công thức nội suy n=2 của runner. **Không phải tính lại từ trace gốc.**
- Tổng 2 Planner call/0 wasted; 3 citation/1.833 bytes (4 bytes direct + 1.829 retrieve). Bytes direct là hai JSON `[]`, không phải citation nội dung.
- Tổng thời gian bốn request suy từ p50 n=2 không vượt thời gian toàn pilot, phù hợp ingest/overhead.

| Route đo thật (TechLead) | n | Total p50/p95 ms | TTFT p50/p95 ms | Planner p50/p95 ms |
|---|---:|---:|---:|---:|
| direct/direct | 2 | 2931,57 / 3018,72 | 2852,36 / 2906,18 | 0 / 0 |
| retrieve/tabular_sql | 2 | 9587,22 / 10740,20 | 7383,45 / 8028,31 | 1705,12 / 1970,06 |

Evidence live gốc: `.agents/docs/reports/m5-live-pilot.json` và `.md`, timestamp `2026-11-29T12:29:11.704366+00:00`. QA đọc/audit artifact; không trực tiếp quan sát transport hoặc đáp án của lượt đó. Observer original transport và bounds 180s/30 send là nội dung báo cáo TechLead, không có wrapper/raw request log trong commit để QA tái dựng độc lập. Không có dấu hiệu mâu thuẫn trong aggregate đã kiểm.

CBM gốc ready/watched, generation `2026-11-29T12:32:21Z`; năm path runner/tests/route metrics/chat engine metadata_match/no_recorded_issue, đã đọc source liên quan và đối chiếu Git worktree. Index gốc không được coi là index riêng của worktree QA. Tài liệu spec `claude-discuss.md` không có tại worktree QA, đọc exact path trong repo gốc.

Full backend 216 PASS là evidence TechLead trước đó, không phải lượt full-suite QA này. Không đo lại coverage phần trăm. Production-build browser, PDF rendering, mobile/full focus audit vẫn là giới hạn đã ghi từ lượt trước, không mở scope mới hoặc tuyên bố đã kiểm.

## 8. Kết luận Release

**READY WITH RISKS — khuyến nghị TechLead merge sau khi ghi nhận đúng giới hạn.**

- Blocking code issue trong scope kiểm: không có. Config blocker đã được pilot giải quyết theo evidence; QA không cần đọc lại key.
- M5 measurement-only: implementation và pilot đạt trong phạm vi route đã quan sát. Không đánh dấu live clarify, usage/cost, production p95 hay semantic answer correctness là hoàn tất.
- Giữ sequential routing/fallback pha A; không cần re-index Vault thật cho kết luận này.
- TechLead giữ quyết định merge và ghi nhận residual risks. Nếu tuyên bố “hoàn tất toàn plan” được hiểu là đã có percentile live cho cả ba action, evidence hiện tại không đủ cho tuyên bố đó; không dùng khuyến nghị này để ghi full live coverage.
- QA không gọi paid provider, không merge main. Kiểm automations QA: không có automation, không có monitor cần dừng.

## 9. Follow-up Action

- [ ] TechLead tích hợp báo cáo này, cập nhật trạng thái M5 “pilot đo thật đạt có giới hạn; clarify/cost chưa có evidence”, rồi quyết định merge. Không tự mở rộng paid run để làm đẹp coverage.
