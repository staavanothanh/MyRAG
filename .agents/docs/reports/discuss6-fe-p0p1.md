# Báo cáo triển khai Frontend Discuss #6 (KM03 P0 + KM07 P2 UX Prep)

- **Branch:** `feature/discuss6-fe-p0p1` (base `main` tại `b1efd1c`)
- **Worktree:** `D:/Learning_Programing/my-project/MyRAG/.agents/worktrees/discuss6-fe-p0p1`
- **Commit code/test:** `4641f0a` (`4641f0a8881a7334b4b58bc18e37e9074ceca28a`)
- **Spec tham chiếu:** [discuss6.md](../discuss6.md) (§4, §6, §13.1 KM03/KM07, §13.3, §13.4) · [AGENTS.md](../../../AGENTS.md) · [taste-skill](../../skills/taste-skill/SKILL.md)

---

## 1. Kết quả đã thực hiện độc lập (KM03 + KM07)

- **KM03 (Gói A — Trạng thái kho trung thực & kiểm tra theo focus):**
  - Thêm [knowledgeMaintenance.ts](../../../frontend/src/lib/knowledgeMaintenance.ts) chứa pure reducer `deriveVaultStatusDisplay`, `shouldCheckDiffOnFocus`, `formatSyncProgressLabel`, `formatLocalTimeShort` và state model KM07 `getTroubleshootFlowState`.
  - Phân tách độc lập chiều **Kiểm tra thư mục** (`unknown`, `checking`, `changed`, `observed_clean`, `error`) với chiều **Độ sẵn sàng dữ liệu** (`unknown`, `empty_unindexed`, `running`, `partial_errors`, `unsupported_only`, `failed`, `ready`) và **Số mâu thuẫn cần xem** (`pendingConflictsCount`), **không gộp chung một badge và không hiện xanh giả** khi chưa kiểm tra, có file lỗi hoặc có lỗi truy cập thư mục.
  - Khi `pending_changes === 0`, UI chỉ ghi *"Không thấy thay đổi tại lần kiểm tra lúc HH:mm"* kèm *"Cập nhật kho thành công gần nhất lúc HH:mm"*, không khẳng định *"đã cập nhật hết"*.
  - Cập nhật [VaultSidebar.tsx](../../../frontend/src/components/VaultSidebar.tsx) và [page.tsx](../../../frontend/src/app/page.tsx):
    - Giữ **1 nút chính** ở khối kho (`Cập nhật kho tài liệu`), tách biệt nút `Mâu thuẫn` (cảnh báo nổi bật khi >0), và cụm thao tác phụ `Kiểm tra thay đổi` / `Chi tiết cập nhật` / `Khắc phục sự cố`.
    - Bổ sung listener `focus` / `visibilitychange` dùng `shouldCheckDiffOnFocus` với cooldown tối thiểu 5 phút (`FOCUS_RECHECK_COOLDOWN_MS`), chỉ gọi read-only `GET /api/conflicts/pending-diff`, gộp theo single-flight (`!isCheckingDiff && !isSyncRunning`), tuyệt đối không gọi model hoặc auto-sync.
    - Hiển thị tiến độ theo giai đoạn và `processed_files/total_files`; không vẽ % khi `total_files <= 0`. Kết quả sync có lỗi tài liệu phát toast cảnh báo một phần và giữ trạng thái `partial_errors` bền vững trên panel.
    - Thông tin kỹ thuật (`job_id`, stack/error text) được thu gọn trong mục `Chi tiết kỹ thuật`; giao diện mặc định không dùng từ `index`, `reindex`, `embedding`, `hash`, `fingerprint`, `generation` hay `job_id`.
