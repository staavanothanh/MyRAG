# Báo cáo triển khai Frontend & Citation Hardening (Nhánh Y: M2 + M4)

- **Branch:** `fix/citation-coverage-hardening`
- **Worktree:** `D:/Learning_Programing/my-project/MyRAG-worktrees/claude-y`
- **Implementation Commit:** `8120501` (`8120501500936a8870caff65903bdb0e3d824b4d`)
- **Contract tham chiếu:** [technical-delivery-claude-plan.md](../technical-delivery-claude-plan.md) · [ADR-0009](../adrs/0009-evidence-identity-budget-coverage.md) · [discuss4.md](../discuss4.md) (mục 3)

---

## 1. Kết quả (What / Why / How)

- **M2 — `CitationRef` & Resolver chung (`POST /api/chat/resolve-citation`):**
  - Tạo [citation_ref.py](../../../myrag/rag/citation_ref.py) định nghĩa `CitationRef` (frozen dataclass), `CitationResolution`, parser cấu trúc và `resolve_citation(label, citations)` kiểm bằng chứng theo lượt hiện tại (O(K log K) gộp khoảng, không bung range, không đọc Vault/DB).
  - Hỗ trợ `[Trang 5]`/`[Trang5]` resolve khi có đúng 1 PDF trong bằng chứng lượt; trả `ambiguous` khi có >= 2 PDF; từ chối `50 != 5` và dải `5-99` (`invalid`); thuộc tính mọi kết quả đều là tập con của `citations`.
  - Hợp nhất `check_inline_citations` trong [verifier.py](../../../myrag/rag/verifier.py) và bổ sung endpoint `POST /api/chat/resolve-citation` trong [chat.py](../../../myrag/api/routers/chat.py).
  - Trên Frontend, xóa bỏ hoàn toàn heuristic `findMatchingCitationIndex` khỏi [ChatWorkspace.tsx](../../../frontend/src/components/ChatWorkspace.tsx); mọi click vào inline citation đều gọi `myragApi.resolveCitation` ([api.ts](../../../frontend/src/lib/api.ts), [page.tsx](../../../frontend/src/app/page.tsx)), và [CitationInspector.tsx](../../../frontend/src/components/CitationInspector.tsx) hiển thị banner cảnh báo khi trích dẫn `ambiguous`.
- **M4 — Chốt 3 Coverage, ưu tiên 16 trích dẫn & UI thận trọng:**
  - `system_one.py` bổ sung `CHOT3_MAX_EVIDENCE_ITEMS = 16`, `CHOT3_MAX_ANSWER_CHARS = 4000`, và ghi nhận `answer_checked_chars`, `answer_total_chars` trên `Chot3JudgeScores` (giữ nguyên hành vi fail-loud khi `RateLimitError`/`ExternalServiceError`).
  - `verifier.py` chạy `check_inline_citations` trên toàn bộ `citations`, ưu tiên chọn tối đa 16 trích dẫn theo claim có số liệu / trích dẫn inline / trùng token số để gửi System One, và tính `VerificationCoverage {checked, total, answer_checked_chars, answer_total_chars}`. Trích dẫn bị cắt excerpt (`len > excerpt_limit`) hoặc câu trả lời bị cắt (`> 4000` ký tự) không được tính covered và **bắt buộc** giữ `status = "caution"` (không bao giờ trả `"verified"`).
  - Thêm [verification.ts](../../../frontend/src/lib/verification.ts) và cập nhật `VerificationBadge` trong `ChatWorkspace.tsx`: hiển thị `"Mới đối chiếu một phần"` (màu gold/clay, **không xanh**) khi `coverage` chưa đủ hoặc khi dữ liệu legacy thiếu `coverage` (`status === "verified"` không có `coverage`).

---

## 2. User Flow và UI State

- **Entry point:** Giao diện chat chính `/` ([page.tsx](../../../frontend/src/app/page.tsx), [ChatWorkspace.tsx](../../../frontend/src/components/ChatWorkspace.tsx), [CitationInspector.tsx](../../../frontend/src/components/CitationInspector.tsx)).
- **Happy path:**
  1. Người dùng đặt câu hỏi → nhận SSE `citations` + `verification` (bao gồm `coverage`).
  2. Khi click vào inline citation (VD `[doc.pdf | Trang 5]` hoặc `[Trang 5]`), FE gọi `POST /api/chat/resolve-citation` với `{label, citations}` của lượt đó.
  3. Nếu `state === "resolved"`, mở Inspector tại `primary_index`. Nếu `state === "ambiguous"`, mở danh sách ứng viên kèm `toast.warning` và banner cảnh báo mơ hồ. Nếu `state === "invalid"`, giữ nguyên Inspector và báo `toast.warning`.
  4. Huy hiệu đối chiếu chỉ hiện xanh `"Đã đối chiếu nguồn"` khi `status === "verified"` và `coverage` phủ đủ `checked >= total` lẫn `answer_checked_chars >= answer_total_chars`.
