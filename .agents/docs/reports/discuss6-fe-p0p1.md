# Báo cáo triển khai Frontend Discuss #6 (KM03 P0 + Tích hợp Contract BE `080e008` + KM07 P2 UX Prep)

- **Branch:** `feature/discuss6-fe-p0p1` (base `main` tại `b1efd1c`)
- **Worktree:** `D:/Learning_Programing/my-project/MyRAG/.agents/worktrees/discuss6-fe-p0p1`
- **Commit code/test:**
  - `4641f0a`: `feat(fe): implement KM03 honest vault status and KM07 troubleshoot UX prep`
  - `fd89d70`: `feat(fe): integrate P0 GET/POST /api/vault/inspect and sync outcomes`
  - `c95f4bf` (`c95f4bfe9f6f4e260d0cec2c9d9959eafd3ae5d8`): `feat(fe): handle 409 sync_outcome_unknown, stale running, unknown and interrupted sync states`
- **BE Commit đã đối chiếu (read-only từ `discuss6-be-p0p1`):** `080e008` (bao gồm `92bbf85`, `6913c35`, `c6e267a`, `2e08687`, `fbc31fc`, `cc4eb3c`; không merge/cherry-pick vào nhánh FE)
- **Spec tham chiếu:** [discuss6.md](../discuss6.md) (§4, §6, §13.1 KM03/KM07, §13.3, §13.4) · [AGENTS.md](../../../AGENTS.md) · [taste-skill](../../skills/taste-skill/SKILL.md)

---

## 1. Kết quả đã thực hiện (KM03 + Guard 409/Unknown/Interrupted + KM07 UX Prep)

- **Xử lý HTTP 409 `sync_outcome_unknown` & không tự retry paid work ([api.ts](../../../frontend/src/lib/api.ts), [page.tsx](../../../frontend/src/app/page.tsx), [knowledgeMaintenance.ts](../../../frontend/src/lib/knowledgeMaintenance.ts), [VaultSidebar.tsx](../../../frontend/src/components/VaultSidebar.tsx)):**
  - Bổ sung `ApiError` (`status`, `errorCode`) trong `apiFetch` và helper `isSyncOutcomeUnknownError(err)` nhận diện HTTP `409` / `error_code === "sync_outcome_unknown"`.
  - Đặt `retry: false` tường minh cho toàn bộ mutation kích hoạt xử lý/gọi model (`startVaultSync`, `syncGDrive`, `scanDocsUpdate`).
  - Khi BE trả 409 `sync_outcome_unknown`: **tuyệt đối không tự chạy lại**, chỉ làm mới dữ liệu read-only (`invalidateQueries(["vault-sync-status"])`, gọi `POST /api/vault/inspect`), phát `toast.warning`, khóa nút **Cập nhật kho tài liệu** (*"Đang khóa cập nhật"*), chuyển banner về `warn` (*"Chưa xác định được kết quả lượt cập nhật trước; không tự chạy lại"* với `primaryAction: "check"`), và vẫn mở nút read-only **Kiểm tra thay đổi**.
- **Xử lý trạng thái job `running` / `unknown` / `interrupted` theo contract BE `080e008`:**
  - `status === "running"`: dùng `isSyncRunningStale(syncStatus, nowMs)` với ngưỡng `STALE_RUNNING_JOB_MS = 2 phút` (BE ghi heartbeat mỗi `1.5s`). Nếu quá 2 phút không có `updated_at` mới (tình huống process trước chết cứng sau `92bbf85` mà API vẫn giữ `running`), UI chuyển từ `neutral` lạc quan sang `warn` (*"Trạng thái cập nhật trước chưa chắc chắn (không thấy tiến độ mới)"*), ẩn thanh tiến độ giả, giảm tần suất poll từ `1.5s` xuống `10s`, và giữ khóa nút đồng bộ để tránh hiểu nhầm hoặc spam retry.
  - `status === "unknown"` (hoặc trạng thái lạ từ BE chưa có trong union): chuyển sang `indexingKind: "unknown"`, `tone: "warn"`, `primaryAction: "check"`, tuyệt đối không báo xanh hoặc tự retry.
  - `status === "interrupted"` hoặc `(status === "failed" && phase === "cancelled")`: `indexingKind: "failed"`, `tone: "destructive"`, `primaryAction: "check"`, hiển thị rõ *"Lần cập nhật gần nhất bị gián đoạn trước khi hoàn tất"* kèm nhắc không tự chạy lại.
- **Tích hợp `GET/POST /api/vault/inspect` và outcome `completed_with_errors` (từ `fd89d70`):**
  - Xử lý `inspection === null`, `root_accessible === false`, `!scan_complete` / `pending_changes === null` (`partial`), `file_errors`, `unsupported`, `scan_skipped`, `completed_with_errors` (kể cả khi `errors: []` do `scan_complete: false`), và `unknownDimensions` trong `Chi tiết kỹ thuật`.