- **KM07 (Gói C — UX chuẩn bị tại `Cài đặt → Khắc phục sự cố`, không bật rebuild giả):**
  - Thêm [TroubleshootPanel.tsx](../../../frontend/src/components/TroubleshootPanel.tsx) và tích hợp tab `Khắc phục sự cố` vào [SettingsDialog.tsx](../../../frontend/src/components/SettingsDialog.tsx) (`initialTab?: SettingsTab`, mở thẳng từ nút `Khắc phục sự cố` trên sidebar).
  - Hiển thị giải thích rõ: đọc lại toàn kho, file gốc không đổi, giữ bản tìm kiếm hiện tại đến khi bản mới sẵn sàng, cảnh báo tạm ngừng gửi câu hỏi mới trong khi chạy, và ghi minh bạch **"Chưa ước tính được chi phí"** / **"Chưa ước tính được thời gian"** khi backend chưa có dữ liệu ước tính.
  - Nút **Bắt đầu sửa dữ liệu tìm kiếm** bị khóa (`disabled`, `actionEnabled: false`) kèm giải thích chờ máy chủ hoàn tất kiểm chứng an toàn (`KM09–10`); **tuyệt đối không giả lập rebuild hay báo thành công giả**.
- Giữ nguyên toàn bộ luồng chat, streaming SSE, `CitationInspector`, resolver và scope chọn tài liệu trong [ChatWorkspace.tsx](../../../frontend/src/components/ChatWorkspace.tsx).

---

## 2. Tuân thủ `taste-skill` theo `discuss6.md` §13.3

- **Đã áp dụng từ [SKILL.md](../../skills/taste-skill/SKILL.md) và các reference (`copy.md`, `system.md`, `motion.md`, `layout-v4.md`):**
  - *Plain copy:* Ngôn ngữ tự nhiên dễ hiểu với người không rành RAG; giữ nút chính theo động từ + đối tượng (`Cập nhật kho tài liệu`, `Kiểm tra thay đổi`, `Bắt đầu sửa dữ liệu tìm kiếm`); giữ nguyên giọng Quiet Green (`globals.css`), viền mảnh, bán kính 4–5 px, không dùng màu tím/lavender.
  - *One primary action / visual clarity:* Tách 1 nút chính trên mỗi vùng; không dùng màu xanh khi trạng thái `unknown`/`partial`/`error`; luôn đi kèm icon phân biệt trạng thái.
  - *Motion & Accessibility:* Giữ `motion-reduce:animate-none` / `motion-reduce:transition-none`, vòng focus bàn phím `focus-visible:ring-2`, vùng chạm >=44px trên mobile cho các nút hành động chính/header (`h-11`), `aria-live="polite"` súc tích trên khối trạng thái, `role="tablist"`/`aria-selected`/`aria-expanded`, `break-words`/`truncate` chống tràn ngang với tên tệp tiếng Việt dài.
- **Không áp dụng (ngoại lệ hợp lệ cho màn hình tiện ích theo §13.3):**
  - Không chuyển sang Next.js `output: 'export'` static export, không thêm hero/shader/WebGL/ảnh stock quảng cáo, không áp rhythm cuộn 1-section-per-screen của landing page hay chạy CLI browser gate dành riêng cho landing HTML.

---

## 3. Contract Backend cần BE hoàn tất trước khi gỡ phụ thuộc

Hiện FE chỉ đọc các endpoint baseline `b1efd1c` (`/api/vault/tree`, `/api/conflicts/pending-diff`, `/api/vault/sync/start`, `/api/vault/sync/status`, `/api/conflicts`). FE không giả lập contract chưa có; các điểm sau đang chờ BE:

1. **Gói A (KM01–02 — Inspection & Job Completeness):**
   - Bổ sung endpoint hoặc trường kiểm tra kho (`inspect`): `last_checked_at`, `last_successful_sync_at`, `scan_completeness` (`"complete" | "incomplete" | "failed"`), `scan_error_reason`, `health_status` (`"healthy" | "unknown" | "partial" | "needs_repair" | "incompatible"`), `compatibility_blocked_reason`, danh sách `failed_files[]` (cho phép thử lại kể cả khi SHA-256 không đổi) và `unsupported_files[]`.
   - Bổ sung trường job durable trên `/api/vault/sync/status`: `outcome` (`"completed" | "completed_with_errors" | "failed" | "cancelled" | "interrupted"`), `started_at`, `finished_at` giữ bền vững qua restart máy chủ.
