import test from "node:test";
import assert from "node:assert/strict";
import { ApiError, isSyncOutcomeUnknownError } from "../src/lib/api.ts";
import {
  deriveVaultStatusDisplay,
  formatSyncProgressLabel,
  getTroubleshootFlowState,
  shouldCheckDiffOnFocus,
} from "../src/lib/knowledgeMaintenance.ts";

const BANNED_DEFAULT_JARGON = [
  "index",
  "reindex",
  "embedding",
  "hash",
  "sha-256",
  "fingerprint",
  "generation",
  "job_id",
  "job id",
  "sqlite",
  "duckdb",
];

function assertNoJargon(text) {
  const low = text.toLowerCase();
  for (const term of BANNED_DEFAULT_JARGON) {
    assert.equal(low.includes(term), false, `Default UI copy must avoid "${term}": ${text}`);
  }
}

test("unknown inspection never shows green synced state", () => {
  const state = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 4, total_chunks: 20, last_indexed_at: "2026-11-29T10:00:00Z" },
    pendingDiff: undefined,
    pendingDiffError: false,
    isCheckingDiff: false,
    lastCheckedAt: null,
    syncStatus: undefined,
    pendingConflictsCount: 0,
  });

  assert.equal(state.inspectionKind, "unknown");
  assert.notEqual(state.tone, "ok");
  assert.match(state.headline, /Chưa kiểm tra thay đổi/);
  assert.equal(state.primaryAction, "check");
  assertNoJargon(`${state.headline} ${state.detail}`);
});

test("zero pending diff shows observed time wording and never claims permanently complete", () => {
  const checkedAt = "2026-11-29T13:40:00Z";
  const state = deriveVaultStatusDisplay({
    tree: {
      collections: [
        {
          name: "policies",
          file_count: 1,
          chunk_count: 4,
          files: [
            {
              id: "f1",
              rel_path: "policies/a.md",
              collection: "policies",
              title: "a.md",
              file_ext: ".md",
              size_bytes: 120,
              track: "track_c",
              status: "indexed",
              status_message: "OK",
              chunk_count: 4,
              indexed_at: "2026-11-29T13:00:00Z",
            },
          ],
        },
      ],
      total_files: 1,
      total_chunks: 4,
      last_indexed_at: "2026-11-29T13:00:00Z",
    },
    pendingDiff: {
      added: [],
      modified: [],
      deleted: [],
      version_pairs: [],
      total_changes: 0,
    },
    pendingDiffError: false,
    isCheckingDiff: false,
    lastCheckedAt: checkedAt,
    syncStatus: undefined,
    pendingConflictsCount: 2,
  });

  assert.equal(state.inspectionKind, "observed_clean");
  assert.equal(state.tone, "ok");
  assert.match(state.headline, /Không thấy thay đổi/);
  assert.equal(state.headline.toLowerCase().includes("đã cập nhật hết"), false);
  assert.equal(state.conflictsCount, 2);
  assertNoJargon(`${state.headline} ${state.detail}`);
});

test("completed sync with file errors surfaces partial warning and stays non-green even when diff is 0", () => {
  const state = deriveVaultStatusDisplay({
    tree: {
      collections: [],
      total_files: 3,
      total_chunks: 10,
      last_indexed_at: "2026-11-29T12:00:00Z",
    },
    pendingDiff: { added: [], modified: [], deleted: [], version_pairs: [], total_changes: 0 },
    pendingDiffError: false,
    isCheckingDiff: false,
    lastCheckedAt: "2026-11-29T12:05:00Z",
    syncStatus: {
      job_id: "job-1",
      status: "completed",
      phase: "completed",
      current_file: "",
      processed_files: 3,
      total_files: 3,
      detail: "Hoàn tất có lỗi",
      result: {
        added: 1,
        updated: 0,
        deleted: 0,
        unchanged: 1,
        skipped: 0,
        errors: ["bad.pdf: Không đọc được file"],
        duration_ms: 900,
      },
      error: "",
      started_at: "2026-11-29T12:00:00Z",
      updated_at: "2026-11-29T12:00:10Z",
    },
    pendingConflictsCount: 0,
  });

  assert.equal(state.indexingKind, "partial_errors");
  assert.notEqual(state.tone, "ok");
  assert.equal(state.tone, "warn");
  assert.match(state.headline, /một phần|chưa đọc được/i);
  assert.equal(state.technicalErrors.length, 1);
  assertNoJargon(`${state.headline} ${state.detail}`);
});

