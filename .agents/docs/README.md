# Tài liệu Nghiên cứu & Thiết kế Kiến trúc (`.agents/docs`)

## 🗺️ Bản đồ tài liệu (Document Map)

| Tài liệu | Trọng tâm | Vai trò |
| --- | --- | --- |
| **[discuss3.md](./discuss3.md)** | **Kiến trúc & Spec chính thức cho MyRAG (Source of Truth)** | **Tài liệu chốt kiến trúc**: gói sạch `myrag/` trên `SQLite (FTS5 dual + sqlite-vec) + DuckDB`, cấu hình tách 3 cặp `*_API_KEY` + `*_BASE_URL` theo vai trò (`deepseek/deepseek-v4.1-flash-1017`, `baai/bge-m3`, `cloudflare/clef-flash` 24.6K ctx, mặc định OpenRouter), tiêu chí Phase 0 và lộ trình Minimal Vertical Slice. |
| **[adrs/README.md](./adrs/README.md)** | **Architecture Decision Records (`ADR-01`..`ADR-08`)** | Thư mục chứa 8 quyết định kiến trúc nền tảng tách riêng: phạm vi tái sử dụng ONB, `SQLite + DuckDB`, tách cấu hình 3 vai trò model/provider, Local-First/GDrive, lõi phi-miền, ngân sách/quota, ranh giới privacy và chiến lược `myrag/`. |
| [phase0-report.md](./phase0-report.md) | **Kết quả thực nghiệm Phase 0 (`5/5 PASS`)** | Tổng hợp số đo thực tế trên Windows & OpenRouter (`0a` `clef-flash` 100%, `0b` OCR `TT33` \$0.031, `0c` DuckDB 22.83s & 10/10 SQL, `0d` FTS5+`sqlite-vec`, `0e` Baseline 65% → System One 100%). |
| [claude-discuss.md](./claude-discuss.md) | **Kế hoạch hardening năm đánh đổi v4** | M0–M6: định danh sheet, citation resolver, phân cấp Excel, coverage Chốt 3, telemetry; phân biệt triển khai ngay và tối ưu có điều kiện. |
| [km06-local-plan.md](./km06-local-plan.md) | **Kế hoạch local gọn cho chat gián đoạn và rebuild** | Tách gate release chat khỏi rebuild; không tự retry provider, giữ rebuild HOLD. |
| [discuss4.md](./discuss4.md) | **Unified Strategy v4 và năm đánh đổi** | Lõi đã có ở commit `1519553`; không đồng nghĩa các đánh đổi đã được nghiệm thu. |
| [discuss5.md](./discuss5.md) | **Định hướng UX** | Đối chiếu các commit UI `cff11b0`, `65397de`, `47cfe5c` và kiểm thử thực tế. |
| [progress.md](./progress.md) | **Tiến độ và bằng chứng kiểm thử** | Baseline backend ngày 29/11/2026: 54 test, ruff và mypy xanh. |
| [technical-delivery-claude-plan.md](./technical-delivery-claude-plan.md) | **Kế hoạch thực thi Technical** | Ownership BE/FE/QA, worktree, contract, quality gate và ranh giới migration. |
| [rag-system-one-integration.md](./rag-system-one-integration.md) | **Nền tảng kỹ thuật System One trong RAG** | Tổng hợp nghiên cứu, kiểm chứng tài liệu (TypeSafe docs, arXiv, thực nghiệm cộng đồng), nguyên lý hoạt động, 7 design pattern, benchmark chi phí & độ trễ. |
| [discuss.md](./discuss.md) | **Hiện trạng kiến trúc Open Notebook** | Phân tích 2 luồng cốt lõi của ONB: `Chat` (chưa có RAG/search) và `Ask` (pipeline vector search đa bước), đặt vấn đề và cơ hội cải tiến khi fork. |
| [discuss2.md](./discuss2.md) | **Blueprint nghiên cứu System One** | Vai trò Jev và các điểm tích hợp đề xuất ban đầu. Xem [discuss3.md](./discuss3.md) và [adrs/](./adrs/README.md) cho quyết định, phạm vi và lộ trình đã chốt. |
| [pageindex-report.md](./pageindex-report.md) | **Nghiên cứu PageIndex** | Cách truy xuất theo cây mục/trang, lợi ích, giới hạn và chi phí; không thay cho kiểm chứng adapter trên MyRAG. |

## 🏛️ Danh mục nhanh ADRs ([./adrs/](./adrs/README.md))

- [ADR-01](./adrs/0001-reuse-scope-from-open-notebook.md): Phạm vi tái sử dụng từ Open Notebook
- [ADR-02](./adrs/0002-sqlite-duckdb-in-process-storage.md): Thay SurrealDB bằng `SQLite (FTS5 + sqlite-vec) + DuckDB` In-Process
- [ADR-03](./adrs/0003-openrouter-unified-model-stack.md): Bộ 3 Model tách độc lập `API_KEY` + `BASE_URL` theo vai trò (mặc định OpenRouter)
- [ADR-04](./adrs/0004-local-folder-first-and-gdrive-mirror.md): Local-Folder-First & Đồng bộ Google Drive một chiều
- [ADR-05](./adrs/0005-domain-language-template-agnostic-core.md): Lõi phi-miền, đa ngôn ngữ & không phụ thuộc template
- [ADR-06](./adrs/0006-budget-quota-paid-default-free-optional.md): Ngân sách, Quota & Phân tầng Model (Paid Default, Free Optional)
- [ADR-07](./adrs/0007-privacy-boundary-local-storage-cloud-inference.md): Ranh giới Quyền riêng tư (Local Storage / Cloud Inference)
- [ADR-08](./adrs/0008-clean-core-package-vs-fork-strip.md): Clean Core Package `myrag/` + Selective Reuse thay vì Fork-Strip mù

## 📂 Dữ liệu mẫu kiểm chứng ([../data/](../data/))

> **Lưu ý:** Các file dưới đây chỉ là **mẫu kiểm thử cấu trúc (structural stress-test fixtures)**; kiến trúc MyRAG được thiết kế **phi-miền, đa ngôn ngữ và không phụ thuộc template** (xem [ADR-05](./adrs/0005-domain-language-template-agnostic-core.md)).

- `BIEU THUE XNK 2026.04.05 up.xlsx` (~33.4 MB nén / ~260.5 MB XML, 38 sheets): Mẫu bảng tính kích thước lớn nhiều sheet (benchmark cho Track A — DuckDB).
- `TT33_2026_TT-BCT- kiểm tra chất lượng.pdf` (~11.3 MB, 71 trang scan 100%): Mẫu PDF scan dài không có text layer (benchmark cho Track B — Vision OCR + Tree Index).
- `02- 24.07.23 - Quy dinh cua cac thi truong RCEP & EU.pdf` (~2.8 MB, 23 trang, 76 ảnh nhúng): Mẫu tài liệu slide nhiều biểu đồ/ảnh (benchmark cho Track B — Image Screening + Chart Extraction).

## 🧭 Đợt thực thi hiện tại (29/11/2026)

1. Phase 0–4 đã có lịch sử triển khai; baseline hiện tại là `47cfe5c`, không khởi động lại Phase 1.
2. Thực hiện [claude-discuss.md](./claude-discuss.md) theo [kế hoạch Technical](./technical-delivery-claude-plan.md), giữ kiến trúc nền của discuss3 và các invariant của ADR-01..09.
3. Chỉ kết luận hoàn tất khi nghiệm thu từng mốc, kiểm thử tích hợp và rollout/rollback có bằng chứng. Các tối ưu gated không tự động nằm trong phạm vi triển khai ngay.
