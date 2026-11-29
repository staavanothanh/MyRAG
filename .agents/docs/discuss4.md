# Thảo luận Kiến trúc #4 — Chiến lược Truy vấn Thống nhất & Các Đánh đổi Dài hạn

- **Ngày lập:** 27/11/2026
- **Trạng thái:** Bản thiết kế v4 lịch sử; hardening đã nghiệm thu có giới hạn tại `16b43b2` ngày 29/11/2026. Các mô tả hiện trạng bên dưới phản ánh thời điểm lập tài liệu, không phải toàn bộ trạng thái code mới. Theo dõi nghiệm thu hiện tại tại [technical-delivery-claude-plan.md](./technical-delivery-claude-plan.md).
- **Tham chiếu liên quan:** [discuss3.md](./discuss3.md) · [phase0-report.md](./phase0-report.md) · [ADRs](./adrs/README.md)

---

## 1. Bối cảnh & 4 Bằng chứng Thực nghiệm (`OBSERVED`)

Qua phân tích sâu theo giao thức **Fable Thinking** trên dữ liệu thực tế (`.myrag_index/myrag.sqlite` và `.myrag_index/myrag.duckdb`), hiện tượng *"sửa lỗi này lại phát sinh lỗi khác"* không phải do LLM kém, mà do **kiến trúc định tuyến bị chia làm 3 mảnh rời rạc** cộng với các ngưỡng cắt mù (`[:N]`):

1. **Ba bộ não giẫm chân nhau (Split-Brain Routing):**
   - **Não 1 (Chốt 1 — `SystemOneJudge.judge_input_gate`):** Chỉ nhận `tabular_summary[:8]` (`6QT, AANZ, AC, AI, AJ, AK, AKH, AT`) → hoàn toàn không thấy `BT2026` (vị trí `[10]` trên tổng số `38` sheets), `CPTPP`, `EV-NK`, `PL1`, `XK`...
   - **Não 2 (`QueryPlanner`):** Trước đây chỉ thấy tên file, không biết danh sách sheet bên trong file Excel; chỉ điều phối nhánh văn bản/PDF, tách rời khỏi nhánh bảng DuckDB.
   - **Não 3 (`TabularQueryEngine`):** Bỏ qua kết quả từ Não 1 & Não 2, tự chấm điểm 38 sheets bằng phép đếm từ khóa thô, cắt cứng cột ở `[:50]` (top 12) và `[:15]` (từ hạng 13).
2. **`banner` của `BT2026` vô nghĩa (`'1.0 ; 2.0'`):**
   - Khác với `AT`, `AJ` hay `EV-NK` có tiêu đề banner đầy đủ, `BT2026` (bảng Biểu thuế XNK 2026 tổng hợp lớn nhất: `19,897` dòng × `101` cột) có `banner = '1.0 ; 2.0'`. Vì thế mọi cơ chế chọn sheet chỉ dựa vào `banner` hoặc từ khóa đều đẩy `BT2026` xuống sau hạng 12, khiến `BT2026` bị cắt mất `86/101` cột thuế suất. Kết quả là LLM biết phải tra `BT2026` nhưng lại mượn nhầm tên cột của `Sheet AT` → DuckDB báo `Binder Error` → nuốt lỗi và rơi về chunk tóm tắt của `Sheet AT`.
3. **Nút thắt ngược ở Chốt 3 (`AnswerVerifier`):**
   - Dòng `row_index = 8118` (`ma_hang = '52082200'`) trong `BT2026` có **77 cột có giá trị**, tổng độ dài `summary_line` là **`1,934` ký tự** (và dùng `sql_name` thô thay vì tiêu đề cột tiếng Việt).
   - Giới hạn cắt cứng `[:1200]` ở Chốt 3 sẽ cắt mất ~40% mức thuế suất phía cuối dòng và làm Chốt 3 gắn nhầm nhãn `Cần kiểm tra lại` dù câu trả lời trích xuất hoàn toàn đúng.
4. **Hàng con phân cấp trong bảng Excel & bộ lọc SQL `REPLACE`:**
   - Nhiều dòng chi tiết trong biểu thuế có mô tả dạng `"- - Vải vân điểm, định lượng trên 100 g/m2"` phụ thuộc vào dòng cha cấp trên (ví dụ `5208 — Vải dệt thoi từ bông...`).
   - Đồng thời, `_FORBIDDEN_SQL_RE` trước đây cấm chung từ khóa `\bREPLACE\b` nên vô tình chặn luôn hàm chuỗi hợp lệ `REPLACE("col", '.', '')` trong câu `SELECT` read-only của DuckDB.

---

## 2. Kiến trúc 4 Tầng Thống nhất (Single Source of Truth per Decision)

Áp dụng nguyên tắc **Deep Modules & Clean Seams** (`codebase-design`):

