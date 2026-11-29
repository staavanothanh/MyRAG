# ADR-09: Định danh bằng chứng, ngân sách và độ phủ kiểm chứng

- **Status:** accepted (contract; implementation chưa nghiệm thu)
- **Date:** 2026-11-29
- **Spec:** [claude-discuss.md](../claude-discuss.md)
- **Delivery:** [technical-delivery-claude-plan.md](../technical-delivery-claude-plan.md)

## Bối cảnh

Tại baseline 47cfe5c, sheet được chọn theo tên trần và catalog có thể nhập nhằng giữa workbook. Verifier so khớp nhãn chuỗi, chỉ gửi tối đa 16 citation nhưng không biểu diễn phần chưa kiểm. Ngân sách nằm rải rác. Cần một nguồn sự thật ở mỗi ranh giới để tránh trả đúng số từ sai nguồn hoặc gắn nhãn kiểm chứng quá mức. Baseline backend hiện có 54 test xanh.

## Quyết định

1. `SheetRef` là frozen dataclass `(file_id, sheet_name)`. Khóa catalog không được ghi đè. ID `S1..Sn` chỉ là alias trong adapter LLM; từ chối ID không biết. Chấp nhận tên cũ chỉ khi duy nhất. Scope thực thi là giao scope người dùng và target file của planner; rỗng hoặc mơ hồ phải hỏi lại.
2. Gom ngân sách vào `RetrievalBudget`. Mọi rút gọn inventory phải được biểu diễn bằng `truncated`; không dùng cắt 60 sheet im lặng. Luôn giữ toàn bộ cột của sheet đã chọn. Chưa bật vector/FTS shortlister nếu chưa đủ điều kiện.
3. Dùng `CitationRef` và resolver chung cho verifier/Inspector, trả `Resolved | Ambiguous | Invalid`, chỉ từ evidence của lượt hiện tại. Nhãn thiếu file chỉ resolve khi duy nhất một PDF phù hợp. Dải trang phải nằm trọn trong bằng chứng, kiểm bằng khoảng thay vì bung range. API resolve không cấp quyền đọc tài liệu.
4. SSE verification chỉ thêm `coverage`: `checked`, `total`, `answer_checked_chars`, `answer_total_chars`. checked/total tính citation được gửi đầy đủ cho kiểm ngữ nghĩa; excerpt bị cắt không được tính đầy đủ. `verified` đòi phủ đủ cả citation và câu trả lời, đồng thời các kiểm tra rủi ro/nguồn đều đạt. Trạng thái wire giữ `verified|caution` để tương thích; UI phân biệt partial và caution. Payload cũ thiếu coverage không được suy ra phủ toàn phần.
5. Mọi citation kiểm vị trí bằng code; model chỉ kiểm sâu trong ngân sách, ưu tiên claim có số liệu. Lỗi System One vẫn fail-loud. Ba vai trò model/provider vẫn tách biệt.

## Phương án không chọn

- Ghép chuỗi `file::sheet`: delimiter có thể xuất hiện trong tên, vẫn phải parse và khó chứng minh đúng.
- Một workbook mỗi truy vấn: phá use case multi_source.
- Chỉ ép prompt hoặc nới regex citation: không loại được dải sai hoặc nhập nhằng nhiều file.
- Nâng token budget hoặc map-reduce ngay: chưa có golden eval/số đo đủ để chứng minh lợi ích.

## Hệ quả, rollout và rollback

- Thay đổi contract nội bộ target_sheets; test cũ chỉ được điều chỉnh khi ngữ nghĩa mới có regression test tương ứng. SSE chỉ thêm trường.
- Không quyết định đổi tên bảng DuckDB trước kill-test H2. Source hiện có hash rel_path nên phải kiểm thay vì suy đoán cần migration.
- Phân cấp pha B lưu parent_row_index, có re-index và differential test với pha A. Không chạy migration/re-index DB thật trong nhánh worker. Backup SQLite/DuckDB và thử rollback trên bản sao trước rollout.
- Hai worktree X/Y tách ownership; tích hợp X trước Y, sau đó acceptance QA và toàn bộ quality gates.
- Chưa đổi router nối tiếp, chưa chốt ngưỡng tối ưu; quyết định sau số đo thật.