2. **Gói B (KM04–05 — Queue Mâu thuẫn & Tác động toàn tài liệu):**
   - `/api/conflicts` / `scan` trả `coverage` (`scanned_items`, `total_pending`, `incomplete`, `stale_count`) và thông báo chi tiết lỗi System One typed thay vì im lặng.
3. **Gói C (KM06 Spike + KM08–10 — Rebuild an toàn trước khi bật KM11):**
   - `GET/POST` lập plan (`plan_id`, `source_snapshot`, `estimated_bytes`, `estimated_cost_usd | null`, `estimated_duration_sec | null`, `expires_at`, preflight disk/model block).
   - `POST` start (202 với `idempotency_key`), `GET` status theo 4 pha (`preparing`, `reading`, `verifying`, `switching` + `can_cancel`), `POST` cancel, `POST` restore/recovery, và cờ `maintenance_locked` để FE vô hiệu hóa nút gửi câu hỏi trong khi giữ draft ở client.

---

## 4. Bằng chứng kiểm tra (cwd `discuss6-fe-p0p1/frontend`, dùng `node_modules` junction local)

| Check | Command | Exit Code | Evidence |
|---|---|---|---|
| Unit tests (Verification + KM03/KM07) | `node --test tests/verification.test.mjs tests/knowledgeMaintenance.test.mjs` | `0` | `12 passed, 0 failed` (8 test mới cho KM03/KM07 + 4 test `verification.ts`) |
| ESLint | `npm run lint` (`eslint src/`) | `0` | Không lỗi/cảnh báo |
| TypeScript check | `./node_modules/.bin/tsc --noEmit` | `0` | Không lỗi kiểu dữ liệu |
| Production build (worktree webpack) | `./node_modules/.bin/next build --webpack` | `0` | `Compiled successfully in 16.1s`, `Finished TypeScript in 6.0s`, `Generating static pages (5/5)`, routes `/`, `/_not-found`, `/api/chat/stream` |

*(Ghi chú: chạy `next build` bằng `--webpack` vì `frontend/node_modules` trong worktree là NTFS junction sang repo gốc; chưa chạy `npm run build` Turbopack trên gốc hoặc live backend/E2E.)*

---

## 5. Danh sách AC chưa xác minh & Blocker bàn giao

- **AC01, AC03 (một phần UI/logic):** Đã khóa bằng unit test cho state reducer & không xanh giả (`PASS` unit); **chưa xác minh** bằng integration BE thật và Browser E2E.
- **AC13 (job/lỗi bền vững sau refresh/restart):** FE đọc lại `/api/vault/sync/status` khi tải trang, nhưng **NOT VERIFIED** end-to-end vì backend baseline chưa giữ đầy đủ `completed_with_errors` / `interrupted` durable across restart (phụ thuộc KM02).
- **AC14 (Usability 5 người đại diện non-tech):** **NOT VERIFIED** (cần QA tổ chức sau khi có build/fixture đủ P0/P2).
- **AC15 (Keyboard, focus, contrast, 320/390/768/1024/1440 px, reduced motion):** Đã thiết kế class đáp ứng, nhưng **NOT VERIFIED** bằng headless/real browser render & screenshot review (cần backend + Playwright/browser E2E sau tích hợp).
- **AC16, AC23 (Unknown cost/time & focus 5-min throttle):** Logic pure functions đạt unit test (`PASS`), nhưng **NOT VERIFIED** với BE `inspect/plan` thật (`KM01`, `KM09`).
- **AC06–10, AC17–20, AC24–27 (Gói B/C rebuild, maintenance lock, recovery):** **BLOCKED** — nút rebuild vẫn khóa có chủ đích cho đến khi BE hoàn tất KM06 spike, ADR và KM08–10. Không claim an toàn release hay rebuild.
