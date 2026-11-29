# Backend M5 runner — 2026-11-29

Base `05db56064dd5653a6bef6f406ab168447ad01c9f`, worktree `claude-x`. Không gọi provider trong công việc chuẩn bị. Không dùng Vault/index thật, không đọc dotenv, không push/main.

## Sử dụng

Chạy foreground từ worktree với `PYTHONPATH` trỏ worktree, Python tại `D:/Learning_Programing/my-project/MyRAG/.venv/Scripts/python.exe`:

```powershell
$env:PYTHONPATH = (Get-Location).Path
$py = 'D:/Learning_Programing/my-project/MyRAG/.venv/Scripts/python.exe'
& $py -m scripts.benchmarks.rag_live
# Chỉ khi đã xuất cấu hình từng role, hiểu và chấp nhận chi phí provider:
& $py -m scripts.benchmarks.rag_live --live --repeats 5
```

Cần export riêng `LLM_API_KEY`, `LLM_BASE_URL`, `MYRAG_LLM_MODEL`, `DECISION_MODEL_API_KEY`, `DECISION_MODEL_BASE_URL`, `MYRAG_SYSTEM_ONE_MODEL`, `EMBEDDING_MODEL_API_KEY`, `EMBEDDING_MODEL_BASE_URL`, `MYRAG_EMBEDDING_MODEL`, `MYRAG_EMBEDDING_DIM` (schema SQLite hiện cố định 1024). Không in giá trị. Truyền settings bằng `model_construct` không nạp sources `.env` hay các setting môi trường khác. Không dùng `get_settings` mặc định. Mặc định dry-run exit 0; live thiếu điều kiện exit 2, lỗi/partial exit 1. `--repeats` 1..25; mỗi vòng bốn câu fixture và một lần ingest trước vòng; live có thể mất phí ngay từ ingest. Fixture workbook, SQLite, DuckDB, Vault nằm trong temp và tự dọn. Logs bị tắt vì adapters có thể ghi response thô; chỉ in JSON aggregate an toàn, không chứa prompt/answer/document/secret.

Nhóm theo executed action/route; có số mẫu, p50/p95 duration và TTFT (chỉ completed và TTFT thực có), planner duration p50/p95 và số mẫu duration (chỉ completed, thiếu giữ null), planner calls/wasted, citation count/bytes, số failure và missing trace; null nếu thiếu số liệu, nhãn small_sample khi completed <20, chot1 riêng. Quan sát trace thực, không ép route hay giả lập; nếu missing/failed không exit 0. `usage` và `cost` là `unavailable`: adapter hiện không expose usage/giá. Các câu và dữ liệu là tổng hợp, không đại diện phân phối production; ngay cả live provider không bảo đảm đủ direct/clarify/retrieve. Thiếu route/số mẫu hoặc thiếu usage là blocker cho phân tích tương ứng, không coi dry-run/fake là live evidence; TTFT không có là null. Không có định giá/cost ước đoán, không xác nhận M5 đạt cho đến khi TechLead đánh giá trace đủ và phù hợp đặc tả.

## Validation

- Lịch sử trước rename: `python scripts/m5_live_runner.py`: exit 0, dry-run, không network.
- `pytest tests/test_m5_live_runner.py tests/test_m5_runner_integration.py tests/rag/test_route_metrics.py tests/rag/test_route_stream_metrics.py -q --tb=short`: exit 0, 14 passed, 1 warning, 3.65s. Test wiring chỉ dùng fake adapters, không phải live evidence.
- `pytest tests/ -q --tb=short`: exit 0, 209 passed, 1 warning, 78.16s.
- Lịch sử trước rename: `ruff check myrag tests scripts/m5_live_runner.py`: exit 0; `ruff format --check` ba file mới: exit 0; `mypy myrag`: exit 0, 55 files.
- Layout hiện hành: runner `scripts/benchmarks/rag_live.py`; tests `tests/benchmarks/test_rag_live.py`, `tests/benchmarks/test_rag_live_integration.py`; acceptance `tests/acceptance/test_rag_live_audit.py`.
- Offline test chặn network và Settings init, phân biệt role, failure/redaction và missing/sample. Kiểm `--live` thiếu biến dùng environment giả trong unit test, không chạy live thật.
- Đã đọc source worktree; CBM chỉ index gốc, không coi graph là source worktree. Coverage graph gốc các path config/container/chat/metrics/embedder no_recorded_issue tại generation 2026-11-29T11:31:49Z, không chứng minh graph đầy đủ.

## Gate mở

Không có số đo live/provider và không có usage/price. Chưa xác thực credential, endpoint hay model ngoài process. Không chứng minh production latency/cost, BT2026 hoặc release readiness. Cần TechLead chạy thật khi cấu hình hợp lệ, đánh giá route và cỡ mẫu; riêng differential BT2026 vẫn chờ mẫu phù hợp.
