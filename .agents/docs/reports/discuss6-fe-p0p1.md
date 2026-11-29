# Báo cáo triển khai Frontend Discuss #6 (KM03 P0 + Tích hợp Contract BE `cc4eb3c` + KM07 P2 UX Prep)

- **Branch:** `feature/discuss6-fe-p0p1` (base `main` tại `b1efd1c`)
- **Worktree:** `D:/Learning_Programing/my-project/MyRAG/.agents/worktrees/discuss6-fe-p0p1`
- **Commit code/test:**
  - `4641f0a`: `feat(fe): implement KM03 honest vault status and KM07 troubleshoot UX prep`
  - `fd89d70` (`fd89d702af7a02b8e4321b3089afef46f38c4e35`): `feat(fe): integrate P0 GET/POST /api/vault/inspect and sync outcomes`
- **BE Commit đã đối chiếu (read-only từ `discuss6-be-p0p1`):** `cc4eb3c` (không merge/cherry-pick vào nhánh FE)
- **Spec tham chiếu:** [discuss6.md](../discuss6.md) (§4, §6, §13.1 KM03/KM07, §13.3, §13.4) · [AGENTS.md](../../../AGENTS.md) · [taste-skill](../../skills/taste-skill/SKILL.md)

---

## 1. Kết quả đã thực hiện (KM03 + Tích hợp P0 BE + KM07 UX Prep)

- **Tích hợp contract P0 từ BE `cc4eb3c` trong [api.ts](../../../frontend/src/lib/api.ts), [knowledgeMaintenance.ts](../../../frontend/src/lib/knowledgeMaintenance.ts), [VaultSidebar.tsx](../../../frontend/src/components/VaultSidebar.tsx) và [page.tsx](../../../frontend/src/app/page.tsx):**
  - Bổ sung type `InspectionFileError`, `KnowledgeInspectionResponse`, `SyncResponse.scan_complete?: boolean | null`, `SyncResponse.outcome?: string | null` và trạng thái `"completed_with_errors"` trong `SyncJobStatusResponse.status`.
  - Kết nối `GET /api/vault/inspect` (`getVaultInspection`) để đọc `last_inspection` đã lưu trên server (xử lý trung thực `null` khi chưa kiểm tra lần nào -> `unknown`), và `POST /api/vault/inspect` (`inspectVault`) cho kiểm tra read-only khi: (1) chưa từng inspect hoặc snapshot cũ >= 5 phút sau khi tải `GET`, (2) `focus`/`visibilitychange` qua `shouldCheckDiffOnFocus` (>= 5 phút cooldown, single-flight), (3) bấm nút **Kiểm tra thay đổi**, và (4) sau khi job đồng bộ kết thúc. Tuyệt đối **không auto-sync** và **không gọi AI model** khi inspect.
  - Huỷ query `GET /api/vault/inspect` đang bay trong `onMutate` của `inspectMutation` để tránh `GET` cũ ghi đè kết quả `POST` mới nhất; dẫn xuất banner cảnh báo trong `ConflictDialog` từ snapshot `inspection` khi `scan_complete && pending_changes !== null`.
  - Xử lý đầy đủ các trạng thái trung thực trong `deriveVaultStatusDisplay`:
    - `inspection === null` -> `unknown` (`neutral`), yêu cầu kiểm tra, không hiện xanh giả.
    - `root_accessible === false` / lỗi HTTP -> `error` (`destructive`), giữ thông báo lỗi truy cập thư mục trong `Chi tiết kỹ thuật`.
    - `!scan_complete` hoặc `pending_changes === null` -> `partial` (`warn`), không bao giờ coi là `0 thay đổi` hay `ok`; hiển thị `scanSkippedPaths` trong `Chi tiết cập nhật`.
    - `SyncJobStatusResponse.status === "completed_with_errors"` hoặc `result.outcome === "completed_with_errors"` hoặc `result.scan_complete === false` (kể cả khi `result.errors` rỗng) -> `partial_errors` (`warn`) và phát `toast.warning`, không bao giờ báo thành công xanh.
    - `status === "failed"` với `phase === "cancelled"` (`"Interrupted by server shutdown"`) -> `failed` (`destructive`) với thông điệp rõ ràng *"Lần cập nhật gần nhất bị gián đoạn trước khi hoàn tất"* và toast lỗi gián đoạn.
    - `file_errors` & `unsupported` -> hiển thị số lượng + tối đa 3 đường dẫn đầu trong `Chi tiết cập nhật`.
    - Các chiều BE trả `"unknown"` (`integrity`, `compatibility`, `conflict_coverage`) được gom vào `unknownDimensions` và hiển thị trung thực trong vùng thu gọn `Chi tiết kỹ thuật`, không dùng thuật ngữ kỹ thuật trên màn hình mặc định.
- **KM07 (Gói C — UX chuẩn bị tại `Cài đặt → Khắc phục sự cố`, tiếp tục khóa rebuild):**
  - [TroubleshootPanel.tsx](../../../frontend/src/components/TroubleshootPanel.tsx) và tab `Khắc phục sự cố` trong [SettingsDialog.tsx](../../../frontend/src/components/SettingsDialog.tsx) vẫn khóa nút **Bắt đầu sửa dữ liệu tìm kiếm** (`actionEnabled: false`, `maintenanceContractReady = false`) vì `cc4eb3c` chưa có `generation` và các endpoint rebuild `KM06/KM08–10`; hiển thị **"Chưa ước tính được chi phí"** / **"Chưa ước tính được thời gian"** và không hứa hẹn sai về bảo toàn dữ liệu khi chưa có contract xác minh.