| Tầng | Trách nhiệm duy nhất | Thiết kế chi tiết |
|---|---|---|
| **Tầng 0 — Chốt 1 (`SystemOne`)** | Cổng nhanh \$0 LLM phân loại 3 nhánh đầu vào | `direct` (chào hỏi/tổng quát) \| `clarify` (mơ hồ) \| `retrieve` (cần tra cứu kho). *(Giữ `route` làm fallback khi tắt `QueryPlanner`.)* |
| **Tầng 1 — Unified `QueryPlanner`** | Bộ não **Strategy** duy nhất cho toàn kho | Thấy cả `ACTIVE_FILES` lẫn `ACTIVE_SHEETS` (`sheet_name`, `row_count`, `cols`, `banner[:80]`, **6 tiêu đề cột tiêu biểu đầu tiên**). Quyết định đồng bộ `mode` (`tabular` \| `text` \| `full_doc` \| `multi_source`), `intent`, `target_files`, `target_sheets`, `searches`. |
| **Tầng 2 — Deep Executors** | Thực thi chuyên sâu không cắt mù schema | • **Tabular:** Chọn đúng `target_sheets` (1–3 sheet), truyền **100% danh sách cột**, hỗ trợ `SELECT *` & `REPLACE("col", '.', '')`, có **1× SQL Self-Repair** + log warning ra terminal, map `sql_name → header` tiếng Việt và tự lấy thêm ngữ cảnh dòng cha cho các dòng con `"- ..."`.<br>• **Text / Full-Doc / Multi-source:** Phân tách rõ `non_tabular_target_ids` để PDF/Text không bị chunk tóm tắt Excel chen ngang khi chạy `multi_source`. |
| **Tầng 3 — Budget-Aware Chốt 3** | Kiểm chứng cân bằng theo ngân sách động | Phân bổ động ngân sách tổng `~12,800` ký tự chia đều theo số trích dẫn (1 dòng Excel rộng được giữ tới `3,600` ký tự; 16 trang `full_doc` giữ `750` ký tự/trang), luôn nằm gọn dưới ngưỡng `24,576` tokens của `cloudflare/clef-flash`. |

---

## 3. Năm Điểm yếu & Đánh đổi Cần Thảo luận Sâu Sau Này

**Đối chiếu hardening ngày 29/11/2026, artifact `16b43b2`:**
- **1:** Chốt 1 thực sự gọi adapter System One; `direct` vẫn gọi model sinh câu trả lời. Telemetry route/TTFT/planner/payload có kiểm thử ba action. Pilot provider thật đạt 4/4 lượt, direct và tabular SQL mỗi route n=2; clarify chưa quan sát live, usage/cost unavailable. Giữ nối tiếp; pilot không đủ để đổi router/ngưỡng hoặc suy ra production p95.
- **2:** Đã dùng SheetRef + alias, giao scope và SQL target validation. Sheet 61 và hơn ba target có regression; catalog overflow được báo rõ, không cắt im lặng. H2 collision không tái hiện nên không đổi naming/re-index vì giả thuyết đó.
- **3:** Đã nối quét lùi có cap và ingest hai pha với `parent_row_index`; fixture, rehearsal backup/re-index/rollback và differential BT2026 trên bản sao tạm đạt. QA kiểm độc lập 720 mẫu/38 sheet, 0 sai khác. Giữ pha A cho tương thích index cũ; chưa re-index Vault thật.
- **4:** Coverage theo citation/answer/excerpt thực gửi; thiếu phủ buộc caution, kể cả full-document. Frontend legacy/partial không tự xanh. Chưa dùng map-reduce verification.
- **5:** Verifier và Inspector dùng resolver cấu trúc dựa evidence; short/range/malformed/multilingual có regression. Không thêm custom regex hoặc keyword nghiệp vụ.

**Quyết định nghiệm thu:** QA khuyến nghị READY WITH RISKS; TechLead chấp thuận merge phạm vi hardening/measurement-only. Kiểm cuối trên `16b43b2`: 216 backend test và 4 frontend test đạt; Ruff, format, mypy, frontend lint và default production build đạt. Browser desktop/dev/excerpt có evidence QA trước đó; production-build browser/PDF canvas/mobile đầy đủ chưa được kiểm. Pilot không chứng nhận live đủ mọi route hoặc production SLA/cost. Xem [progress](./progress.md) và [QA cuối](./reports/qa-m5-live-final-48bdf92.md). Các phần “Hiện trạng” sau đây là bối cảnh thiết kế lịch sử.

> [!NOTE]
> Đây là các điểm đánh đổi có chủ đích ở v4 để hệ thống ổn định, phi-miền (`ADR-05`) và chạy nhanh ngay hôm nay — nhưng cần theo dõi và quyết định hướng tối ưu ở chặng kế tiếp.

