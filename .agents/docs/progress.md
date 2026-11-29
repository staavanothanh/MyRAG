# MyRAG — Project Progress Tracker

- **Last Updated:** 2026-11-29
- **Source of Truth Spec:** [discuss3.md](./discuss3.md) · [Phase 0 Report](./phase0-report.md) · [ADRs](./adrs/README.md)

---

## Overall Phase Roadmap

| Phase | Scope | Status | Commits / Notes |
|---|---|---|---|
| **Phase 0** | Validation Prototype & Baseline Eval (`0a`–`0e`) | **DONE (5/5 PASS)** | Baseline Hybrid `13/20 (65%)` → Chốt 2 `clef-flash` `20/20 (100%)` |
| **Phase 1** | Repo Reset (`1A`–`1C`), Clean `myrag/` Core, Track C, Chốt 2, Single-Screen UI | **DONE** | `702c35b` (vertical slice), `a044bfe` (hydration fix) |
| **Phase 2** | Hard Formats (Track A DuckDB + Track B Vision PDF), Chốt 1 Router, Chốt 3 Verifier, Page/Table Previews | **DONE** | `7d377e1` (Slices `2.1`–`2.6` + `/code-review` fixes) |
| **Phase 3** | `/memory` (3 modes + `Vault/.memory/memories.md`), `/docs-update` Conflict Resolver, Google Drive 1-Way Mirror | **DONE** | `2bb08e1` (Slices `3.1`–`3.6` + `/code-review` fixes) |
| **Phase 4** | Structured Tree Nav, Pre-Phase 4 Security Gate, Telemetry Calibration, 100-Q Golden Eval & Mobile PWA | **DONE** | Slices `4.1`–`4.6` + Two-Axis `/code-review` fixes verified |

---

## `/ask-matt` Skill Routing Applied (Phases 2–4)

Following [ask-matt SKILL.md](../../skills/ask-matt/SKILL.md) with architecture settled in [discuss3.md](./discuss3.md):
1. **`/codebase-design`** — Kept deep modules (`TreeNavigator`, `MemoryManager`, `ConflictResolver`, `GoogleDriveMirror` + `GoogleDriveClient` seam, `DefaultCloudflareAccessVerifier`, `TabularStore`, `LayoutVisionPDFTrack`, `SystemOneJudge`) behind small interfaces with centralized threshold resolution (`resolve_runtime_thresholds`).
2. **`/tdd`** — Worked vertical red → green slices (`4.1` through `4.6`), testing at public seams with temp SQLite/DuckDB/Vault and fake AI/GDrive adapters.
3. **`/typesafe-ai`** — Atomic `noul`s in `SystemOneJudge` for Chốt 1 (`structured_doc_tree`), `score_tree_nodes`, durable memory, semantic conflict detection, and Chốt 3 verification; strict fail-loud contracts.
4. **`/code-review`** — Ran parallel two-axis review (`Standards` + `Spec` against `2bb08e1`), resolving every finding: centralized 9-threshold resolution + `DEFAULT_APP_SETTINGS`, wired `verification_risk_max` runtime override and `chot3_verifier` status/accept telemetry (`chot3_recent`), fixed `TreeNavigator` `root_fallbacks` candidate slicing, cleaned stale `document_trees` rows on file update/skip, skipped fenced code blocks in Markdown trees, hardened `Cf-Access-Jwt-Assertion` (`nbf` parsing, JWT email claim enforcement, JWKS `kid` rotation refresh, verified CF IP extraction before rate-limit, security headers on error responses), added authenticated page preview image fetching in `CitationInspector`, and converted `SettingsDialog` to cleanly mount fresh state on open with `try/catch` error toasts.

---

## Phase 4 Breakdown (Slices `4.1` – `4.6`)

