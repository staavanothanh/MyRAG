import type {
  InspectionFileError,
  KnowledgeInspectionResponse,
  PendingDiffResponse,
  SyncJobStatusResponse,
  VaultTreeResponse,
} from "@/lib/api";

export const FOCUS_RECHECK_COOLDOWN_MS = 5 * 60 * 1000;
export const STALE_RUNNING_JOB_MS = 2 * 60 * 1000;

export type InspectionStateKind =
  | "unknown"
  | "checking"
  | "partial"
  | "changed"
  | "observed_clean"
  | "error";

export type IndexingStateKind =
  | "unknown"
  | "empty_unindexed"
  | "running"
  | "partial_errors"
  | "unsupported_only"
  | "failed"
  | "ready";

export type MaintenanceTone = "neutral" | "ok" | "warn" | "destructive";

export type InspectionUnknownDimension =
  | "integrity"
  | "compatibility"
  | "conflict_coverage";

export interface VaultStatusInput {
  tree: VaultTreeResponse | undefined;
  inspection?: KnowledgeInspectionResponse | null;
  inspectionError?: boolean;
  inspectionErrorMessage?: string;
  pendingDiff?: PendingDiffResponse;
  pendingDiffError?: boolean;
  pendingDiffErrorMessage?: string;
  isCheckingDiff: boolean;
  lastCheckedAt: string | null;
  syncStatus: SyncJobStatusResponse | undefined;
  syncOutcomeUnknown?: boolean;
  syncOutcomeUnknownMessage?: string;
  nowMs?: number;
  pendingConflictsCount: number;
}

export interface VaultStatusDisplay {
  inspectionKind: InspectionStateKind;
  indexingKind: IndexingStateKind;
  tone: MaintenanceTone;
  headline: string;
  detail: string;
  checkedTimeText: string | null;
  syncedTimeText: string | null;
  primaryAction: "check" | "sync" | "retry" | "none";
  conflictsCount: number;
  failedFileCount: number;
  unsupportedFileCount: number;
  pendingChangesCount: number | null;
  scanComplete: boolean | null;
  scanSkippedCount: number;
  scanSkippedPaths: string[];
  diffCounts: { added: number; modified: number; deleted: number } | null;
  unsupportedPaths: string[];
  fileErrorItems: InspectionFileError[];
  unknownDimensions: InspectionUnknownDimension[];
  syncOutcome:
    | "idle"
    | "running"
    | "completed"
    | "completed_with_errors"
    | "failed"
    | "interrupted"
    | "unknown"
    | null;
  syncOutcomeUnknown: boolean;
  isRunningStale: boolean;
  technicalErrors: string[];
  technicalJobId: string | null;
}

export function isSyncRunningStale(
  syncStatus: SyncJobStatusResponse | undefined,
  nowMs?: number,
  thresholdMs = STALE_RUNNING_JOB_MS
): boolean {
  if (!syncStatus || syncStatus.status !== "running" || nowMs === undefined) {
    return false;
  }
  const refIso = syncStatus.updated_at || syncStatus.started_at;
  if (!refIso) return false;
  const parsed = Date.parse(refIso);
  if (!Number.isFinite(parsed)) return false;
  return nowMs - parsed >= thresholdMs;
}

export function formatLocalTimeShort(isoOrDate: string | number | null | undefined): string | null {
  if (isoOrDate === null || isoOrDate === undefined || isoOrDate === "") {
    return null;
  }
  const date = new Date(isoOrDate);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  const day = String(date.getDate()).padStart(2, "0");
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const hours = String(date.getHours()).padStart(2, "0");
  const mins = String(date.getMinutes()).padStart(2, "0");
  return `${hours}:${mins} · ${day}/${month}`;
}

export function shouldCheckDiffOnFocus(params: {
  lastCheckedAtMs: number | null;
  nowMs: number;
  isChecking: boolean;
  isSyncing: boolean;
  minIntervalMs?: number;
}): boolean {
  if (params.isChecking || params.isSyncing) {
    return false;
  }
  if (params.lastCheckedAtMs === null) {
    return true;
  }
  const cooldown = params.minIntervalMs ?? FOCUS_RECHECK_COOLDOWN_MS;
  return params.nowMs - params.lastCheckedAtMs >= cooldown;
}