test("sync completed with failed/skipped tree statuses or needs_ocr surfaces non-green partial status after refresh", () => {
  const state = deriveVaultStatusDisplay({
    tree: {
      collections: [
        {
          name: "docs",
          file_count: 2,
          chunk_count: 5,
          files: [
            {
              id: "1",
              rel_path: "docs/ok.md",
              collection: "docs",
              title: "ok.md",
              file_ext: ".md",
              size_bytes: 10,
              track: "c",
              status: "indexed",
              status_message: "",
              chunk_count: 5,
              indexed_at: "2026-11-29T12:00:00Z",
            },
            {
              id: "2",
              rel_path: "docs/scan.pdf",
              collection: "docs",
              title: "scan.pdf",
              file_ext: ".pdf",
              size_bytes: 10,
              track: "c",
              status: "failed",
              status_message: "OCR failed",
              chunk_count: 0,
              indexed_at: "2026-11-29T12:00:00Z",
            },
          ],
        },
      ],
      total_files: 2,
      total_chunks: 5,
      last_indexed_at: "2026-11-29T12:00:00Z",
    },
    pendingDiff: { added: [], modified: [], deleted: [], version_pairs: [], total_changes: 0 },
    pendingDiffError: false,
    isCheckingDiff: false,
    lastCheckedAt: "2026-11-29T12:10:00Z",
    syncStatus: undefined,
    pendingConflictsCount: 0,
  });

  assert.equal(state.indexingKind, "partial_errors");
  assert.notEqual(state.tone, "ok");
  assert.equal(state.failedFileCount, 1);
});

test("diff error preserves access failure without pretending empty or healthy", () => {
  const state = deriveVaultStatusDisplay({
    tree: undefined,
    pendingDiff: undefined,
    pendingDiffError: true,
    pendingDiffErrorMessage: "Không truy cập được thư mục nguồn",
    isCheckingDiff: false,
    lastCheckedAt: null,
    syncStatus: undefined,
    pendingConflictsCount: 0,
  });

  assert.equal(state.inspectionKind, "error");
  assert.equal(state.tone, "destructive");
  assert.match(state.headline, /Không thể kiểm tra thư mục/);
  assertNoJargon(`${state.headline} ${state.detail}`);
});

test("focus re-check enforces 5-minute cooldown and single-flight guard", () => {
  const base = 1_700_000_000_000;
  assert.equal(
    shouldCheckDiffOnFocus({
      lastCheckedAtMs: null,
      nowMs: base,
      isChecking: false,
      isSyncing: false,
    }),
    true
  );
  assert.equal(
    shouldCheckDiffOnFocus({
      lastCheckedAtMs: base,
      nowMs: base + 4 * 60 * 1000,
      isChecking: false,
      isSyncing: false,
    }),
    false
  );
  assert.equal(
    shouldCheckDiffOnFocus({
      lastCheckedAtMs: base,
      nowMs: base + 5 * 60 * 1000,
      isChecking: false,
      isSyncing: false,
    }),
    true
  );
  assert.equal(
    shouldCheckDiffOnFocus({
      lastCheckedAtMs: base,
      nowMs: base + 10 * 60 * 1000,
      isChecking: true,
      isSyncing: false,
    }),
    false
  );
});

test("progress label avoids fake 100 percent when total_files is zero or missing", () => {
  const unknownTotal = formatSyncProgressLabel({
    job_id: "j1",
    status: "running",
    phase: "scanning",
    current_file: "",
    processed_files: 0,
    total_files: 0,
    detail: "",
    result: null,
    error: "",
    started_at: "",
    updated_at: "",
  });
  assert.equal(unknownTotal.percent, null);
  assert.match(unknownTotal.label, /Đang kiểm tra thư mục/);

  const active = formatSyncProgressLabel({
    job_id: "j2",
    status: "running",
    phase: "indexing",
    current_file: "doc.pdf",
    processed_files: 3,
    total_files: 10,
    detail: "Đang đọc doc.pdf",
    result: null,
    error: "",
    started_at: "",
    updated_at: "",
  });
  assert.equal(active.percent, 30);
  assert.equal(active.countLabel, "3/10");
});