- **KM07 (Gói C — UX chuẩn bị tại `Cài đặt → Khắc phục sự cố`, khóa cứng khi release gate chưa đạt):**
  - [TroubleshootPanel.tsx](../../../frontend/src/components/TroubleshootPanel.tsx) và `getTroubleshootFlowState` khóa nút **Bắt đầu sửa dữ liệu tìm kiếm** (`actionEnabled: false`), ghi rõ chưa kích hoạt do máy chủ chưa chứng minh rollback/khôi phục an toàn và không hứa bảo toàn dữ liệu khi chưa được chứng minh.

---

## 2. Tuân thủ `taste-skill` theo `discuss6.md` §13.3

- Giữ ngôn ngữ đời thường không dùng jargon (`index`, `reindex`, `embedding`, `hash`, `fingerprint`, `generation`, `job_id`, `sqlite`, `duckdb`) ở tiêu đề/mô tả chính; kiểm chứng tự động qua `assertNoJargon`.
- Giữ 1 nút chính trên mỗi vùng; không dùng màu xanh cho trạng thái `unknown`/`partial`/`409`/`stale running`/`error`; giữ `motion-reduce`, `focus-visible:ring-2`, vùng chạm `h-11` trên mobile và `aria-live="polite"`.

---

## 3. Sai lệch & Giới hạn Contract Backend cần QA / TechLead lưu ý (đối chiếu `080e008`)

1. **Row `running` từ process chết cứng vẫn trả `status: "running"` (`92bbf85`, `080e008`):** BE chưa có owner liveness/lease hay endpoint `unknown/interrupted` chính thức cho crash cứng; FE đang dùng fallback nhận diện stale (`>= 2 phút` không cập nhật `updated_at`) và xử lý HTTP 409 `sync_outcome_unknown` trên cả `/sync` lẫn `/sync/start`.
2. **Shutdown có kiểm soát vẫn dùng `status: "failed"` + `phase: "cancelled"`** (`sync_jobs.py:257-271`) thay vì `status: "interrupted"` theo §6; FE đã hỗ trợ cả hai (`interrupted` và `failed/cancelled`).
3. **`integrity`, `compatibility`, `conflict_coverage` vẫn hard-code `"unknown"` và `generation: None`** (`knowledge_maintenance.py:58-61`).
4. **Các writer khác (`syncGDrive`, `scanDocsUpdate`) và Gói B/C:** FE đã đặt `retry: false` và bắt 409 trên cả 3 mutation; Gói B (`KM04–05` coverage) và Gói C (`KM06/KM08–10` rebuild/cancel/restore/maintenance lock) vẫn thiếu ở BE nên nút rebuild giữ khóa.

---

## 4. Bằng chứng kiểm tra (cwd `discuss6-fe-p0p1/frontend`, chạy với timeout hữu hạn sau sửa đổi `c95f4bf`)

| Check | Command (bounded timeout) | Exit Code | Evidence |
|---|---|---|---|
| Unit tests (Knowledge Maintenance + API Guard + Verification) | `node --test tests/verification.test.mjs tests/knowledgeMaintenance.test.mjs` (`timeout 30s`) | `0` | `23 passed, 0 failed` (`19` tests trong `knowledgeMaintenance.test.mjs` gồm 409 `sync_outcome_unknown`, stale `running`, `unknown`, `interrupted`, `completed_with_errors`, inspect partial/root error + `4` tests trong `verification.test.mjs`) |
| ESLint | `npm run lint` (`eslint src/`, tổng pipeline timeout `120s`) | `0` | `0 errors, 0 warnings` |
| TypeScript check | `.\node_modules\.bin\tsc --noEmit` (tổng pipeline timeout `120s`) | `0` | Không lỗi kiểu dữ liệu |
| Production build (worktree webpack) | `.\node_modules\.bin\next build --webpack` (tổng pipeline timeout `120s`) | `0` | `Compiled successfully in 5.6s`, `Finished TypeScript in 5.5s`, `Generating static pages (5/5)`, routes `/`, `/_not-found`, `/api/chat/stream` |

*(Ghi chú: chạy bằng `frontend/node_modules` NTFS junction trong worktree với `--webpack`; không merge `main`, không đụng `.env`/Vault thật, không gọi model thật.)*

---

## 5. Danh sách AC chưa xác minh & Blocker bàn giao

- **Integration live với BE `080e008` (gồm scenario 409 `sync_outcome_unknown` cross-process, crash để lại row `running`, shutdown `failed/cancelled`, `GET/POST /api/vault/inspect`):** **NOT VERIFIED** — mới kiểm tra static type/lint/build + unit test pure state & `ApiError`, chưa chạy tích hợp FE+BE live.
- **Browser E2E & AC15 (Keyboard, focus, contrast, responsive 320/390/768/1024/1440 px, reduced motion):** **NOT VERIFIED** — chưa mở browser thật hoặc chạy Playwright E2E.
- **AC13 (Bền vững sau refresh / restart server) & AC14 (Usability 5 người dùng non-tech):** **NOT VERIFIED**.
- **AC06–10, AC17–20, AC24–27 (Gói B/C rebuild, maintenance lock, recovery):** **BLOCKED** — nút rebuild giữ disabled cho đến khi BE hoàn tất KM06 spike, ADR và KM08–10. Không claim an toàn release hay rebuild.