- **Loading state:** `status === "verifying"` hiển thị `"Đang kiểm tra nguồn…"`. Khi resolve citation đang chạy, `resolveSeqRef` bỏ qua response cũ nếu người dùng click nhanh liên tiếp.
- **Empty state:** Khi `citations` rỗng, `resolve_citation` trả `invalid` (`indices: []`, `evidence_refs: []`) và markdown không biến ngoặc thành link giả.
- **Error/recovery state:** Nếu `POST /api/chat/resolve-citation` lỗi HTTP/network, FE báo `toast.error` và **không** fallback về regex đoán cục bộ. Lỗi System One ở Chốt 3 vẫn bubble ở `AnswerVerifier.verify`.
- **Responsive behavior:** Huy hiệu `"Mới đối chiếu một phần"` dùng `inline-flex items-center`, wrap tự nhiên trong hàng metadata dưới câu trả lời ở cả mobile lẫn desktop; banner `ambiguityNotice` nằm trong container `overflow-y-auto` của Inspector (`fixed inset-0` trên mobile, panel bên phải trên desktop).

---

## 3. File đã thay đổi

| File | Thay đổi | Lý do |
|---|---|---|
| `myrag/rag/citation_ref.py` | Added | Typed `CitationRef`, parser và `resolve_citation` dùng chung BE/FE |
| `myrag/rag/verifier.py` | Modified | Dùng resolver chung cho toàn bộ citations, ưu tiên 16 claim số liệu, tính `VerificationCoverage` và chặn `verified` khi thiếu độ phủ |
| `myrag/ai/system_one.py` | Modified | Ghi nhận `answer_checked_chars` / `answer_total_chars` tại Chốt 3 (`4000` ký tự) |
| `myrag/api/routers/chat.py` | Modified | Thêm `POST /api/chat/resolve-citation` chỉ đối chiếu evidence của lượt |
| `frontend/src/lib/api.ts` | Modified | Thêm `VerificationCoverage`, `ResolveCitationResponse` và `myragApi.resolveCitation` |
| `frontend/src/lib/verification.ts` | Added | State machine huy hiệu kiểm chứng phân biệt `verified` / `partial` / `legacy_unverified_coverage` / `caution` / `error` |
| `frontend/src/components/ChatWorkspace.tsx` | Modified | Bỏ regex đoán index cục bộ, nối click inline citation qua BE resolver, hiển thị badge `"Mới đối chiếu một phần"` |
| `frontend/src/components/CitationInspector.tsx` | Modified | Thêm `ambiguityNotice` banner khi trích dẫn khớp nhiều tài liệu |
| `frontend/src/app/page.tsx` | Modified | Xử lý `handleResolveCitation` bất đồng bộ với `resolveSeqRef` |
| `tests/citations/test_citation_ref.py` | Added | Unit, property (200 ca subset), regression và API endpoint test cho M2 |
| `tests/citations/test_verification_coverage.py` | Added | Test >16 citations, >4000 chars, excerpt cắt, System One error bubble, SSE + persisted old/new |
| `tests/ai/test_system_one.py` | Modified | Test `answer_checked_chars` / `answer_total_chars` trong Chốt 3 |
| `frontend/tests/verification.test.mjs` | Added | Unit test state machine badge cho full, legacy missing coverage, partial và caution |

*(Không sửa `chat_engine.py`, `store.py`, `tabular_*`, `query_planner.py`, `track_a_tabular.py`, `telemetry.py`, `schemas.py`, `package-lock.json`, `tests/acceptance`.)*

---

## 4. Thiết kế Component và State

- **Backend seam:** `resolve_citation(label, citations)` là pure function trên `Sequence[dict[str, Any]]`, dùng chung cho `check_inline_citations` (tất cả citations) và `POST /api/chat/resolve-citation`. Khoảng trang/dòng được gộp bằng `_merge_intervals` rồi kiểm tra containment trong `O(K log K)` nên dải `5-999999999` không gây cấp phát hay treo CPU.
- **Frontend state ownership:** `inspectorState` (cùng `ambiguityNotice`) và `resolveSeqRef` thuộc `HomePage` ([page.tsx](../../../frontend/src/app/page.tsx)); `ChatWorkspace` stateless với resolver, chỉ phát sự kiện `onResolveCitation(citations, rawLabel)`.
- **Derived display:** `getVerificationDisplay(verification)` là pure function suy diễn trạng thái hiển thị trực tiếp từ `verification` lúc render, không nhân bản state trong `useEffect`.

---

## 5. Tích hợp API / Contract

- **Endpoint mới:** `POST /api/chat/resolve-citation`
  - Request: `{ "label": string, "citations": CitationItem[] }`
  - Response: `{ "state": "resolved" | "ambiguous" | "invalid", "indices": number[], "primary_index": number | null, "evidence_refs": CitationItem[], "parsed": object | null, "reason": string }`
  - Auth/Security: Đi qua `security_gate_middleware` (`/api/chat/*`), không truy vấn SQLite/DuckDB/Vault nên không cấp quyền đọc file ngoài evidence của lượt.
- **SSE `verification` & persisted metadata (additive):**
  - Giữ nguyên `status: "verified" | "caution"`, `risk`, `reason`, `code_check`, `s1_scores`.
  - Thêm `coverage: { "checked": number, "total": number, "answer_checked_chars": number, "answer_total_chars": number }`.
  - Dữ liệu cũ thiếu `coverage` vẫn decode bình thường và được UI render thận trọng (`"Mới đối chiếu một phần"`).

---

## 6. Red / Green Evidence (Test-First)