export function formatSyncProgressLabel(syncStatus: SyncJobStatusResponse | undefined): {
  label: string;
  countLabel: string | null;
  percent: number | null;
} {
  if (!syncStatus) {
    return { label: "Đang cập nhật kho tài liệu…", countLabel: null, percent: null };
  }
  const phaseMap: Record<string, string> = {
    queued: "Đang chuẩn bị cập nhật kho…",
    scanning: "Đang kiểm tra thư mục…",
    indexing: "Đang đọc tài liệu…",
    syncing: "Đang đọc tài liệu…",
    conflicts: "Đang kiểm tra mâu thuẫn…",
    completed: "Đã hoàn tất lượt cập nhật",
    failed: "Cập nhật thất bại",
    cancelled: "Lần cập nhật đã bị gián đoạn",
  };
  const baseLabel = syncStatus.detail?.trim() || phaseMap[syncStatus.phase] || "Đang cập nhật…";
  const hasKnownTotal = syncStatus.total_files > 0;
  const processed = Math.max(0, syncStatus.processed_files);
  const countLabel = hasKnownTotal ? `${processed}/${syncStatus.total_files}` : null;
  const percent = hasKnownTotal
    ? Math.min(100, Math.round((processed / syncStatus.total_files) * 100))
    : null;
  return { label: baseLabel, countLabel, percent };
}

function summarizeTreeHealth(tree: VaultTreeResponse | undefined): {
  activeFiles: number;
  failedFiles: number;
  unsupportedFiles: number;
} {
  if (!tree) {
    return { activeFiles: 0, failedFiles: 0, unsupportedFiles: 0 };
  }
  let activeFiles = 0;
  let failedFiles = 0;
  let unsupportedFiles = 0;
  for (const col of tree.collections) {
    for (const f of col.files) {
      const isActive = !f.lifecycle_status || f.lifecycle_status === "active";
      if (!isActive) continue;
      activeFiles += 1;
      const st = (f.status || "").toLowerCase();
      if (st === "error" || st === "failed") {
        failedFiles += 1;
      } else if (st === "skipped_unsupported" || st === "unsupported" || st === "needs_ocr") {
        unsupportedFiles += 1;
      }
    }
  }
  return { activeFiles, failedFiles, unsupportedFiles };
}

function collectUniqueErrors(items: string[]): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of items) {
    const clean = raw.trim();
    if (!clean || seen.has(clean)) continue;
    seen.add(clean);
    out.push(clean);
  }
  return out;
}

function getUnknownDimensions(
  inspection: KnowledgeInspectionResponse | null | undefined
): InspectionUnknownDimension[] {
  if (!inspection) return [];
  const unknown: InspectionUnknownDimension[] = [];
  if ((inspection.integrity || "").toLowerCase() === "unknown") unknown.push("integrity");
  if ((inspection.compatibility || "").toLowerCase() === "unknown") unknown.push("compatibility");
  if ((inspection.conflict_coverage || "").toLowerCase() === "unknown") {
    unknown.push("conflict_coverage");
  }
  return unknown;
}