test("KM07 troubleshoot state enforces explicit unknown estimates and disables unbacked rebuild", () => {
  const blocked = getTroubleshootFlowState({
    maintenanceContractReady: false,
    totalFiles: 12,
    phase: "idle",
  });

  assert.equal(blocked.actionEnabled, false);
  assert.equal(blocked.costLabel, "Chưa ước tính được chi phí");
  assert.equal(blocked.durationLabel, "Chưa ước tính được thời gian");
  assert.match(blocked.pauseWarning, /tạm ngừng gửi câu hỏi/i);
  assert.match(blocked.sourceSafetyNote, /File gốc không thay đổi/i);
  assertNoJargon(`${blocked.title} ${blocked.description} ${blocked.blockerNotice}`);

  const recoveryFailed = getTroubleshootFlowState({
    maintenanceContractReady: true,
    totalFiles: 12,
    phase: "recovery_failed",
  });
  assert.equal(recoveryFailed.tone, "destructive");
  assert.match(recoveryFailed.headline, /Chưa thể dùng hỏi đáp/);
  assert.match(recoveryFailed.headline, /Lịch sử trò chuyện vẫn được giữ/);
});

test("BE inspection null never shows green synced state", () => {
  const state = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 3, total_chunks: 10, last_indexed_at: "2026-11-29T10:00:00Z" },
    inspection: null,
    inspectionError: false,
    isCheckingDiff: false,
    lastCheckedAt: null,
    syncStatus: undefined,
    pendingConflictsCount: 0,
  });

  assert.equal(state.inspectionKind, "unknown");
  assert.notEqual(state.tone, "ok");
  assert.equal(state.checkedTimeText, null);
  assert.equal(state.primaryAction, "check");
  assertNoJargon(`${state.headline} ${state.detail}`);
});

test("BE inspection with root_accessible=false surfaces destructive error state", () => {
  const state = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 3, total_chunks: 10, last_indexed_at: "2026-11-29T10:00:00Z" },
    inspection: {
      checked_at: "2026-11-30T00:15:00Z",
      last_sync_status: "completed",
      last_sync_at: "2026-11-29T10:00:00Z",
      last_sync_errors: [],
      scan_complete: false,
      root_accessible: false,
      scan_errors: ["Vault directory does not exist"],
      scan_skipped: [],
      added: [],
      modified: [],
      deleted: [],
      pending_changes: null,
      file_errors: [],
      unsupported: [],
      integrity: "unknown",
      compatibility: "unknown",
      conflict_coverage: "unknown",
      generation: null,
    },
    inspectionError: false,
    isCheckingDiff: false,
    lastCheckedAt: "2026-11-30T00:15:00Z",
    syncStatus: undefined,
    pendingConflictsCount: 0,
  });

  assert.equal(state.inspectionKind, "error");
  assert.equal(state.tone, "destructive");
  assert.match(state.headline, /Không thể kiểm tra thư mục/);
  assert.ok(state.technicalErrors.includes("Vault directory does not exist"));
  assertNoJargon(`${state.headline} ${state.detail}`);
});

test("BE inspection with scan_complete=false and pending_changes=null never reports 0 changes or ok", () => {
  const state = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 3, total_chunks: 10, last_indexed_at: "2026-11-29T10:00:00Z" },
    inspection: {
      checked_at: "2026-11-30T00:15:00Z",
      last_sync_status: "completed",
      last_sync_at: "2026-11-29T10:00:00Z",
      last_sync_errors: [],
      scan_complete: false,
      root_accessible: true,
      scan_errors: ["PermissionError on private/"],
      scan_skipped: ["private/"],
      added: [],
      modified: [],
      deleted: [],
      pending_changes: null,
      file_errors: [],
      unsupported: [],
      integrity: "unknown",
      compatibility: "unknown",
      conflict_coverage: "unknown",
      generation: null,
    },
    inspectionError: false,
    isCheckingDiff: false,
    lastCheckedAt: "2026-11-30T00:15:00Z",
    syncStatus: undefined,
    pendingConflictsCount: 0,
  });

  assert.equal(state.inspectionKind, "partial");
  assert.notEqual(state.tone, "ok");
  assert.equal(state.tone, "warn");
  assert.equal(state.pendingChangesCount, null);
  assert.equal(state.scanComplete, false);
  assert.equal(state.scanSkippedCount, 1);
  assert.equal(state.headline.includes("0 thay đổi"), false);
  assert.match(state.headline, /chưa trọn vẹn|chưa quét hết/i);
  assertNoJargon(`${state.headline} ${state.detail}`);
});