- **M2 RED:** `pytest tests/citations/test_citation_ref.py -v` trước khi tạo `myrag/rag/citation_ref.py` → `ERROR collecting tests/citations/test_citation_ref.py: ModuleNotFoundError: No module named 'myrag.rag.citation_ref'`.
- **M2 GREEN:** Sau khi cài đặt `citation_ref.py`, `verifier.py`, `chat.py` → `13 passed in 7.69s` (gồm 6 test mới trong `test_citation_ref.py`, 5 test `test_verifier.py`, 2 test `test_api_vertical_slice.py`).
- **M4 RED:** `pytest tests/citations/test_verification_coverage.py tests/ai/test_system_one.py -v` trước khi cài đặt coverage → `ImportError: cannot import name 'CHOT3_MAX_ANSWER_CHARS' from 'myrag.ai.system_one'`.
- **M4 GREEN:** Sau khi cài đặt `system_one.py`, `verifier.py` → `25 passed in 13.98s` (nhóm liên quan), sau đó full suite `67 passed in 79.93s`.

---

## 7. Test và Command Validation

*(Chú ý: trong worktree, `PYTHONPATH` được đặt về root worktree để tránh `.pth` editable của `.venv` trỏ sang repo gốc; `frontend/node_modules` dùng NTFS junction trỏ an toàn sang `MyRAG/frontend/node_modules`.)*

| Check | Command | Result | Evidence |
|---|---|---|---|
| Relevant pytest (M2+M4+API+Tree) | `D:/Learning_Programing/my-project/MyRAG/.venv/Scripts/python.exe -m pytest tests/citations/ tests/rag/test_verifier.py tests/ai/test_system_one.py tests/api/test_api_vertical_slice.py tests/rag/test_tree_navigator.py -v` | PASS | `25 passed, 1 warning in 13.98s` |
| Full pytest suite | `D:/Learning_Programing/my-project/MyRAG/.venv/Scripts/python.exe -m pytest tests/ -q` | PASS | `67 passed, 1 warning in 79.93s` |
| Ruff lint (repo-wide) | `D:/Learning_Programing/my-project/MyRAG/.venv/Scripts/python.exe -m ruff check myrag tests` | PASS | `All checks passed!` |
| Mypy typecheck (repo-wide) | `D:/Learning_Programing/my-project/MyRAG/.venv/Scripts/python.exe -m mypy myrag` | PASS | `Success: no issues found in 51 source files` |
| Frontend verification logic | `node --test tests/verification.test.mjs` (cwd `frontend/`) | PASS | `tests 4, pass 4, fail 0` |
| Frontend ESLint | `npm run lint` (cwd `frontend/`) | PASS | `eslint src/` exit 0 |
| Frontend TypeScript | `./node_modules/.bin/tsc --noEmit` (cwd `frontend/`) | PASS | Exit 0 |
| Frontend Next.js build | `./node_modules/.bin/next build --webpack` (cwd `frontend/`) | PASS | `Compiled successfully in 28.8s`, static pages `5/5`, routes `/`, `/_not-found`, `/api/chat/stream` |

---

## 8. Re-anchor `discuss4.md` mục 3 & Giới hạn đã biết

- Đã đối chiếu lại `discuss4.md` mục 3 sau M2 và M4:
  - Đánh đổi 1 (nối tiếp Chốt 1 → Planner), Đánh đổi 2 (>60 sheets), Đánh đổi 3 (phân cấp Excel) nằm ngoài phạm vi Y, không chạm router hay map-reduce.
  - Đánh đổi 4 (>16 trích dẫn / >4000 ký tự) xử lý bằng ưu tiên claim số liệu + `coverage` + nhãn `"Mới đối chiếu một phần"` (không dùng map-reduce Chốt 3).
  - Đánh đổi 5 (`[Trang X]` thiếu tên file) xử lý bằng `CitationRef` + resolver chung.
- **Chưa chạy live browser E2E với backend chạy thật** (chỉ verify bằng `tsc --noEmit`, `eslint`, `next build --webpack`, Node unit test cho state badge và FastAPI `TestClient` SSE + API integration).

---

## 9. Rủi ro backend & Handoff Note cho TechLead / QA

1. **`chat_engine.py` `_select_full_doc_citations(..., max_items=16)` (QUAN TRỌNG để TechLead review chéo):**
   - Trong `myrag/rag/chat_engine.py` dòng 831, luồng `full_doc` tự cắt `citations_payload` xuống tối đa `16` phần tử **trước khi** gọi `self.verifier.verify(..., citations=citations_payload)`. Vì nhánh Y không được sửa `chat_engine.py`, khi chạy `full_doc` trên tài liệu > 16 trang, `AnswerVerifier.verify` chỉ nhận 16 citation đã cắt sẵn nên `coverage.total` sẽ phản ánh `16` thay vì `total_doc_chunks` của tài liệu (trong luồng RAG thường, `citations_payload` không bị cắt trước nên `coverage.total` phản ánh đủ). TechLead nên cân nhắc truyền đủ hoặc bổ sung context `total_doc_chunks` ở vòng tích hợp sau nếu muốn `full_doc` > 16 trang cũng hiện `partial`.
2. **Inline schema trong `myrag/api/routers/chat.py`:**
   - `ResolveCitationRequest` và `ResolveCitationResponse` đặt tại `chat.py` để không đụng `myrag/api/schemas.py` ngoài ownership; TechLead có thể chuyển về `schemas.py` khi merge nếu muốn đồng bộ style.