| Slice | Deliverable | Skills | Status |
|---|---|---|---|
| **4.1** | Migration `004` (`document_trees`), domain-agnostic `$0` `doc_tree.py` (PDF outline / Markdown headings / page windows), `LocalStore` tree & range lookup, `VaultSync` hook & cleanup | `/codebase-design`, `/tdd` | **DONE** |
| **4.2** | `TreeNavigator`, `SystemOneJudge.score_tree_nodes`, Chốt 1 `structured_doc_tree` route, `_retrieve_tree_plus_hybrid`, enriched Chốt 2 telemetry metadata | `/typesafe-ai`, `/codebase-design`, `/tdd` | **DONE** |
| **4.3** | Pre-Phase 4 Security Gate (`myrag/api/security.py`: `SlidingWindowRateLimiter`, RS256 JWKS `DefaultCloudflareAccessVerifier`, fail-closed `cloudflare_tunnel` >= 16-char token gate, security headers, `.env.example`) | `/codebase-design`, `/tdd` | **DONE** |
| **4.4** | Telemetry aggregation (`get_telemetry_summary`), `calibration.py` threshold diagnostics, `/api/telemetry/summary`, `/api/telemetry/apply-calibration`, `/api/settings/security`, `/api/vault/trees/{file_id}` | `/typesafe-ai`, `/codebase-design`, `/tdd` | **DONE** |
| **4.5** | `myrag/eval/` 100-question balanced Golden Eval suite (4 x 25 groups), self-contained fixtures, strictly non-circular deterministic scorer, Baseline vs MyRAG CLI/test runner (`100%` vs `52%` offline) | `/tdd`, `/codebase-design` | **DONE** |
| **4.6** | Mobile PWA (`manifest.webmanifest`, `sw.js` bypassing `/api/`, `Viewport` meta, `h-dvh`, slide-over `CitationInspector` with auth image loader, 3-tab `SettingsDialog`), `/code-review`, gates & commit | `/code-review`, `/tdd` | **DONE** |

---

## Latest Verification Gates

- **Backend baseline at `47cfe5c` (2026-11-29, `pytest tests/ -q`):** **54 passed**, 1 warning, 44.95s; pytest-asyncio also warns about unspecified fixture loop scope. The historical offline golden comparison is not a live-model accuracy measurement.
- **Static baseline at `47cfe5c` (`mypy myrag` + `ruff check myrag tests`):** **0 issues** (`mypy`: 50 source files; `ruff`: All checks passed)
- **Current integrated artifact `80777e6` (2026-11-29, TechLead):** `pytest tests/ -q --tb=short`: **196 passed**, 1 warning, 89.03s. `ruff check myrag tests`: PASS; `ruff format --check myrag tests`: **109 files**; `mypy myrag`: PASS, **55 source files**.
- **Current frontend on `80777e6` (TechLead):** `npm run lint`: PASS; `node --test tests/verification.test.mjs`: **4 passed**; default `npm run build` (Turbopack): PASS, including TypeScript and five generated pages. Node warns about module type; no failed check. Browser E2E is a separate, still-open gate.

## Claude hardening delivery (2026-11-29)

- `1519553` already implemented the core architecture of discuss4; its five open trade-offs remain the hardening scope.
- `cff11b0`, `65397de`, `47cfe5c` implemented three UX milestones related to discuss5; commit presence is not full acceptance evidence.
- M0 baseline is green. [ADR-09](./adrs/0009-evidence-identity-budget-coverage.md) records the new contracts. Automated M1–M4 regressions are green on the integrated artifact; independent final acceptance is still pending.
- Implementation follows [claude-discuss.md](./claude-discuss.md), with ownership, gates, migration boundaries and evidence in [technical-delivery-claude-plan.md](./technical-delivery-claude-plan.md).
- Integration branch: `integration/claude-hardening`; separate X/Y/QA worktrees. No Git remote is configured, so GitHub PR publication is not yet available.
- M5 instrumentation is connected to public chat and tested; real-provider route p50/p95 measurements remain open. Only the presence of provider environment variable names was checked: none was present in this shell. No `.env` or secret was read; this does not establish the absence of saved credentials elsewhere.
- M6 two-pass ingest and old-to-new backup/re-index/rollback rehearsal pass on temporary copies. Default `data/vault` is absent here; no BT2026 differential or real-index mutation was performed. Phase A remains enabled until real-sample parity is established.
- Final integration `80777e6` includes the parsed-table evidence-identity fix and removal of newly added custom regexes. Independent QA, browser E2E and real-provider measurements remain open. **Release HOLD; not merged to `main`.**
