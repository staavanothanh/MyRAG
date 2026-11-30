import type {
  CitationItem,
  HistoricalCitationPreviewResponse,
  TabularPreviewResponse,
} from "@/lib/api";

/**
 * Contract flag: keeps 200 historical/live preview unlocking disabled until BE+FE
 * prove an end-to-end generation + content digest verification contract.
 */
export const VERIFIED_PREVIEW_CONTRACT_PROVEN = false;

export type CitationOrigin = "live" | "historical";

export type CitationPreviewStatus =
  | "verifying"
  | "unverified"
  | "auth_required";

export interface CitationInspectorState {
  messageId: string | null;
  origin: CitationOrigin;
  citations: CitationItem[];
  /** Parallel 0-based indices into the message's original `citations` array; `-1` when unknown. */
  sourceIndices: number[];
  index: number;
  ambiguityNotice?: string | null;
}

export interface CitationPreviewPolicy {
  mode: "verify_via_historical_endpoint" | "blocked";
  historicalMessageId: string | null;
  historicalCitationIndex: number | null;
  targetKey: string | null;
  blockReason: string;
}

export interface CitationPreviewEvaluation {
  status: CitationPreviewStatus;
  allowChunkPreview: boolean;
  allowTabularPreview: boolean;
  allowPageImagePreview: boolean;
  allowStoredContentPreview: boolean;
  bannerKind: "info" | "warning" | "error";
  bannerTitle: string;
  bannerDetail: string;
  resolvedContent: string | null;
  resolvedPageImageUrl: string | null;
  resolvedTabularPreview: TabularPreviewResponse | null;
  verifiedGeneration: string | null;
}

export const PREVIEW_TEMPORARILY_UNAVAILABLE_TITLE =
  "Bản xem trước tạm không khả dụng";

export const DEFAULT_UNVERIFIED_PREVIEW_DETAIL =
  "Không thể chứng minh trích dẫn gắn đúng phiên bản (generation) và nội dung gốc; bản xem trước đoạn trích, bảng và ảnh trang tạm không khả dụng.";

export const FAIL_CLOSED_UNVERIFIED_EVALUATION: CitationPreviewEvaluation = {
  status: "unverified",
  allowChunkPreview: false,
  allowTabularPreview: false,
  allowPageImagePreview: false,
  allowStoredContentPreview: false,
  bannerKind: "warning",
  bannerTitle: PREVIEW_TEMPORARILY_UNAVAILABLE_TITLE,
  bannerDetail: DEFAULT_UNVERIFIED_PREVIEW_DETAIL,
  resolvedContent: null,
  resolvedPageImageUrl: null,
  resolvedTabularPreview: null,
  verifiedGeneration: null,
};

export function hasValidCitationTarget(
  messageId: string | null | undefined,
  citationIndex: number | null | undefined
): boolean {
  return (
    typeof messageId === "string" &&
    messageId.trim().length > 0 &&
    typeof citationIndex === "number" &&
    Number.isInteger(citationIndex) &&
    citationIndex >= 0
  );
}

export function buildCitationTargetKey(
  messageId: string | null | undefined,
  citationIndex: number | null | undefined
): string | null {
  if (!hasValidCitationTarget(messageId, citationIndex)) return null;
  return `${messageId!.trim()}::${citationIndex}`;
}

export function resolveInspectorSourceIndex(state: {
  sourceIndices?: number[];
  index: number;
  citationsLength: number;
}): number | null {
  if (!Number.isInteger(state.index) || state.index < 0 || state.index >= state.citationsLength) {
    return null;
  }
  const candidate = Array.isArray(state.sourceIndices) ? state.sourceIndices[state.index] : undefined;
  if (typeof candidate !== "number" || !Number.isInteger(candidate) || candidate < 0) {
    return null;
  }
  return candidate;
}

export function mapResolvedIndicesForInspector(
  citations: CitationItem[],
  resolvedIndices: number[] | undefined,
  evidenceRefs: CitationItem[]
): { citations: CitationItem[]; sourceIndices: number[] } {
  if (
    Array.isArray(resolvedIndices) &&
    resolvedIndices.length === evidenceRefs.length &&
    resolvedIndices.every((idx) => Number.isInteger(idx) && idx >= 0 && idx < citations.length)
  ) {
    return {
      citations: evidenceRefs,
      sourceIndices: resolvedIndices,
    };
  }
  return {
    citations: evidenceRefs,
    sourceIndices: evidenceRefs.map(() => -1),
  };
}

/**
 * Both live and historical citations fail closed until generation + content proof exists.
 * Neither client-side session tokens nor matching chunk/file IDs may unlock preview endpoints.
 */