3. **Next.js Turbopack + Worktree Junction:**
   - Trong worktree có `frontend/node_modules` là NTFS junction trỏ ra ngoài `frontend/`, `next build` mặc định (Turbopack) báo không tìm thấy `next/package.json` ngoài `turbopack.root`, trong khi `./node_modules/.bin/next build --webpack` build thành công hoàn toàn. Ở repo chính có `node_modules` thật (hoặc khi chạy `--webpack`), cần chạy lại `npm run build` sau khi merge.
4. **QA focus:**
   - Kiểm thử E2E trên trình duyệt luồng click `[Trang 5]` (1 PDF vs 2 PDF), `[doc.pdf | Trang 5-99]` (báo toast cảnh báo, không mở Inspector sai), câu trả lời >4000 ký tự hoặc >16 citations hiển thị badge vàng `"Mới đối chiếu một phần"`, và message cũ thiếu `coverage` không hiển thị badge xanh.

---

## 10. Wave 2 — Hardening Citation Payload + Hỗ trợ M3 Pha A & M6 Pha B (`fix/citation-coverage-hardening`)

- **Base tích hợp Wave 2:** `bc25019` (`bc250191071775315777bcb6a64aa3bd1de2d4f4`)
- **Các commit Wave 2:**
  1. `c4ae602` (`c4ae60235ff8f282c148665f3dcf8f13094119b7`): `fix(citation): harden citation_ref against malformed payload types`
  2. `162f731` (`162f7315c63f9ee7e2cfe5c003f76d2e9e747b27`): `feat(hierarchy): add M3 phase A backward resolver and TabularStore parent_row_index support`
  3. `820d49c` (`820d49ca41e5eb8484c470ecc1fdae960045f0ae`): `feat(ingest): implement M6 2-pass hierarchy ingest and Phase A/B differential parity`

### 10.1. Thay đổi Wave 2
- **Hardening `citation_ref.py` (`c4ae602`):**
  - Thêm `_safe_str`, `_coerce_int`, `_coerce_positive_int` trong [citation_ref.py](../../../myrag/rag/citation_ref.py) để từ chối an toàn các giá trị sai kiểu (`bool`, `float`, chuỗi không phải số, số `<= 0`, phần tử không phải `dict` hoặc thiếu `title`/`file_id`) thay vì `ValueError`/`TypeError` hay HTTP 500 trên `POST /api/chat/resolve-citation`.
  - Hợp nhất logic resolve khoảng không kèm tên file vào helper `_resolve_titleless_interval`, giảm trùng lặp giữa nhánh `page` và `line`, giữ nguyên ADR-05 (không thêm regex miền/ngôn ngữ mới, không bung range).
- **M3 Pha A (`162f731`):**
  - Tạo [hierarchy.py](../../../myrag/rag/hierarchy.py) cung cấp `async resolve_parent_context(*, tabular_store, table_name, row, scan_cap=10000) -> list[str]`: quét lùi theo batch qua `TabularStore.fetch_preceding_rows` theo độ sâu dấu gạch `-` giảm dần, dừng ở gốc depth 0 hoặc `scan_cap`, trả chuỗi `[root, ..., direct_parent]` (không gồm dòng hiện tại) hoặc `[]` khi không có cha thật (note/orphan/số âm).
  - Thêm `TabularStore.fetch_preceding_rows` (DuckDB read-only, `WHERE row_index < ? ORDER BY row_index DESC LIMIT ?`) và lưu cột `parent_row_index` kiểu `INTEGER` nullable + `COALESCE(parent_context, '')` trong [tabular_store.py](../../../myrag/db/tabular_store.py), giữ 100% user columns.
- **M6 Pha B (`820d49c`):**
  - Đặt bộ phân loại cấu trúc thuần (`classify_hierarchy_row`, `assign_hierarchy_pass`) tại [track_a_tabular.py](../../../myrag/ingest/track_a_tabular.py) và tái sử dụng lại trong `hierarchy.py` (tránh circular import `ingest -> rag.__init__ -> chat_engine -> vault_sync` và giữ worker `ProcessPoolExecutor` sạch).
  - Bỏ rule `non_empty_cnt <= 3`, dùng 2-pass gán `parent_row_index` + `parent_context` chỉ cho dòng `-`, bỏ qua dòng ghi chú 1 cột hoặc ngoặc đơn `(...)`, bảo vệ tên cột `parent_row_index` khỏi đụng độ với cột người dùng (`parent_row_index_2`).
  - Không sửa `tabular_query.py`, `chat_engine.py`, `query_planner.py`, `store.py`, `telemetry`, `tests/acceptance/`, hay `test_sync_jobs.py`.