test("BE inspection clean snapshot shows observed clean and exposes unknown integrity dimensions", () => {
  const state = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 2, total_chunks: 8, last_indexed_at: "2026-11-29T10:00:00Z" },
    inspection: {
      checked_at: "2026-11-30T00:20:00Z",
      last_sync_status: "completed",
      last_sync_at: "2026-11-29T10:00:00Z",
      last_sync_errors: [],
      scan_complete: true,
      root_accessible: true,
      scan_errors: [],
      scan_skipped: [],
      added: [],
      modified: [],
      deleted: [],
      pending_changes: 0,
      file_errors: [],
      unsupported: [],
      integrity: "unknown",
      compatibility: "unknown",
      conflict_coverage: "unknown",
      generation: null,
    },
    inspectionError: false,
    isCheckingDiff: false,
    lastCheckedAt: "2026-11-30T00:20:00Z",
    syncStatus: undefined,
    pendingConflictsCount: 0,
  });

  assert.equal(state.inspectionKind, "observed_clean");
  assert.equal(state.tone, "ok");
  assert.equal(state.pendingChangesCount, 0);
  assert.match(state.headline, /Không thấy thay đổi/);
  assert.deepEqual(state.unknownDimensions, ["integrity", "compatibility", "conflict_coverage"]);
  assertNoJargon(`${state.headline} ${state.detail}`);
});

test("BE inspection surfaces pending changes, file_errors, and unsupported without over-claiming", () => {
  const changed = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 2, total_chunks: 8, last_indexed_at: "2026-11-29T10:00:00Z" },
    inspection: {
      checked_at: "2026-11-30T00:20:00Z",
      last_sync_status: "completed",
      last_sync_at: "2026-11-29T10:00:00Z",
      last_sync_errors: [],
      scan_complete: true,
      root_accessible: true,
      scan_errors: [],
      scan_skipped: [],
      added: ["new.md"],
      modified: ["edit.docx"],
      deleted: [],
      pending_changes: 2,
      file_errors: [],
      unsupported: [],
      integrity: "unknown",
      compatibility: "unknown",
      conflict_coverage: "unknown",
      generation: null,
    },
    inspectionError: false,
    isCheckingDiff: false,
    lastCheckedAt: null,
    syncStatus: undefined,
    pendingConflictsCount: 0,
  });

  assert.equal(changed.inspectionKind, "changed");
  assert.equal(changed.tone, "warn");
  assert.equal(changed.primaryAction, "sync");
  assert.equal(changed.diffCounts?.added, 1);
  assert.equal(changed.diffCounts?.modified, 1);

  const unsupportedOnly = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 2, total_chunks: 8, last_indexed_at: "2026-11-29T10:00:00Z" },
    inspection: {
      checked_at: "2026-11-30T00:20:00Z",
      last_sync_status: "completed",
      last_sync_at: "2026-11-29T10:00:00Z",
      last_sync_errors: [],
      scan_complete: true,
      root_accessible: true,
      scan_errors: [],
      scan_skipped: [],
      added: [],
      modified: [],
      deleted: [],
      pending_changes: 0,
      file_errors: [],
      unsupported: ["photo.png"],
      integrity: "unknown",
      compatibility: "unknown",
      conflict_coverage: "unknown",
      generation: null,
    },
    inspectionError: false,
    isCheckingDiff: false,
    lastCheckedAt: null,
    syncStatus: undefined,
    pendingConflictsCount: 0,
  });

  assert.equal(unsupportedOnly.indexingKind, "unsupported_only");
  assert.equal(unsupportedOnly.tone, "warn");
  assert.equal(unsupportedOnly.unsupportedFileCount, 1);
  assertNoJargon(`${changed.headline} ${changed.detail} ${unsupportedOnly.headline} ${unsupportedOnly.detail}`);
});