### Đánh đổi 1: Độ trễ nối tiếp (`Chốt 1 → QueryPlanner`: +1.0s đến +1.5s)
- **Hiện trạng:** Hiện `Chốt 1` chạy trước (`~1.0–1.5s`), nếu ra `retrieve` mới gọi `QueryPlanner` (`~0.8–1.5s`). Tổng thời gian trước khi bắt đầu tìm kiếm là ~2.0–3.0s.
- **Lý do chấp nhận lúc này:** Giữ cam kết \$0 LLM cho các câu `direct` / `clarify` và không phải thay đổi contract test hiện có của Chốt 1.
- **Hướng thảo luận sau:** Có thể chạy `QueryPlanner` song song suy đoán (*speculative fan-out*), hoặc gom luôn quyết định `direct / clarify / mode` vào một cổng nhanh duy nhất nếu chấp nhận gọi 1 model cho mọi lượt hỏi.

### Đánh đổi 2: Quy mô kho Excel lớn (> 60 sheets / nhiều workbook)
- **Hiện trạng:** Một file `BIEU THUE XNK` đã có `38` sheets (~900–1,200 tokens trong prompt `QueryPlanner`). Giới hạn an toàn hiện đặt `ACTIVE_SHEETS[:60]`.
- **Rủi ro tương lai:** Nếu anh đưa thêm 2–3 file Excel nữa (tổng lên `100–150` sheets), sheet nằm sau hạng 60 sẽ lại bị khuất khỏi `QueryPlanner`.
- **Hướng thảo luận sau:** Cần bước **Sheet Shortlister 2 tầng** (nhúng vector / FTS5 riêng cho catalog sheet ở SQLite hoặc tách 2 cấp: chọn File trước → liệt kê toàn bộ Sheet của các File đó ở bước sau).

### Đánh đổi 3: Ngữ cảnh phân cấp sâu trong bảng Excel (`-`, `- -`, `- - -`)
- **Hiện trạng:** Khi kết quả DuckDB trả về ít dòng (`<= 5`) có mô tả bắt đầu bằng dấu `"-"`, `TabularQueryEngine` tự tra cửa sổ `row_index ± 6` để lấy dòng cha phía trên ngay lúc query (tốn `< 2ms`).
- **Giới hạn:** Nếu một nhóm cha có hơn 6–15 dòng con liên tiếp (ví dụ một chương/nhóm mã HS 4 chữ số có 30 dòng `- -` bên dưới), cửa sổ `radius=6` chỉ thấy anh chị em cùng cấp mà chưa chạm tới dòng ông/cha đầu nhóm; đồng thời ở khâu ingest Excel (`track_a_tabular.py`), cột `parent_context` đôi khi bắt nhầm ghi chú phía trên bảng (`"NĐ 127 AD đến 04/10/23"`).
- **Hướng thảo luận sau:** Chuẩn hóa bộ suy luận `parent_context` đa cấp theo thụt lề / dấu gạch đầu dòng ngay trong Track A ingest (vẫn phi-miền, hoàn toàn dựa cấu trúc chuỗi), để `parent_context` chính xác cho mọi độ sâu.

### Đánh đổi 4: Ngân sách Token của Chốt 3 (`24,576` tokens trên `cloudflare/clef-flash`)
- **Hiện trạng:** Bằng việc chia ngân sách động (`~12,800` ký tự cho trích dẫn), cả trường hợp `1` dòng Excel siêu rộng lẫn `16` trang PDF đều không tràn ngữ cảnh Chốt 3.
- **Giới hạn:** Khi người dùng hỏi liệt kê/đếm trên tài liệu cực dài (> 40 trang) hoặc trích dẫn `> 16` trang cùng lúc, Chốt 3 vẫn chỉ kiểm tra tối đa `16` trích dẫn đầu tiên (ưu tiên trang đã được LLM nhắc tới). Nếu câu trả lời liệt kê tới 30 trang thì các trang 17..30 không được kiểm chứng sâu bởi System One.
- **Hướng thảo luận sau:** Có nên chạy Chốt 3 theo batch map-reduce song song cho các câu trả lời dài, hay thiết kế Chốt 3 ưu tiên kiểm tra đúng các trang có `code_check` nhắc số liệu?

### Đánh đổi 5: Định dạng trích dẫn đầy đủ `[Tên file | Trang X]` ở chế độ `full_doc`
- **Hiện trạng:** Dù prompt đã nêu `[ALLOWED_CITATION_FORMATS]`, LLM đôi khi vẫn có thói quen viết gọn `[Trang 5]` khi chỉ đọc 1 file duy nhất — làm bộ `code_check` đếm `cited_count = 0` và kéo điểm Chốt 3 xuống `caution` mặc dù nội dung đúng.
- **Hướng thảo luận sau:** Cân nhắc có nên giữ kiểm tra chặt bắt buộc đủ `[Tên file | Trang X]` ở cấp prompt, hay cho phép `verifier.py` chuẩn hóa hiểu `[Trang X]` là hợp lệ khi toàn bộ phiên/danh sách trích dẫn chỉ có đúng 1 tài liệu PDF duy nhất (vẫn gắn cảnh báo nếu có `>= 2` file).
