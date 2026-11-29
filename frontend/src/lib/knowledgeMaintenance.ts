import type {
  PendingDiffResponse,
  SyncJobStatusResponse,
  VaultTreeResponse,
} from "@/lib/api";

export const FOCUS_RECHECK_COOLDOWN_MS = 5 * 60 * 1000;

export type InspectionStateKind =
  | "unknown"
  | "checking"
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

export interface VaultStatusInput {
  tree: VaultTreeResponse | undefined;
  pendingDiff: PendingDiffResponse | undefined;
  pendingDiffError: boolean;
  pendingDiffErrorMessage?: string;
  isCheckingDiff: boolean;
  lastCheckedAt: string | null;
  syncStatus: SyncJobStatusResponse | undefined;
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
  technicalErrors: string[];
  technicalJobId: string | null;
}

export function formatLocalTimeShort(isoOrDate: string | number | null | undefined): string | null {
  if (isoOrDate === null || isoOrDate === undefined || isoOrDate === "") {
    return null;
  }
  const date = new Date(isoOrDate);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  const hours = String(date.getHours()).padStart(2, "0");
  const mins = String(date.getMinutes()).padStart(2, "0");
  return `${hours}:${mins}`;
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

export function deriveVaultStatusDisplay(input: VaultStatusInput): VaultStatusDisplay {
  const {
    tree,
    pendingDiff,
    pendingDiffError,
    pendingDiffErrorMessage,
    isCheckingDiff,
    lastCheckedAt,
    syncStatus,
    pendingConflictsCount,
  } = input;

  const checkedTimeText = formatLocalTimeShort(lastCheckedAt);
  const lastSyncSucceeded =
    syncStatus?.status === "completed" && (syncStatus.result?.errors?.length ?? 0) === 0;
  const syncedTimeText = formatLocalTimeShort(
    lastSyncSucceeded ? syncStatus?.updated_at : tree?.last_indexed_at
  );

  const treeHealth = summarizeTreeHealth(tree);
  const jobErrors = syncStatus?.status === "completed" ? syncStatus.result?.errors ?? [] : [];
  const totalFailedFiles = Math.max(treeHealth.failedFiles, jobErrors.length);

  let inspectionKind: InspectionStateKind = "unknown";
  if (isCheckingDiff) {
    inspectionKind = "checking";
  } else if (pendingDiffError) {
    inspectionKind = "error";
  } else if (pendingDiff) {
    inspectionKind = pendingDiff.total_changes > 0 ? "changed" : "observed_clean";
  }

  let indexingKind: IndexingStateKind = "unknown";
  if (syncStatus?.status === "running") {
    indexingKind = "running";
  } else if (syncStatus?.status === "failed") {
    indexingKind = "failed";
  } else if (totalFailedFiles > 0) {
    indexingKind = "partial_errors";
  } else if (treeHealth.unsupportedFiles > 0) {
    indexingKind = "unsupported_only";
  } else if (!tree) {
    indexingKind = "unknown";
  } else if (tree.total_files === 0) {
    indexingKind = "empty_unindexed";
  } else {
    indexingKind = "ready";
  }

  const technicalErrors: string[] = [...jobErrors];
  if (syncStatus?.status === "failed" && syncStatus.error) {
    technicalErrors.unshift(syncStatus.error);
  }
  if (pendingDiffError && pendingDiffErrorMessage) {
    technicalErrors.push(pendingDiffErrorMessage);
  }

  if (indexingKind === "running") {
    const prog = formatSyncProgressLabel(syncStatus);
    return {
      inspectionKind,
      indexingKind,
      tone: "neutral",
      headline: prog.label,
      detail: "Bạn vẫn có thể đóng hoặc thu gọn bảng; quá trình vẫn tiếp tục trên máy.",
      checkedTimeText,
      syncedTimeText,
      primaryAction: "none",
      conflictsCount: pendingConflictsCount,
      failedFileCount: totalFailedFiles,
      unsupportedFileCount: treeHealth.unsupportedFiles,
      technicalErrors,
      technicalJobId: syncStatus?.job_id ?? null,
    };
  }

  if (inspectionKind === "error") {
    return {
      inspectionKind,
      indexingKind,
      tone: "destructive",
      headline: "Không thể kiểm tra thư mục tài liệu",
      detail:
        "Kiểm tra lại đường dẫn hoặc quyền đọc thư mục. Dữ liệu hỏi đáp hiện có vẫn được giữ nguyên.",
      checkedTimeText,
      syncedTimeText,
      primaryAction: "check",
      conflictsCount: pendingConflictsCount,
      failedFileCount: totalFailedFiles,
      unsupportedFileCount: treeHealth.unsupportedFiles,
      technicalErrors,
      technicalJobId: syncStatus?.job_id ?? null,
    };
  }

  if (indexingKind === "failed") {
    return {
      inspectionKind,
      indexingKind,
      tone: "destructive",
      headline: "Lần cập nhật gần nhất bị lỗi",
      detail: "Dữ liệu trước đó vẫn được giữ. Xem chi tiết lỗi rồi bấm Cập nhật kho tài liệu.",
      checkedTimeText,
      syncedTimeText,
      primaryAction: "retry",
      conflictsCount: pendingConflictsCount,
      failedFileCount: totalFailedFiles,
      unsupportedFileCount: treeHealth.unsupportedFiles,
      technicalErrors,
      technicalJobId: syncStatus?.job_id ?? null,
    };
  }

  if (indexingKind === "partial_errors") {
    return {
      inspectionKind,
      indexingKind,
      tone: "warn",
      headline: `Đã cập nhật một phần; ${totalFailedFiles} tài liệu chưa đọc được`,
      detail: "Các tài liệu đọc thành công vẫn dùng để hỏi đáp; mở chi tiết lỗi để thử lại.",
      checkedTimeText,
      syncedTimeText,
      primaryAction: "retry",
      conflictsCount: pendingConflictsCount,
      failedFileCount: totalFailedFiles,
      unsupportedFileCount: treeHealth.unsupportedFiles,
      technicalErrors,
      technicalJobId: syncStatus?.job_id ?? null,
    };
  }

  if (inspectionKind === "changed" && pendingDiff) {
    return {
      inspectionKind,
      indexingKind,
      tone: "warn",
      headline: `Có ${pendingDiff.total_changes} thay đổi chưa cập nhật`,
      detail: `+${pendingDiff.added.length} mới · ~${pendingDiff.modified.length} sửa · -${pendingDiff.deleted.length} xóa${checkedTimeText ? ` · Kiểm tra lúc ${checkedTimeText}` : ""}`,
      checkedTimeText,
      syncedTimeText,
      primaryAction: "sync",
      conflictsCount: pendingConflictsCount,
      failedFileCount: totalFailedFiles,
      unsupportedFileCount: treeHealth.unsupportedFiles,
      technicalErrors,
      technicalJobId: syncStatus?.job_id ?? null,
    };
  }

  if (indexingKind === "unsupported_only") {
    return {
      inspectionKind,
      indexingKind,
      tone: "warn",
      headline: `${treeHealth.unsupportedFiles} tài liệu chưa được hỗ trợ hoặc cần nhận dạng ảnh`,
      detail: "Mở chi tiết để xem danh sách tệp chưa hỗ trợ; file gốc trên máy không bị sửa.",
      checkedTimeText,
      syncedTimeText,
      primaryAction: "none",
      conflictsCount: pendingConflictsCount,
      failedFileCount: totalFailedFiles,
      unsupportedFileCount: treeHealth.unsupportedFiles,
      technicalErrors,
      technicalJobId: syncStatus?.job_id ?? null,
    };
  }

  if (indexingKind === "empty_unindexed") {
    return {
      inspectionKind,
      indexingKind,
      tone: "neutral",
      headline: "Chưa đọc tài liệu để hỏi đáp",
      detail: checkedTimeText
        ? `Kiểm tra lúc ${checkedTimeText}. Đặt file vào thư mục kho rồi bấm Cập nhật kho tài liệu.`
        : "Đặt tài liệu vào thư mục kho rồi bấm Cập nhật kho tài liệu.",
      checkedTimeText,
      syncedTimeText,
      primaryAction: "sync",
      conflictsCount: pendingConflictsCount,
      failedFileCount: totalFailedFiles,
      unsupportedFileCount: treeHealth.unsupportedFiles,
      technicalErrors,
      technicalJobId: syncStatus?.job_id ?? null,
    };
  }

  if (inspectionKind === "checking") {
    return {
      inspectionKind,
      indexingKind,
      tone: "neutral",
      headline: "Đang kiểm tra thay đổi trong thư mục…",
      detail: checkedTimeText
        ? `Lần kiểm tra trước lúc ${checkedTimeText}. Chỉ đọc tệp, không gọi AI tốn phí.`
        : "Chỉ đối chiếu tệp trên máy, không gọi mô hình trả lời.",
      checkedTimeText,
      syncedTimeText,
      primaryAction: "none",
      conflictsCount: pendingConflictsCount,
      failedFileCount: totalFailedFiles,
      unsupportedFileCount: treeHealth.unsupportedFiles,
      technicalErrors,
      technicalJobId: syncStatus?.job_id ?? null,
    };
  }

  if (inspectionKind === "unknown" || indexingKind === "unknown") {
    return {
      inspectionKind: "unknown",
      indexingKind,
      tone: "neutral",
      headline: "Chưa kiểm tra thay đổi trong thư mục",
      detail: syncedTimeText
        ? `Cập nhật gần nhất lúc ${syncedTimeText}. Bấm Kiểm tra thay đổi để đối chiếu hiện tại.`
        : "Bấm Kiểm tra thay đổi để đối chiếu thư mục tài liệu.",
      checkedTimeText,
      syncedTimeText,
      primaryAction: "check",
      conflictsCount: pendingConflictsCount,
      failedFileCount: totalFailedFiles,
      unsupportedFileCount: treeHealth.unsupportedFiles,
      technicalErrors,
      technicalJobId: syncStatus?.job_id ?? null,
    };
  }

  return {
    inspectionKind,
    indexingKind,
    tone: "ok",
    headline: checkedTimeText
      ? `Không thấy thay đổi tại lần kiểm tra lúc ${checkedTimeText}`
      : "Không thấy thay đổi ở lần kiểm tra gần nhất",
    detail: syncedTimeText
      ? `Cập nhật kho thành công gần nhất lúc ${syncedTimeText}.`
      : "Tài liệu đã sẵn sàng để hỏi đáp.",
    checkedTimeText,
    syncedTimeText,
    primaryAction: "none",
    conflictsCount: pendingConflictsCount,
    failedFileCount: totalFailedFiles,
    unsupportedFileCount: treeHealth.unsupportedFiles,
    technicalErrors,
    technicalJobId: syncStatus?.job_id ?? null,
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
        "Chức năng sửa toàn kho đang chờ hoàn tất quy trình kiểm chứng an toàn phía máy chủ (chưa giả lập chạy thử trên dữ liệu thật). Bạn vẫn có thể dùng Cập nhật kho tài liệu.",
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