export function deriveVaultStatusDisplay(input: VaultStatusInput): VaultStatusDisplay {
  const {
    tree,
    inspection,
    inspectionError = false,
    inspectionErrorMessage,
    pendingDiff,
    pendingDiffError = false,
    pendingDiffErrorMessage,
    isCheckingDiff,
    lastCheckedAt,
    syncStatus,
    syncOutcomeUnknown = false,
    syncOutcomeUnknownMessage,
    nowMs,
    pendingConflictsCount,
  } = input;

  const checkedTimeText = formatLocalTimeShort(inspection?.checked_at ?? lastCheckedAt);
  const liveHasActiveOutcome = syncStatus !== undefined && syncStatus.status !== "idle";
  const isKnownStatus = (val: string | null | undefined): val is NonNullable<VaultStatusDisplay["syncOutcome"]> =>
    val === "idle" ||
    val === "running" ||
    val === "completed" ||
    val === "completed_with_errors" ||
    val === "failed" ||
    val === "interrupted" ||
    val === "unknown";

  const effectiveOutcomeRaw = liveHasActiveOutcome
    ? syncStatus.result?.outcome ?? syncStatus.status
    : inspection?.last_sync_status ?? null;
  const syncOutcome: VaultStatusDisplay["syncOutcome"] = isKnownStatus(effectiveOutcomeRaw)
    ? effectiveOutcomeRaw
    : effectiveOutcomeRaw
      ? "unknown"
      : null;

  const liveSyncClean =
    syncStatus?.status === "completed" &&
    (syncStatus.result?.errors?.length ?? 0) === 0 &&
    syncStatus.result?.scan_complete !== false &&
    syncStatus.result?.outcome !== "completed_with_errors";
  const persistedSyncClean =
    !liveHasActiveOutcome &&
    inspection?.last_sync_status === "completed" &&
    (inspection.last_sync_errors?.length ?? 0) === 0 &&
    Boolean(inspection.last_sync_at);

  const syncedTimeText = formatLocalTimeShort(
    liveSyncClean
      ? syncStatus?.updated_at
      : persistedSyncClean
        ? inspection?.last_sync_at
        : tree?.last_indexed_at
  );

  const treeHealth = summarizeTreeHealth(tree);
  const jobErrors =
    syncStatus?.status === "completed" || syncStatus?.status === "completed_with_errors"
      ? syncStatus.result?.errors ?? []
      : [];
  const persistedSyncErrors = !liveHasActiveOutcome ? inspection?.last_sync_errors ?? [] : [];
  const fileErrorItems = inspection?.file_errors ?? [];
  const unsupportedPaths = inspection?.unsupported ?? [];
  const scanSkippedPaths = inspection?.scan_skipped ?? [];
  const unknownDimensions = getUnknownDimensions(inspection);

  const totalFailedFiles = Math.max(
    treeHealth.failedFiles,
    fileErrorItems.length,
    jobErrors.length,
    persistedSyncErrors.length
  );
  const totalUnsupportedFiles = Math.max(treeHealth.unsupportedFiles, unsupportedPaths.length);

  const diffCounts = inspection
    ? {
        added: inspection.added.length,
        modified: inspection.modified.length,
        deleted: inspection.deleted.length,
      }
    : pendingDiff
      ? {
          added: pendingDiff.added.length,
          modified: pendingDiff.modified.length,
          deleted: pendingDiff.deleted.length,
        }
      : null;

  const pendingChangesCount: number | null = inspection
    ? inspection.pending_changes
    : pendingDiff
      ? pendingDiff.total_changes
      : null;

  const scanComplete: boolean | null = inspection
    ? inspection.scan_complete
    : pendingDiff
      ? true
      : null;

  const syncPartialOutcome =
    syncStatus?.status === "completed_with_errors" ||
    syncStatus?.result?.outcome === "completed_with_errors" ||
    syncStatus?.result?.scan_complete === false ||
    (!liveHasActiveOutcome && inspection?.last_sync_status === "completed_with_errors");

  const syncFailedOutcome =
    syncStatus?.status === "failed" ||
    syncStatus?.status === "interrupted" ||
    (!liveHasActiveOutcome &&
      (inspection?.last_sync_status === "failed" ||
        inspection?.last_sync_status === "interrupted"));

  const isInterruptedFailure =
    syncStatus?.status === "interrupted" ||
    (syncStatus?.status === "failed" && syncStatus?.phase === "cancelled") ||
    (!liveHasActiveOutcome && inspection?.last_sync_status === "interrupted");

  const syncUnknownOutcome =
    syncOutcomeUnknown ||
    syncOutcome === "unknown" ||
    (liveHasActiveOutcome && !isKnownStatus(syncStatus?.status));

  const runningStale = isSyncRunningStale(syncStatus, nowMs);

  let inspectionKind: InspectionStateKind = "unknown";
  if (isCheckingDiff) {
    inspectionKind = "checking";
  } else if (inspectionError || pendingDiffError || inspection?.root_accessible === false) {
    inspectionKind = "error";
  } else if (inspection) {
    if (!inspection.scan_complete || inspection.pending_changes === null) {
      inspectionKind = "partial";
    } else if (
      inspection.pending_changes > 0 ||
      inspection.added.length + inspection.modified.length + inspection.deleted.length > 0
    ) {
      inspectionKind = "changed";
    } else {
      inspectionKind = "observed_clean";
    }
  } else if (pendingDiff) {
    inspectionKind = pendingDiff.total_changes > 0 ? "changed" : "observed_clean";
  }

  let indexingKind: IndexingStateKind = "unknown";
  if (syncStatus?.status === "running") {
    indexingKind = "running";
  } else if (syncFailedOutcome) {
    indexingKind = "failed";
  } else if (syncUnknownOutcome) {
    indexingKind = "unknown";
  } else if (totalFailedFiles > 0 || syncPartialOutcome) {
    indexingKind = "partial_errors";
  } else if (totalUnsupportedFiles > 0) {
    indexingKind = "unsupported_only";
  } else if (!tree) {
    indexingKind = "unknown";
  } else if (tree.total_files === 0) {
    indexingKind = "empty_unindexed";
  } else {
    indexingKind = "ready";
  }

  const rawTechnicalErrors: string[] = [];
  if (syncOutcomeUnknown && syncOutcomeUnknownMessage) {
    rawTechnicalErrors.push(syncOutcomeUnknownMessage);
  }
  if (
    (syncStatus?.status === "failed" ||
      syncStatus?.status === "interrupted" ||
      syncStatus?.status === "unknown") &&
    syncStatus.error
  ) {
    rawTechnicalErrors.push(syncStatus.error);
  }
  rawTechnicalErrors.push(...jobErrors);
  rawTechnicalErrors.push(...persistedSyncErrors);
  if (inspection?.scan_errors?.length) {
    rawTechnicalErrors.push(...inspection.scan_errors);
  }
  for (const item of fileErrorItems) {
    rawTechnicalErrors.push(`${item.rel_path} (${item.status})`);
  }
  if (inspectionError && inspectionErrorMessage) {
    rawTechnicalErrors.push(inspectionErrorMessage);
  }
  if (pendingDiffError && pendingDiffErrorMessage) {
    rawTechnicalErrors.push(pendingDiffErrorMessage);
  }
  const technicalErrors = collectUniqueErrors(rawTechnicalErrors);

  const shared = {
    inspectionKind,
    indexingKind,
    checkedTimeText,
    syncedTimeText,
    conflictsCount: pendingConflictsCount,
    failedFileCount: totalFailedFiles,
    unsupportedFileCount: totalUnsupportedFiles,
    pendingChangesCount,
    scanComplete,
    scanSkippedCount: scanSkippedPaths.length,
    scanSkippedPaths,
    diffCounts,
    unsupportedPaths,
    fileErrorItems,
    unknownDimensions,
    syncOutcome,
    syncOutcomeUnknown,
    isRunningStale: runningStale,
    technicalErrors,
    technicalJobId: syncStatus?.job_id ?? null,
  };

  if (syncOutcomeUnknown) {
    return {
      ...shared,
      tone: "warn",
      headline: "Chưa xác định được kết quả lượt cập nhật trước; không tự chạy lại",
      detail:
        "Phát hiện tiến trình cập nhật khác hoặc phiên trước dừng chưa rõ kết quả. Hệ thống không tự chạy lại để tránh lặp chi phí hoặc sai dữ liệu; bấm Kiểm tra thay đổi để đối chiếu thư mục.",
      primaryAction: "check",
    };
  }

  if (indexingKind === "running") {
    if (runningStale) {
      return {
        ...shared,
        tone: "warn",
        headline: "Trạng thái cập nhật trước chưa chắc chắn (không thấy tiến độ mới)",
        detail:
          "Tiến trình có thể đang chạy ở nơi khác hoặc đã dừng đột ngột. Hệ thống không tự chạy lại để tránh trùng lặp tốn phí; bấm Kiểm tra thay đổi để xem tệp trên máy.",
        primaryAction: "check",
      };
    }
    const prog = formatSyncProgressLabel(syncStatus);
    return {
      ...shared,
      tone: "neutral",
      headline: prog.label,
      detail: "Bạn vẫn có thể đóng hoặc thu gọn bảng; quá trình vẫn tiếp tục trên máy.",
      primaryAction: "none",
    };
  }

  if (inspectionKind === "error") {
    return {
      ...shared,
      tone: "destructive",
      headline: "Không thể kiểm tra thư mục tài liệu",
      detail:
        "Kiểm tra lại đường dẫn hoặc quyền đọc thư mục. Dữ liệu hỏi đáp hiện có vẫn được giữ nguyên.",
      primaryAction: "check",
    };
  }

  if (indexingKind === "failed") {
    return {
      ...shared,
      tone: "destructive",
      headline: isInterruptedFailure
        ? "Lần cập nhật gần nhất bị gián đoạn trước khi hoàn tất"
        : "Lần cập nhật gần nhất bị lỗi",
      detail: isInterruptedFailure
        ? "Dữ liệu trước đó vẫn được giữ; không tự chạy lại để tránh lặp chi phí. Kiểm tra thư mục trước khi cập nhật lại."
        : "Dữ liệu trước đó vẫn được giữ. Xem chi tiết lỗi rồi bấm Cập nhật kho tài liệu.",
      primaryAction: isInterruptedFailure ? "check" : "retry",
    };
  }

  if (syncUnknownOutcome) {
    return {
      ...shared,
      tone: "warn",
      headline: "Chưa xác định được kết quả lần cập nhật trước",
      detail:
        "Hệ thống không tự chạy lại để tránh sai dữ liệu hoặc phát sinh chi phí lặp. Hãy bấm Kiểm tra thay đổi để đối chiếu thư mục.",
      primaryAction: "check",
    };
  }

  if (indexingKind === "partial_errors") {
    return {
      ...shared,
      tone: "warn",
      headline:
        totalFailedFiles > 0
          ? `Đã cập nhật một phần; ${totalFailedFiles} tài liệu chưa đọc được`
          : "Lần cập nhật gần nhất chưa quét hết toàn bộ thư mục",
      detail:
        totalFailedFiles > 0
          ? "Các tài liệu đọc thành công vẫn dùng để hỏi đáp; mở chi tiết lỗi để thử lại."
          : "Một số thư mục hoặc tệp chưa quét được đầy đủ trong lần cập nhật trước; mở chi tiết để kiểm tra.",
      primaryAction: "retry",
    };
  }

  if (inspectionKind === "partial") {
    return {
      ...shared,
      tone: "warn",
      headline: "Kiểm tra thư mục chưa trọn vẹn; chưa xác định đủ thay đổi",
      detail:
        scanSkippedPaths.length > 0
          ? `Có ${scanSkippedPaths.length} mục chưa đọc được khi quét; bấm Kiểm tra thay đổi để thử lại.`
          : "Không quét hết được thư mục nguồn nên chưa thể xem là không có thay đổi.",
      primaryAction: "check",
    };
  }

  if (inspectionKind === "changed" && diffCounts) {
    const changedTotal =
      pendingChangesCount ?? diffCounts.added + diffCounts.modified + diffCounts.deleted;
    return {
      ...shared,
      tone: "warn",
      headline: `Có ${changedTotal} thay đổi chưa cập nhật`,
      detail: `+${diffCounts.added} mới · ~${diffCounts.modified} sửa · -${diffCounts.deleted} xóa${checkedTimeText ? ` · Kiểm tra lúc ${checkedTimeText}` : ""}`,
      primaryAction: "sync",
    };
  }

  if (indexingKind === "unsupported_only") {
    return {
      ...shared,
      tone: "warn",
      headline: `${totalUnsupportedFiles} tài liệu chưa được hỗ trợ hoặc cần nhận dạng ảnh`,
      detail: "Mở chi tiết để xem danh sách tệp chưa hỗ trợ; file gốc trên máy không bị sửa.",
      primaryAction: "none",
    };
  }

  if (indexingKind === "empty_unindexed") {
    return {
      ...shared,
      tone: "neutral",
      headline: "Chưa đọc tài liệu để hỏi đáp",
      detail: checkedTimeText
        ? `Kiểm tra lúc ${checkedTimeText}. Đặt file vào thư mục kho rồi bấm Cập nhật kho tài liệu.`
        : "Đặt tài liệu vào thư mục kho rồi bấm Cập nhật kho tài liệu.",
      primaryAction: "sync",
    };
  }

  if (inspectionKind === "checking") {
    return {
      ...shared,
      tone: "neutral",
      headline: "Đang kiểm tra thay đổi trong thư mục…",
      detail: checkedTimeText
        ? `Lần kiểm tra trước lúc ${checkedTimeText}. Chỉ đọc tệp, không gọi AI tốn phí.`
        : "Chỉ đối chiếu tệp trên máy, không gọi mô hình trả lời.",
      primaryAction: "none",
    };
  }

  if (inspectionKind === "unknown" || indexingKind === "unknown") {
    return {
      ...shared,
      inspectionKind: "unknown",
      tone: "neutral",
      headline: "Chưa kiểm tra thay đổi trong thư mục",
      detail: syncedTimeText
        ? `Cập nhật gần nhất lúc ${syncedTimeText}. Bấm Kiểm tra thay đổi để đối chiếu hiện tại.`
        : "Bấm Kiểm tra thay đổi để đối chiếu thư mục tài liệu.",
      primaryAction: "check",
    };
  }

  return {
    ...shared,
    tone: "ok",
    headline: checkedTimeText
      ? `Không thấy thay đổi tại lần kiểm tra lúc ${checkedTimeText}`
      : "Không thấy thay đổi ở lần kiểm tra gần nhất",
    detail: syncedTimeText
      ? `Cập nhật kho thành công gần nhất lúc ${syncedTimeText}.`
      : "Tài liệu đã sẵn sàng để hỏi đáp.",
    primaryAction: "none",
  };
}