### 10.2. Bằng chứng Red / Green & Validation Wave 2
- **Citation malformed RED → GREEN:** Thêm test malformed payload trong [test_citation_ref.py](../../../tests/citations/test_citation_ref.py) → RED (`ValueError`/`AttributeError` trước khi sửa) → GREEN (`26 passed in 5.75s` gồm `tests/citations/` + `tests/acceptance/test_citation_coverage.py`).
- **M3/M6 RED → GREEN:** Thêm [test_hierarchy.py](../../../tests/rag/test_hierarchy.py) và [test_track_a_hierarchy.py](../../../tests/ingest/test_track_a_hierarchy.py) (fixtures `note`, `orphan`, `4-column-root`, `3depth`, `30siblings`, `non-tax`, `negative numbers`, `collision`, `differential A/B`) → RED (`ModuleNotFoundError: myrag.rag.hierarchy`) → GREEN (`48 passed, 1 warning in 89.09s` trên toàn bộ nhóm hierarchy/ingest/tabular/citations/verifier/system_one/api/acceptance citation & safety).
- **Acceptance hierarchy (`tests/acceptance/test_hierarchy.py`):** `3 passed, 2 failed in 2.30s` — cả 3 test ingest (`note/orphan`, `3 depths`, `parent_row_index`) đều PASS; 2 ca `test_query_hierarchy_survives_thirty_siblings_and_result_size[single-row|six-rows]` **expected RED** tới khi TechLead nối `resolve_parent_context` vào `tabular_query.py` sau merge.
- **Chất lượng mã nguồn:** `ruff check myrag tests` → `All checks passed!`; `mypy myrag` → `Success: no issues found in 53 source files`; `node --test tests/verification.test.mjs` → `4 passed`.

### 10.3. Hạng mục mở (Open Gates / Chưa tự chạy)
1. **Nối `resolve_parent_context` vào `tabular_query.py`:** Nhánh Y giữ nguyên `tabular_query.py` theo ownership; TechLead nối `resolve_parent_context` sau merge để đóng 2 ca query trong `tests/acceptance/test_hierarchy.py`.
2. **Differential mẫu thực tế (`BT2026`) & Controlled Re-index:** Chỉ thực hiện differential trên temp fixtures tổng hợp; chưa chạy trên dữ liệu thật hay re-index DB thật. Không bỏ đường Pha A khi chưa có differential trên mẫu thật và controlled re-index/rollback đã kiểm chứng.
3. **Full `chat_engine.py` `full_doc` coverage & Live Browser E2E:** Cần BE cập nhật phía `chat_engine.py` cho `full_doc > 16` và QA kiểm thử E2E trên trình duyệt sau tích hợp.

---

## 11. Wave 3 — Đóng ADR-05 Parser, `scan_cap` & M6 Upgrade/Rollback Rehearsal (`fix/citation-coverage-hardening`)

- **Base tích hợp Wave 3:** `f7b7ed3` (`f7b7ed3e2c8a5038a0150ca9ba8733be62e3eb90`)
- **Các commit Wave 3:**
  1. `9ba2325` (`9ba23250a763bedd8a049e61e5b8950f901c696f`): `fix(citations): make structural parser evidence-driven and ADR-05 agnostic`
  2. `78ef4bb` (`78ef4bbd549fce1f596d966f4e7d08dbe72c209b`): `test(hierarchy): verify scan_cap missing root and old-to-new upgrade rollback rehearsal`
  3. `d008972` (`d0089724fb2b4c04e5602ce4cd6788a9f2aba643`): `fix(citations): support unlabeled structured evidence payloads without keyword rules`

### 11.1. Thay đổi Wave 3
- **Đóng hard ADR-05 violation trong [citation_ref.py](../../../myrag/rag/citation_ref.py) & [verifier.py](../../../myrag/rag/verifier.py) & [ChatWorkspace.tsx](../../../frontend/src/components/ChatWorkspace.tsx):**
  - Xóa toàn bộ regex phụ thuộc ngôn ngữ (`_PAGE_RE`, `_LINE_RE`, `_TABULAR_RE`, `_CHUNK_RE` ở BE và `STANDALONE_LOC_HINT_RE` ở FE). Không chuyển từ khóa sang config và không sửa/xóa test cũ.
  - Thay bằng parser cấu trúc thuần (`_SPAN_RE`, `_parse_container_part`) kết hợp `_EvidenceAuthority` / `_build_evidence_authority(citations)` học ngữ pháp nhãn (`global_span_kinds`, `per_file_span_kinds`, `per_file_tabular_pairs`, `per_file_containers`, `known_titles`) trực tiếp từ danh sách `citations` trong lượt, kèm fallback theo trường cấu trúc (`unlabeled_file_kinds`, `unlabeled_title_kinds`, `unlabeled_global_kinds`) **chỉ khi** evidence lượt không phát trường `label` (bảo toàn compatibility với payload API tối giản ở `test_resolver_api_validation.py`).
  - Nối `extract_citation_candidates(answer, citations)` vào `verifier.py` (`check_inline_citations`, `_select_prioritized_citations`) và `extractEvidencePrefixes(citations)` + `STRUCTURAL_SPAN_RE` vào `ChatWorkspace.tsx`.
  - Xác nhận bằng test đa ngôn ngữ (`[ページ 5]`, `[tarifs.xlsx | Feuille T2026, Ligne 42]`, `[notas.md | Bloque #7]`, `[manual.md | § 2.1 Overview]`) lẫn negative cases (`[Figure 5]`, `[5]`, `[guide.pdf | Arbitrary 5]`, `[guide.pdf | Foo 5]`), đồng thời giữ toàn bộ behavior cũ (`[Trang 5]`/`[Trang5]`, ambiguity 2 PDF, `50 != 5`, dải lớn `5-999999999`, malformed types/HTTP API).