export function decideCitationPreviewPolicy(params: {
  origin?: CitationOrigin | null;
  messageId: string | null | undefined;
  citationIndex: number | null | undefined;
}): CitationPreviewPolicy {
  const targetKey = buildCitationTargetKey(params.messageId, params.citationIndex);
  if (targetKey) {
    return {
      mode: "verify_via_historical_endpoint",
      historicalMessageId: params.messageId!.trim(),
      historicalCitationIndex: params.citationIndex!,
      targetKey,
      blockReason: "",
    };
  }

  return {
    mode: "blocked",
    historicalMessageId: null,
    historicalCitationIndex: null,
    targetKey: null,
    blockReason:
      "Thiếu mã tin nhắn hoặc vị trí trích dẫn gốc đáng tin cậy; bản xem trước tạm không khả dụng.",
  };
}

export function extractApiErrorInfo(err: unknown): {
  status: number | null;
  errorCode: string | null;
  message: string;
  isAborted: boolean;
} {
  if (!err || typeof err !== "object") {
    return {
      status: null,
      errorCode: null,
      message: typeof err === "string" ? err : "",
      isAborted: false,
    };
  }
  const record = err as {
    name?: unknown;
    status?: unknown;
    errorCode?: unknown;
    error_code?: unknown;
    message?: unknown;
    detail?: unknown;
  };
  const isAborted = record.name === "AbortError";
  const status = typeof record.status === "number" ? record.status : null;
  const rawCode =
    typeof record.errorCode === "string"
      ? record.errorCode
      : typeof record.error_code === "string"
        ? record.error_code
        : null;
  const errorCode = rawCode && rawCode.trim() ? rawCode.trim() : null;
  const rawMessage =
    typeof record.message === "string"
      ? record.message
      : typeof record.detail === "string"
        ? record.detail
        : "";
  return {
    status,
    errorCode,
    message: rawMessage.trim(),
    isAborted,
  };
}

export function evaluateCitationPreview(params: {
  citation: CitationItem;
  policy: CitationPreviewPolicy;
  isLoading: boolean;
  responseTargetKey?: string | null;
  data?: HistoricalCitationPreviewResponse | null;
  error?: unknown;
}): CitationPreviewEvaluation {
  if (params.policy.mode === "blocked" || !params.policy.targetKey) {
    return {
      ...FAIL_CLOSED_UNVERIFIED_EVALUATION,
      bannerDetail: params.policy.blockReason || DEFAULT_UNVERIFIED_PREVIEW_DETAIL,
    };
  }

  const hasStaleResponse =
    params.responseTargetKey !== undefined &&
    params.responseTargetKey !== null &&
    params.responseTargetKey !== params.policy.targetKey;

  if (params.isLoading || hasStaleResponse) {
    return {
      status: "verifying",
      allowChunkPreview: false,
      allowTabularPreview: false,
      allowPageImagePreview: false,
      allowStoredContentPreview: false,
      bannerKind: "info",
      bannerTitle: "Đang kiểm tra xác minh nguồn trích dẫn…",
      bannerDetail:
        "Bản xem trước được giữ khóa trong lúc đối chiếu bằng chứng phiên bản và nội dung với máy chủ.",
      resolvedContent: null,
      resolvedPageImageUrl: null,
      resolvedTabularPreview: null,
      verifiedGeneration: null,
    };
  }

  if (params.error) {
    const info = extractApiErrorInfo(params.error);
    if (info.isAborted) {
      return {
        ...FAIL_CLOSED_UNVERIFIED_EVALUATION,
        bannerDetail: "Yêu cầu kiểm tra trích dẫn đã bị hủy khi chuyển nguồn; bản xem trước tạm không khả dụng.",
      };
    }
    if (info.status === 401) {
      return {
        status: "auth_required",
        allowChunkPreview: false,
        allowTabularPreview: false,
        allowPageImagePreview: false,
        allowStoredContentPreview: false,
        bannerKind: "error",
        bannerTitle: "Cần xác thực để kiểm tra nguồn trích dẫn",
        bannerDetail:
          "Vui lòng nhập mật khẩu truy cập trong Cài đặt rồi mở lại trích dẫn này; bản xem trước tạm không khả dụng.",
        resolvedContent: null,
        resolvedPageImageUrl: null,
        resolvedTabularPreview: null,
        verifiedGeneration: null,
      };
    }

    const detail =
      info.status === 409 && info.message
        ? info.message
        : info.status === 404
          ? "Máy chủ chưa hỗ trợ xác minh generation và nội dung cho trích dẫn này; bản xem trước tạm không khả dụng."
          : DEFAULT_UNVERIFIED_PREVIEW_DETAIL;

    return {
      ...FAIL_CLOSED_UNVERIFIED_EVALUATION,
      bannerDetail: detail,
    };
  }

  if (!VERIFIED_PREVIEW_CONTRACT_PROVEN) {
    // Response 200 with only verified/generation/file_id (or unproven content) MUST NOT unlock preview.
    return {
      ...FAIL_CLOSED_UNVERIFIED_EVALUATION,
      bannerDetail: params.data
        ? "Phản hồi 200 từ máy chủ chưa kèm bằng chứng hợp lệ gắn generation và nội dung đã được kiểm chứng; bản xem trước tạm không khả dụng."
        : DEFAULT_UNVERIFIED_PREVIEW_DETAIL,
    };
  }

  return FAIL_CLOSED_UNVERIFIED_EVALUATION;
}