export type TroubleshootPhase =
  | "idle"
  | "preparing"
  | "reading"
  | "verifying"
  | "switching"
  | "cancelling"
  | "cancelled"
  | "interrupted"
  | "failed_before_switch"
  | "rolled_back_verified"
  | "recovery_failed";

export interface TroubleshootFlowState {
  actionEnabled: boolean;
  tone: MaintenanceTone;
  title: string;
  description: string;
  headline: string;
  pauseWarning: string;
  sourceSafetyNote: string;
  costLabel: string;
  durationLabel: string;
  blockerNotice: string;
  canCancel: boolean;
}

export function getTroubleshootFlowState(params: {
  maintenanceContractReady: boolean;
  totalFiles: number;
  phase: TroubleshootPhase;
  estimatedCostUsd?: number | null;
  estimatedDurationSec?: number | null;
}): TroubleshootFlowState {
  const {
    maintenanceContractReady,
    totalFiles,
    phase,
    estimatedCostUsd = null,
    estimatedDurationSec = null,
  } = params;

  const costLabel =
    estimatedCostUsd !== null && Number.isFinite(estimatedCostUsd)
      ? `Ước tính khoảng $${estimatedCostUsd.toFixed(2)}`
      : "Chưa ước tính được chi phí";
  const durationLabel =
    estimatedDurationSec !== null && Number.isFinite(estimatedDurationSec)
      ? `Khoảng ${Math.max(1, Math.round(estimatedDurationSec / 60))} phút`
      : "Chưa ước tính được thời gian";

  const base = {
    title: "Sửa dữ liệu tìm kiếm",
    description:
      "Dùng khi tìm kiếm vẫn thiếu hoặc lỗi sau khi cập nhật kho. Ứng dụng sẽ đọc lại tài liệu. File gốc không thay đổi. Bản tìm kiếm hiện tại được giữ đến khi bản mới sẵn sàng.",
    pauseWarning:
      "Trong lúc sửa toàn bộ dữ liệu tìm kiếm, ứng dụng sẽ tạm ngừng gửi câu hỏi mới để tránh sai lệch; lịch sử trò chuyện và file gốc vẫn được giữ.",
    sourceSafetyNote: `Phạm vi dự kiến: ${totalFiles} tài liệu trong kho. File gốc không thay đổi.`,
    costLabel,
    durationLabel,
  };

  if (!maintenanceContractReady) {
    return {
      ...base,
      actionEnabled: false,
      tone: "warn",
      headline: "Chưa kích hoạt trên phiên bản máy chủ hiện tại",
      blockerNotice:
        "Chức năng sửa toàn kho đang khóa vì máy chủ chưa chứng minh rollback và khôi phục an toàn (chưa có cutover, giữ lịch sử chat hay tương thích mô hình). Không tự sửa dữ liệu khi chưa sao lưu; bạn vẫn có thể dùng Kiểm tra thay đổi hoặc Cập nhật kho tài liệu.",
      canCancel: false,
    };
  }

  switch (phase) {
    case "preparing":
      return {
        ...base,
        actionEnabled: false,
        tone: "neutral",
        headline: "Đang chuẩn bị bản an toàn",
        blockerNotice: "",
        canCancel: true,
      };
    case "reading":
      return {
        ...base,
        actionEnabled: false,
        tone: "neutral",
        headline: "Đang đọc lại tài liệu",
        blockerNotice: "",
        canCancel: true,
      };
    case "verifying":
      return {
        ...base,
        actionEnabled: false,
        tone: "neutral",
        headline: "Đang kiểm tra kết quả",
        blockerNotice: "",
        canCancel: true,
      };
    case "switching":
      return {
        ...base,
        actionEnabled: false,
        tone: "neutral",
        headline: "Đang chuyển sang bản mới — đang hoàn tất bước cuối, không thể dừng lúc này.",
        blockerNotice: "",
        canCancel: false,
      };
    case "cancelling":
      return {
        ...base,
        actionEnabled: false,
        tone: "warn",
        headline: "Đang chờ dừng tại điểm an toàn…",
        blockerNotice: "Dữ liệu tìm kiếm trước khi sửa vẫn được giữ nguyên.",
        canCancel: false,
      };
    case "cancelled":
      return {
        ...base,
        actionEnabled: true,
        tone: "neutral",
        headline: "Đã dừng theo yêu cầu. Bản dữ liệu trước khi sửa vẫn được giữ nguyên.",
        blockerNotice: "",
        canCancel: false,
      };
    case "interrupted":
      return {
        ...base,
        actionEnabled: true,
        tone: "warn",
        headline: "Quá trình bị gián đoạn trước khi hoàn tất",
        blockerNotice:
          "Hệ thống không tự chạy tiếp để tránh phát sinh phí lặp; kiểm tra lại trước khi bắt đầu lại.",
        canCancel: false,
      };
    case "failed_before_switch":
      return {
        ...base,
        actionEnabled: true,
        tone: "warn",
        headline: "Chưa sửa xong. Bản dữ liệu trước khi sửa được giữ nguyên.",
        blockerNotice: "",
        canCancel: false,
      };
    case "rolled_back_verified":
      return {
        ...base,
        actionEnabled: true,
        tone: "warn",
        headline: "Đã quay về bản trước sau khi kiểm tra kết quả bản mới chưa đạt.",
        blockerNotice: "",
        canCancel: false,
      };
    case "recovery_failed":
      return {
        ...base,
        actionEnabled: true,
        tone: "destructive",
        headline:
          "Chưa thể dùng hỏi đáp. Lịch sử trò chuyện vẫn được giữ; cần phục hồi dữ liệu tìm kiếm.",
        blockerNotice: "Không tự chuyển về bản cũ chưa xác minh; liên hệ hỗ trợ hoặc chạy lại bước phục hồi.",
        canCancel: false,
      };
    default:
      return {
        ...base,
        actionEnabled: true,
        tone: "neutral",
        headline: "Sẵn sàng kiểm tra và sửa toàn bộ dữ liệu tìm kiếm",
        blockerNotice: "",
        canCancel: false,
      };
  }
}