- **`scan_cap` khi thiếu root (`test_hierarchy.py`):**
  - Bổ sung `test_resolve_parent_context_missing_root_and_scan_cap_never_guesses_ancestors`: xác nhận dòng depth-1 không có root depth-0 dưới dòng note trả `[]` (không đoán note làm root), dòng depth-2 chỉ lấy tối đa cha thật depth-1 trong `scan_cap`, và trả `[]` khi `scan_cap` dừng trước cha thật.
- **M6 Kiểm tra mẫu thực tế & Old -> New Upgrade / Rollback Rehearsal (`test_track_a_hierarchy.py`):**
  - Kiểm tra repo gốc `D:/Learning_Programing/my-project/MyRAG/data/vault`: `Test-Path` trả `False` — mẫu `BT2026` thực tế không có sẵn trong workspace (`.myrag_index` chứa `page_cache`, `trees`, `myrag.duckdb`, `myrag.sqlite`, `myrag.sqlite-shm`, `myrag.sqlite-wal` được giữ nguyên vẹn). Không tự bịa dữ liệu `BT2026`.
  - Thực hiện diễn tập đầy đủ `test_old_to_new_index_upgrade_reindex_and_rollback_rehearsal` trên temp Vault (`workbook.csv` chứa đồng thời cả 3 tên cột trùng metadata `row_index`, `parent_context`, `parent_row_index` + opening/interleaved notes + số âm `-10.5` + 32 siblings + `readme.md`):
    1. Seed cặp index cũ `myrag.sqlite` + DuckDB table **thiếu cột `parent_row_index`** và mang giá trị `parent_context = "Opening note only"` từ logic cũ.
    2. Sao lưu cặp `(myrag.sqlite, myrag.duckdb)` kèm SHA-256 trước nâng cấp.
    3. Re-index có kiểm soát qua `VaultSync` → bảng mới có đủ `parent_row_index`, đổi tên cột người dùng (`row_index_2`, `parent_context_2`, `parent_row_index_2`), SQLite catalog cập nhật đủ cột, `ADJ (-10.5)` giữ `parent_row_index = None`, và 100% các dòng đạt parity giữa Pha A (`resolve_parent_context`) và Pha B (`parent_context`).
    4. Rollback từ bản sao lưu → SHA-256 `(myrag.sqlite, myrag.duckdb)` khớp từng byte với snapshot cũ và truy vấn lại thấy schema cũ được phục hồi hoàn toàn.
    5. SHA-256 của mọi file trong Vault giữ nguyên 100% trước và sau toàn bộ quy trình.

### 11.2. Bằng chứng Validation Wave 3

| Check | Command (cwd worktree `claude-y` / `frontend`) | Result | Evidence |
|---|---|---|---|
| Citation, Verifier, API & Acceptance Coverage | `pytest tests/citations/ tests/rag/test_verifier.py tests/acceptance/test_resolver_api_validation.py tests/acceptance/test_citation_coverage.py tests/acceptance/test_full_doc_stream_coverage.py -v` | PASS | `48 passed, 1 warning in 9.13s` |
| Hierarchy `scan_cap`, TabularStore & M6 Upgrade/Rollback Rehearsal | `pytest tests/rag/test_hierarchy.py tests/ingest/test_track_a_hierarchy.py tests/db/test_tabular_store.py tests/ingest/test_track_a_tabular.py -v` | PASS | `9 passed in 16.65s` |
| Full pytest suite | `pytest tests/ -q --tb=short` | PARTIAL (4 outside-ownership FAIL) | `4 failed, 153 passed, 1 warning in 145.87s`: 2 ca query `tests/acceptance/test_hierarchy.py` (chờ TechLead nối `tabular_query.py`) + 2 ca `query_planner` (`test_planner_sees_sheet_61`, `test_unified_query_planner_selects_mode_target_sheets_and_multi_source`) thuộc scope Q/X |
| Ruff format & lint | `ruff format --check myrag tests` · `ruff check myrag tests` | PASS | `102 files already formatted` · `All checks passed!` |
| Mypy typecheck | `mypy myrag` | PASS | `Success: no issues found in 54 source files` |
| Frontend ESLint, TypeScript & Logic Test | `npm run lint` · `./node_modules/.bin/tsc --noEmit` · `node --test tests/verification.test.mjs` | PASS | ESLint exit 0 · `tsc` exit 0 · `tests 4, pass 4, fail 0` (sau commit code FE `9ba2325`) |
| Frontend Next.js Build | `./node_modules/.bin/next build --webpack` | PASS | `Compiled successfully in 34.0s`, `Finished TypeScript in 11.7s`, static pages `5/5`, routes `/`, `/_not-found`, `/api/chat/stream` (sau `9ba2325`) |

### 11.3. Open Gates & Bàn giao TechLead
1. **Mẫu `BT2026` thực tế vắng mặt trong workspace (`data/vault` không tồn tại):** Khi Shinn/TechLead gắn Vault thật có `BT2026`, chạy lại differential Pha A/Pha B trên bản sao temp trước khi loại bỏ fallback Pha A.
2. **Nối `resolve_parent_context` vào `tabular_query.py` và đóng 2 lỗi `query_planner`:** Nhánh Y giữ nguyên `tabular_query.py` và `query_planner.py` theo ranh giới ownership (`git diff --stat f7b7ed3..HEAD` chỉ gồm 6 file của Y).
3. **Live Browser E2E:** Chưa chạy browser E2E với backend chạy thật ở wave này (đã khóa bằng `eslint`, `tsc --noEmit`, `next build --webpack`, `verification.test.mjs` và FastAPI `TestClient`).