- **Không đụng chạm** luồng chat/SSE/citations/resolver trong [ChatWorkspace.tsx](../../../frontend/src/components/ChatWorkspace.tsx).

---

## 2. Tuân thủ `taste-skill` theo `discuss6.md` §13.3

- **Áp dụng:** ngôn ngữ đời thường không dùng jargon (`index`, `reindex`, `embedding`, `hash`, `fingerprint`, `generation`, `job_id`, `sqlite`, `duckdb`) ở thông điệp chính; giữ **1 nút chính** ở khối kho (`Cập nhật kho tài liệu`), icon phân biệt trạng thái cùng `aria-live="polite"`, `motion-reduce:animate-none` / `motion-reduce:transition-none`, `focus-visible:ring-2`, vùng chạm >=44px trên mobile (`h-11`), chống tràn ngang (`break-words`/`truncate`).
- **Ngoại lệ giữ nguyên theo §13.3:** không ép landing `output: 'export'`, hero, shader hay stock image cho màn hình tiện ích ứng dụng.

---

## 3. Sai lệch & Giao diện Backend chưa ổn định (đối chiếu `cc4eb3c` vs `discuss6.md`)

1. **`integrity`, `compatibility`, `conflict_coverage` vẫn hard-code `"unknown"` và `generation: None`** (`myrag/ingest/knowledge_maintenance.py:58-61`): FE chỉ hiển thị trạng thái quan sát được của thư mục + sync gần nhất và ghi nhận `unknownDimensions` trong `Chi tiết kỹ thuật`, không khẳng định đã kiểm tra toàn vẹn DB hay độ phủ mâu thuẫn.
2. **Hành vi `pending_changes = None` và `deleted = []` khi `scan_complete = False`** (`knowledge_maintenance.py:34,49`): FE bắt buộc nhánh `partial` (`warn`) ngay khi `!scan_complete` hoặc `pending_changes === null` để tránh hiểu nhầm thành `0` thay đổi.
3. **Gián đoạn khi tắt server chưa đúng tên trạng thái trong `discuss6.md` §6:** `sync_jobs.py:257-271` lưu `CancelledError` thành `status = "failed"`, `phase = "cancelled"`, `error = "Interrupted by server shutdown"` (thay vì `status = "interrupted"`), và chưa có endpoint hủy job chủ động. FE tạm map cặp `status === "failed" && phase === "cancelled"` sang thông điệp bị gián đoạn; nếu BE đổi sang `status = "interrupted"` sau này, FE cần cập nhật union type tương ứng.
4. **Còn thiếu Gói B & Gói C:** `/api/conflicts` chưa có `coverage` (KM04/05); chưa có endpoint plan/start/cancel/restore cho rebuild (`KM06/KM08–10`) và cờ `maintenance_locked`. `Khắc phục sự cố` tiếp tục bị khóa.

---

## 4. Bằng chứng kiểm tra (cwd `discuss6-fe-p0p1/frontend`, sau chỉnh sửa cuối cùng tại `fd89d70`)

| Check | Command | Exit Code | Evidence |
|---|---|---|---|
| Unit tests (Knowledge Maintenance + Verification) | `node --test tests/verification.test.mjs tests/knowledgeMaintenance.test.mjs` | `0` | `19 passed, 0 failed` (`15` tests trong `knowledgeMaintenance.test.mjs` gồm 7 test cho contract BE `cc4eb3c` + `4` tests trong `verification.test.mjs`) |
| ESLint | `npm run lint` (`eslint src/`) | `0` | 0 errors, 0 warnings (đã sửa lỗi `react-hooks/refs` trong `page.tsx`) |
| TypeScript check | `.\node_modules\.bin\tsc --noEmit` | `0` | Không lỗi kiểu dữ liệu |
| Production build (worktree webpack) | `.\node_modules\.bin\next build --webpack` | `0` | `Compiled successfully in 6.0s`, `Finished TypeScript in 6.6s`, `Generating static pages (5/5)`, routes `/`, `/_not-found`, `/api/chat/stream` |

*(Ghi chú: chạy bằng `frontend/node_modules` NTFS junction trong worktree với `--webpack`; chưa chạy `npm run build` Turbopack trên repo gốc hoặc test với live backend.)*

---

## 5. Danh sách AC chưa xác minh & Blocker bàn giao

- **Integration với live BE `cc4eb3c` (`GET/POST /api/vault/inspect`, `/api/vault/sync/start`, `/api/vault/sync/status`):** **NOT VERIFIED** — đã khóa shape theo `schemas.py` / `routers/vault.py` / `sync_jobs.py` của `cc4eb3c` và unit test reducer, chưa chạy end-to-end với server FastAPI + Vault thật/test.
- **Browser E2E & AC15 (Keyboard, focus ring, contrast, responsive 320/390/768/1024/1440 px, reduced motion):** **NOT VERIFIED** — mới kiểm tra static type/lint/build; chưa mở trình duyệt thật hoặc Playwright để chụp và nghiệm thu render runtime.
- **AC13 (Bền vững sau refresh / restart server):** **NOT VERIFIED** end-to-end; phụ thuộc BE `cc4eb3c` + test restart live từ QA.
- **AC14 (Usability 5 người đại diện non-tech):** **NOT VERIFIED**.
- **AC06–10, AC17–20, AC24–27 (Gói B/C conflict coverage, rebuild plan/start/cancel/restore, maintenance lock):** **BLOCKED** — nút rebuild giữ disabled có chủ đích cho đến khi BE hoàn tất KM06 spike, ADR và KM08–10. Không claim an toàn release hay rebuild.
