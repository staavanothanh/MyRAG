# Architecture Decision Records (ADRs) — MyRAG

Danh mục các quyết định kiến trúc nền tảng (hard-to-reverse) đã chốt cho **MyRAG**. Toàn bộ đặc tả module, giao diện và tiêu chí kiểm thử xem tại [discuss3.md](../discuss3.md); bản đồ tài liệu chung xem tại [README.md](../README.md).

| Mã | Tên quyết định | Trạng thái | Ngày | Tóm tắt |
|---|---|---|---|---|
| [ADR-01](./0001-reuse-scope-from-open-notebook.md) | Phạm vi Tái sử dụng từ Open Notebook | `accepted` | 2026-11-25 | Chỉ tái sử dụng có chọn lọc `ai/`, credential encryption, FastAPI middleware và frontend Settings/Design Tokens. |
| [ADR-02](./0002-sqlite-duckdb-in-process-storage.md) | Thay SurrealDB bằng `SQLite + DuckDB` In-Process | `accepted` | 2026-11-25 | Loại bỏ SurrealDB; dùng `SQLite (FTS5 + sqlite-vec) + DuckDB` 1 tiến trình với 2 thư mục `MYRAG_VAULT_DIR` và `.myrag_index/`. |
| [ADR-03](./0003-openrouter-unified-model-stack.md) | Bộ 3 Model tách độc lập `API_KEY` + `BASE_URL` | `accepted` | 2026-11-26 | Tách riêng `LLM_*`, `DECISION_MODEL_*`, `EMBEDDING_MODEL_*` (mặc định OpenRouter: `deepseek-v4.1-flash-1017`, `clef-flash` 24.6K, `bge-m3` 1024d). |
| [ADR-04](./0004-local-folder-first-and-gdrive-mirror.md) | Local-Folder-First & Đồng bộ Google Drive Một Chiều | `accepted` | 2026-11-25 | Google Drive mirror một chiều vào Local Vault; mọi bước hash, index và conflict chạy hoàn toàn trên local. |
| [ADR-05](./0005-domain-language-template-agnostic-core.md) | Lõi Phi-Miền, Đa Ngôn Ngữ & Không Phụ Thuộc Template | `accepted` | 2026-11-25 | Cấm hard-code miền/template; `FTS5 unicode61 + đ→d` kết hợp `trigram` CJK; bảng/cây/citation suy luận động. |
| [ADR-06](./0006-budget-quota-paid-default-free-optional.md) | Ngân sách, Quota & Phân tầng Model | `accepted` | 2026-11-25 | Trả phí làm mặc định cho ingestion/chat/eval; tier `:free` chỉ là tùy chọn opt-in; log chi phí vào `usage_ledger`. |
| [ADR-07](./0007-privacy-boundary-local-storage-cloud-inference.md) | Ranh giới Quyền riêng tư (Local Storage / Cloud Inference) | `accepted` | 2026-11-25 | Dữ liệu gốc lưu 100% cục bộ, suy luận đi qua HTTPS OpenRouter; hỗ trợ loại trừ file mật và mở đường local Ollama. |
| [ADR-08](./0008-clean-core-package-vs-fork-strip.md) | Clean Core Package `myrag/`, Reset Git & Dọn Dẹp ONB | `accepted` | 2026-11-26 | Dựng package `myrag/` sạch, reset `.git` mới (giữ MIT notice), dọn ONB theo 3 nhịp `1A→1C`, cập nhật `AGENTS.md`. |
| [ADR-09](./0009-evidence-identity-budget-coverage.md) | Định danh bằng chứng, ngân sách và độ phủ kiểm chứng | `accepted` (contract) | 2026-11-29 | SheetRef, RetrievalBudget, resolver chung và coverage trung thực; implementation chưa nghiệm thu. |