---

## 12. Nghiệm thu cuối & Standards Review (`47cfe5c...cca3ac4` → `1517993`)

- **Base tích hợp:** `cca3ac4` (`cca3ac4e50bcb81a8d22daf23932cb332fb91df4`, đã `git merge --ff-only`)
- **Commit sửa Standards:** `1517993` (`1517993546e4b566ef5943b4f8101806dd42d98d`) — `fix(standards): replace new custom regexes with structural char parsers`

### 12.1. Standards Review trên `git diff 47cfe5c...cca3ac4` (độc lập, tách Hard vs Heuristic)

#### Hard Violations (AGENTS.md / ADR-05 / ADR-07)
1. **Custom regex mới tại `myrag/rag/citation_ref.py:28,30,93` (`_BRACKET_CIT_RE`, `_SPAN_RE`, `re.fullmatch`) & `myrag/rag/verifier.py:13` (`_NUM_TOKEN_RE`) — Rule `AGENTS.md (ADR-05)`:** Cấm tuyệt đối custom regex mới trong `myrag/`. **Đã đóng tại `1517993`**: xóa `import re`, thay bằng parser ký tự `_iter_bracket_spans`, `_parse_span_part`/`_read_trailing_digits`, `_is_ascii_digits` và `_extract_numeric_tokens` (đồng thời chặn `ValueError` với ký tự `"²"`).
2. **Custom regex mới tại `myrag/ingest/track_a_tabular.py:32-33` (`_NUMERIC_ONLY_RE`, `_DASH_BULLET_RE`) — Rule `AGENTS.md (ADR-05)`:** Cấm custom regex mới trong `myrag/`. **Đã đóng tại `1517993`**: thay bằng `_is_numeric_only_text` và vòng lặp quét ký tự trong `parse_dash_depth_and_text`; giữ nguyên regex XML/cell/col baseline không liên quan.
3. **Ngoài diff trên không phát hiện vi phạm Hard Rule khác:** Không đọc/ghi `.env`/secret, giữ 3 provider tách biệt, System One fail-loud, SQL DuckDB read-only AST-checked, Vault read-only, async/threadpool không block event loop, và không gửi dữ liệu ngoài ranh giới `ADR-07`.

#### Heuristic Smells (chỉ ghi nhận kiến trúc, không coi là hard violation, không refactor vì mùi)
1. **Data Clumps & Primitive Obsession — `myrag/rag/citation_ref.py:175-209,295,424`:** `_parse_location_structure` trả về 9-tuple vô danh với nhiều tham số nguyên thủy; nên cân nhắc dataclass nhỏ nội bộ nếu mở rộng tiếp.
2. **Divergent Change & Long Method — `myrag/rag/chat_engine.py:944-1570` (`_stream_answer`, 627L) & `frontend/src/components/ChatWorkspace.tsx`:** Hàm stream gộp telemetry, session DB, planner, retrieval và SSE; FE còn giữ helper tách bracket riêng.
3. **Duplicated Knowledge — `myrag/rag/citation_ref.py:25` vs `frontend/src/components/ChatWorkspace.tsx:171-173`:** Danh sách đuôi file `_KNOWN_EXTS` và nhận diện span lặp lại giữa BE và FE.
4. **Feature Envy / Table Overloading — `myrag/db/store.py:1119-1180,2286`:** `log_route_telemetry` ghi chung vào bảng `system_one_telemetry`, buộc query summary phải lọc `gate != 'route_request'`.

