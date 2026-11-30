# Kế hoạch local: chat gián đoạn và KM06

Cập nhật 30/11/2026; bổ sung định hướng mới cho báo cáo lịch sử [KM06 spike](./reports/discuss6-be-p0-km06.md), không thay đổi evidence đã ghi.

## Nguyên tắc

MyRAG chạy local cho một người. Không triển khai distributed fencing, global drain hay tách database chỉ để mở chat. Không gọi lại provider khi khởi động. Không cam kết exactly-once hoặc không mất phí trùng khi kết quả bên ngoài chưa rõ.

## Chat: lát cắt tối thiểu

- Lưu attempt trước khi bắt đầu stream; cung cấp trạng thái chưa xác định để FE cảnh báo, không nói chắc provider đã nhận request hay app đã crash.
- Người dùng tự quyết định gửi lại; đây là request mới, có thể tính phí lần nữa. Không tự retry. Kiểm crash/restart, dữ liệu hội thoại, lỗi và cạnh tranh bằng provider giả trước khi xét release chat.
- Chat release được đánh giá riêng, không mặc định sẵn sàng. Chưa coi fixture là xác nhận provider thật.

## Rebuild index: tiếp tục HOLD

Không restore hoặc overwrite SQLite vận hành. Chỉ đề xuất rebuild local-safe khi thực sự cần: staging riêng, xác minh bundle và chuyển thế hệ nguyên vẹn theo cách có thể phục hồi; thiết kế chi tiết phải phù hợp SQLite và DuckDB thực tế, kiểm crash/restart trước khi bật. Không mặc định cần orchestration nhiều thế hệ, distributed lock hay gate mọi writer. Nếu một thao tác cụ thể có thể làm mất dữ liệu, giữ thao tác đó bị chặn cho đến khi chứng minh an toàn.

Citation preview không được hiển thị như nguồn lịch sử nếu thiếu bằng chứng identity/nội dung; giữ fail-closed khi tích hợp FE. Các artifact thử nghiệm hiện chưa merge main; việc tách release chat không tự bật rebuild hoặc chứng minh citation an toàn.