test("BE sync job completed_with_errors stays warn even when result.errors is empty (scan_complete=false)", () => {
  const state = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 2, total_chunks: 8, last_indexed_at: "2026-11-29T10:00:00Z" },
    inspection: undefined,
    inspectionError: false,
    isCheckingDiff: false,
    lastCheckedAt: null,
    syncStatus: {
      job_id: "job-cwe",
      status: "completed_with_errors",
      phase: "completed",
      current_file: "",
      processed_files: 2,
      total_files: 2,
      detail: "Hoàn tất nhưng quét chưa đủ thư mục",
      result: {
        added: 0,
        updated: 1,
        deleted: 0,
        unchanged: 1,
        skipped: 0,
        errors: [],
        duration_ms: 400,
        scan_complete: false,
        outcome: "completed_with_errors",
      },
      error: "",
      started_at: "2026-11-30T00:00:00Z",
      updated_at: "2026-11-30T00:00:05Z",
    },
    pendingConflictsCount: 0,
  });

  assert.equal(state.indexingKind, "partial_errors");
  assert.equal(state.tone, "warn");
  assert.equal(state.syncOutcome, "completed_with_errors");
  assertNoJargon(`${state.headline} ${state.detail}`);
});

test("BE shutdown interruption (status=failed, phase=cancelled) reports interrupted update honestly", () => {
  const state = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 2, total_chunks: 8, last_indexed_at: "2026-11-29T10:00:00Z" },
    inspection: undefined,
    inspectionError: false,
    isCheckingDiff: false,
    lastCheckedAt: null,
    syncStatus: {
      job_id: "job-int",
      status: "failed",
      phase: "cancelled",
      current_file: "big.pdf",
      processed_files: 1,
      total_files: 5,
      detail: "",
      result: null,
      error: "Interrupted by server shutdown",
      started_at: "2026-11-30T00:00:00Z",
      updated_at: "2026-11-30T00:00:05Z",
    },
    pendingConflictsCount: 0,
  });

  assert.equal(state.indexingKind, "failed");
  assert.equal(state.tone, "destructive");
  assert.match(state.headline, /gián đoạn/i);
  assert.equal(state.primaryAction, "check");
  assert.ok(state.technicalErrors.includes("Interrupted by server shutdown"));
  assertNoJargon(`${state.headline} ${state.detail}`);
});

test("HTTP 409 sync_outcome_unknown blocks auto-retry and stays non-green even if syncStatus is running", () => {
  const state = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 3, total_chunks: 12, last_indexed_at: "2026-11-30T01:00:00Z" },
    inspection: undefined,
    inspectionError: false,
    isCheckingDiff: false,
    lastCheckedAt: null,
    syncStatus: {
      job_id: "job-other",
      status: "running",
      phase: "indexing",
      current_file: "b.pdf",
      processed_files: 1,
      total_files: 4,
      detail: "Đang đọc b.pdf",
      result: null,
      error: "",
      started_at: "2026-11-30T02:00:00Z",
      updated_at: "2026-11-30T02:00:05Z",
    },
    syncOutcomeUnknown: true,
    syncOutcomeUnknownMessage: "HTTP 409 (sync_outcome_unknown): Không thể xác định kết quả đồng bộ hiện tại; không tự chạy lại.",
    nowMs: Date.parse("2026-11-30T02:00:10Z"),
    pendingConflictsCount: 0,
  });

  assert.equal(state.syncOutcomeUnknown, true);
  assert.equal(state.tone, "warn");
  assert.equal(state.primaryAction, "check");
  assert.match(state.headline, /Chưa xác định được kết quả.*không tự chạy lại/i);
  assert.ok(state.technicalErrors.some((e) => e.includes("sync_outcome_unknown")));
  assertNoJargon(`${state.headline} ${state.detail}`);
});