### 12.2. Validation sau `1517993` (cwd `claude-y`, Vault gốc `BT2026` vắng mặt)
- **Kiểm tra `BT2026` & Fallback Pha A:** `Test-Path "D:/Learning_Programing/my-project/MyRAG/data/vault"` trả `False`; giữ nguyên fallback Pha A trong [tabular_query.py](../../../myrag/rag/tabular_query.py#L362-L370) do chưa có mẫu `BT2026` thật để differential.
- **Zero-regex & Integrated Citation/Hierarchy/Rehearsal:** `pytest tests/citations/ tests/rag/test_verifier.py tests/rag/test_hierarchy.py tests/ingest/test_track_a_hierarchy.py tests/ingest/test_track_a_tabular.py tests/db/test_tabular_store.py tests/acceptance/test_citation_coverage.py tests/acceptance/test_full_doc_stream_coverage.py tests/acceptance/test_resolver_api_validation.py tests/acceptance/test_hierarchy.py -v` → **`64 passed, 1 warning in 10.51s`** (bao gồm `test_adr05_zero_regex_in_citation_ref_and_verifier_plus_bracket_edge_cases`, `test_adr05_hierarchy_helpers_avoid_custom_regex_and_handle_edge_numbers`, `test_old_to_new_index_upgrade_reindex_and_rollback_rehearsal` và 5/5 acceptance hierarchy).
- **Full backend suite + lint/format/typecheck (sau `1517993`):**
  - `ruff format --check myrag tests` → **`108 files already formatted`**
  - `ruff check myrag tests` → **`All checks passed!`**
  - `mypy myrag` → **`Success: no issues found in 55 source files`**
  - `pytest tests/ -q --tb=short` → **`180 passed, 1 warning in 63.54s`**
- **Frontend checks (sau `1517993`, `frontend/` không đổi từ `9ba2325`):**
  - `npm run lint` · `./node_modules/.bin/tsc --noEmit` · `node --test tests/verification.test.mjs` → **PASS (`4 pass, 0 fail`)**
  - `./node_modules/.bin/next build --webpack` → **PASS** (đã chạy tại `9ba2325`, chưa sửa `frontend/` sau đó; tại gốc dùng `npm run build`).

---

## 13. M6 Differential Pha A/B trên `BIEU THUE XNK 2026.04.05 up.xlsx` (Wave 5)

- **Base tích hợp:** `120f879` (`120f879b7f468e8332d1d663df740118827ec4f0` trên `integration/claude-hardening`, đã `git merge --ff-only`)
- **Nguồn kiểm chứng (read-only, bản sao chạy trong `tempfile.TemporaryDirectory()`):**
  - Path: `D:/Learning_Programing/my-project/MyRAG/.agents/data/BIEU THUE XNK 2026.04.05 up.xlsx` (`34,981,208` bytes)
  - SHA-256 trước và sau chạy: `58b22987b2587a90e9cf277e54dade9702fad58fe4f98809f8cbea4b507d9517` (`source_hash_unchanged: True`)
- **Xác nhận mức phù hợp mẫu `BT2026` theo `claude-discuss.md`:**
  - **Đạt chuẩn mẫu `BT2026`:** Tổng **38 sheets** (khớp mốc *"hiện 38"* trong `claude-discuss.md`), có sheet `BT2026` (`19,897` dòng, `101` cột, `16,366` dòng `-`, `2,373` root, `1,158` dòng ghi chú/rỗng: `1` single-cell + `1,157` bắt đầu bằng `(`), độ sâu `1..6` (`max_depth=6`), khoảng cách xa nhất tới root `618` dòng (`EV-NK`), và **13,480 nhóm (`310,993` dòng)** vượt ngưỡng cũ `radius=6` (`1,539` nhóm vượt `40`).

### 13.1. Kết quả Counts, Parity & Mismatches (toàn bộ 38 sheet / 417,485 dòng)

| Chỉ số | Giá trị đo trên bản sao temp | Ghi chú |
|---|---|---|
| Tổng sheet / dòng extract & load DuckDB | `38 sheets` / `417,485 rows` | Extract `24.29s`, DuckDB load `13.14s` |
| Dòng phân loại `-` (`is_dash=True`) | `349,438` | `349,431` có cha, `7` orphan hợp lệ |
| Dòng gốc (`depth=0, is_dash=False`) | `53,448` | Tất cả `parent_row_index=None, parent_context=""` |
| Dòng ghi chú/bỏ qua (`node=None`) | `14,599` | `13,152` single-cell, `199` numeric-only, `1,248` `(...)` |
| **Mismatches Pha A vs Pha B (toàn bộ 417,485 dòng)** | **`0`** | `resolve_parent_context(..., scan_cap=10000)` khớp 100% `parent_context` |
| **Direct DuckDB `TabularStore` check** | **`1,226 checked / 0 mismatches`** | Mẫu phân tầng + toàn bộ orphan trên `fetch_preceding_rows` thật |
| **Lỗi con trỏ `parent_row_index` & rò rỉ note làm cha** | **`0` pointer errors / `0` note leaks** | Toàn bộ `parent_row_index` trỏ tới dòng hợp lệ phía trên |
| Vị trí `7` orphan hợp lệ | `PL1` (`row_index` 7, 8; `depth=1`) & `CPTPP-XK` (`row_index` 9, 12, 15, 18, 21; `depth=3`) | Đều nằm đầu sheet trước root `depth=0` đầu tiên; không bịa cha |

### 13.2. Regression & Validation sau `120f879`
- Bổ sung `test_differential_six_levels_large_group_paren_note_and_rootless_subtree` trong [test_track_a_hierarchy.py](../../../tests/ingest/test_track_a_hierarchy.py#L350-L421) mô phỏng đúng các cấu trúc thực tế của `BT2026` (6 cấp `-`, nhóm `>600` dòng, ghi chú ngoặc đơn nhiều cột và nhánh `depth=3/4` không có root đầu bảng) mà không phụ thuộc file `.xlsx` ngoài git.
- **Hierarchy & Tabular suite:** `pytest tests/rag/test_hierarchy.py tests/ingest/test_track_a_hierarchy.py tests/ingest/test_track_a_tabular.py tests/db/test_tabular_store.py tests/acceptance/test_hierarchy.py -v` → **`16 passed in 7.71s`**
- **Full backend suite + lint/format/typecheck:** `ruff format --check myrag tests` (`116 files already formatted`) · `ruff check myrag tests` (`All checks passed!`) · `mypy myrag` (`Success: no issues found in 55 source files`) · `pytest tests/ -q --tb=short` → **`210 passed, 1 warning in 65.99s`**
- **Khuyến nghị M6 / Pha A:** Dù Pha A và Pha B đạt parity **100% (0/417,485 mismatch)** trên `BIEU THUE XNK 2026.04.05 up.xlsx`, vẫn **giữ fallback Pha A** trong [tabular_query.py](../../../myrag/rag/tabular_query.py#L366-L373) tới khi TechLead/BE xác nhận re-index xong DB thật (nếu có) và bảo đảm `SELECT` luôn có cột `parent_context`.
