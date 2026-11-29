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
- **Final reviewed integration `16b43b2` (2026-11-29, TechLead):** `pytest tests/ -q --tb=short`: **216 passed**, 1 warning, **78.46s**, exit 0. `ruff check myrag tests scripts/m5_live_runner.py`: PASS; `ruff format --check myrag tests scripts/m5_live_runner.py`: **119 files**; `mypy myrag`: PASS, **55 source files**. All commands exited 0.
- **Frontend on `16b43b2` (TechLead):** `npm run lint`: PASS; `node --test tests/verification.test.mjs`: **4 passed**; default `npm run build` (Turbopack): PASS, including TypeScript and five generated pages. Node module-type and Python dependency deprecation warnings remain non-blocking. QA browser desktop/dev/excerpt journeys passed separately; production-build browser, PDF canvas and full mobile/focus coverage remain unverified.

## Claude hardening delivery (2026-11-29)

- `1519553` already implemented the core architecture of discuss4; its five open trade-offs remain the hardening scope.
- `cff11b0`, `65397de`, `47cfe5c` implemented three UX milestones related to discuss5; commit presence is not full acceptance evidence.
- M0–M4 implementation and scoped independent acceptance are green. [ADR-09](./adrs/0009-evidence-identity-budget-coverage.md) records the contracts. Scope isolation, parsed SQL source identity, hierarchy and citation coverage regressions are included; no test was skipped or weakened to obtain approval.
- Implementation follows [claude-discuss.md](./claude-discuss.md), with ownership, gates, migration boundaries and evidence in [technical-delivery-claude-plan.md](./technical-delivery-claude-plan.md).
- Integration branch: `integration/claude-hardening`; separate X/Y/QA worktrees. No Git remote is configured, so GitHub PR publication is not yet available.
- **M5: measurement-only merge approved with explicit limits.** The real-provider pilot on source `159eda2` completed **4/4** requests and **17 HTTP 200** responses in **29.18s**. Direct and tabular SQL each have **n=2**, not production percentiles. `clarify` and other retrieval routes remain **unobserved live**; usage/cost and raw per-request timing evidence remain unavailable. Configuration is no longer blocked. See [pilot](./reports/m5-live-pilot.md) and [independent QA](./reports/qa-m5-live-final-48bdf92.md).
- **M6: sample differential and temporary upgrade/rollback accepted.** FE reports 0 parity mismatches across 417,485 rows/38 sheets; QA independently checked 720 stratified rows through real DuckDB with 0 mismatches. Workbook source hash remained unchanged. `.agents/data` is test data; the real Vault is `D:/MyRAG_Vault`. No real Vault/index was changed or re-indexed. Keep Phase A fallback until an actual index rollout is separately needed and verified.
- **TechLead decision: approve local `main` merge, READY WITH RISKS for hardening/measurement-only delivery.** Final reviewed artifact `16b43b2` contains QA approval; application/scripts/tests match the live source `159eda2`. Keep sequential routing and Phase A; do not expand paid samples without price/quota controls. This is not certification of production SLA, full live-route coverage, semantic live correctness or deployment readiness. Git records the actual merge; no remote is configured and no GitHub PR/push is claimed.