test("stale running job from crashed/other process switches from optimistic running to uncertain warn", () => {
  const staleState = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 3, total_chunks: 12, last_indexed_at: "2026-11-30T01:00:00Z" },
    inspection: undefined,
    inspectionError: false,
    isCheckingDiff: false,
    lastCheckedAt: null,
    syncStatus: {
      job_id: "job-crashed",
      status: "running",
      phase: "indexing",
      current_file: "big.pdf",
      processed_files: 1,
      total_files: 5,
      detail: "Đang đọc big.pdf",
      result: null,
      error: "",
      started_at: "2026-11-30T01:00:00Z",
      updated_at: "2026-11-30T01:00:05Z",
    },
    nowMs: Date.parse("2026-11-30T01:05:00Z"),
    pendingConflictsCount: 0,
  });

  assert.equal(staleState.indexingKind, "running");
  assert.equal(staleState.isRunningStale, true);
  assert.equal(staleState.tone, "warn");
  assert.equal(staleState.primaryAction, "check");
  assert.match(staleState.headline, /chưa chắc chắn|không thấy tiến độ mới/i);
  assertNoJargon(`${staleState.headline} ${staleState.detail}`);

  const freshState = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 3, total_chunks: 12, last_indexed_at: "2026-11-30T01:00:00Z" },
    inspection: undefined,
    inspectionError: false,
    isCheckingDiff: false,
    lastCheckedAt: null,
    syncStatus: {
      job_id: "job-live",
      status: "running",
      phase: "indexing",
      current_file: "big.pdf",
      processed_files: 1,
      total_files: 5,
      detail: "Đang đọc big.pdf",
      result: null,
      error: "",
      started_at: "2026-11-30T01:00:00Z",
      updated_at: "2026-11-30T01:00:20Z",
    },
    nowMs: Date.parse("2026-11-30T01:00:25Z"),
    pendingConflictsCount: 0,
  });

  assert.equal(freshState.isRunningStale, false);
  assert.equal(freshState.tone, "neutral");
  assert.equal(freshState.primaryAction, "none");
});

test("BE sync status unknown and explicit interrupted never trigger auto-retry or green status", () => {
  const unknownState = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 3, total_chunks: 12, last_indexed_at: "2026-11-30T01:00:00Z" },
    inspection: undefined,
    inspectionError: false,
    isCheckingDiff: false,
    lastCheckedAt: null,
    syncStatus: {
      job_id: "job-unk",
      status: "unknown",
      phase: "indexing",
      current_file: "",
      processed_files: 2,
      total_files: 5,
      detail: "",
      result: null,
      error: "Process exited unexpectedly",
      started_at: "2026-11-30T01:00:00Z",
      updated_at: "2026-11-30T01:01:00Z",
    },
    pendingConflictsCount: 0,
  });

  assert.equal(unknownState.indexingKind, "unknown");
  assert.equal(unknownState.tone, "warn");
  assert.equal(unknownState.primaryAction, "check");
  assert.equal(unknownState.syncOutcome, "unknown");
  assert.match(unknownState.headline, /Chưa xác định được kết quả/i);
  assertNoJargon(`${unknownState.headline} ${unknownState.detail}`);

  const interruptedState = deriveVaultStatusDisplay({
    tree: { collections: [], total_files: 3, total_chunks: 12, last_indexed_at: "2026-11-30T01:00:00Z" },
    inspection: undefined,
    inspectionError: false,
    isCheckingDiff: false,
    lastCheckedAt: null,
    syncStatus: {
      job_id: "job-interrupted",
      status: "interrupted",
      phase: "interrupted",
      current_file: "",
      processed_files: 2,
      total_files: 5,
      detail: "",
      result: null,
      error: "Worker terminated before commit",
      started_at: "2026-11-30T01:00:00Z",
      updated_at: "2026-11-30T01:01:00Z",
    },
    pendingConflictsCount: 0,
  });

  assert.equal(interruptedState.indexingKind, "failed");
  assert.equal(interruptedState.tone, "destructive");
  assert.equal(interruptedState.primaryAction, "check");
  assert.equal(interruptedState.syncOutcome, "interrupted");
  assert.match(interruptedState.headline, /gián đoạn/i);
  assertNoJargon(`${interruptedState.headline} ${interruptedState.detail}`);
});

test("ApiError preserves HTTP 409 sync_outcome_unknown for non-retrying FE guard", () => {
  const err409 = new ApiError(
    "Không thể xác định kết quả đồng bộ hiện tại; không tự chạy lại.",
    409,
    "sync_outcome_unknown"
  );
  assert.equal(isSyncOutcomeUnknownError(err409), true);
  assert.equal(err409 instanceof Error, true);

  const err409NoCode = new ApiError("Conflict", 409, null);
  assert.equal(isSyncOutcomeUnknownError(err409NoCode), true);

  const err500 = new ApiError("Internal error", 500, "internal_error");
  assert.equal(isSyncOutcomeUnknownError(err500), false);
  assert.equal(isSyncOutcomeUnknownError(new Error("generic")), false);
});
