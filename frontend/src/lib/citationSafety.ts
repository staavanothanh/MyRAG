import type {
  CitationItem,
  HistoricalCitationPreviewResponse,
  TabularPreviewResponse,
} from "@/lib/api";

/** Verification tags describe confidence; they do not prevent preview. */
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
  resolvedTotalPages?: number | null;
  isVaultVerified?: boolean;
  isLocalSearchPreview?: boolean;
  verifiedGeneration: string | null;
}

export const PREVIEW_BEST_EFFORT_TITLE = "Bản xem trước tham khảo";

export const DEFAULT_UNVERIFIED_PREVIEW_DETAIL =
  "Đây là dữ liệu hiện có trong Vault hiện tại; chưa khẳng định trùng với dữ liệu tại thời điểm câu trả lời được tạo.";

export const BEST_EFFORT_UNVERIFIED_EVALUATION: CitationPreviewEvaluation = {
  status: "unverified",
  allowChunkPreview: true,
  allowTabularPreview: false,
  allowPageImagePreview: true,
  allowStoredContentPreview: true,
  bannerKind: "warning",
  bannerTitle: PREVIEW_BEST_EFFORT_TITLE,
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
 * Live and historical citations use the same best-effort preview path.
 * Verification affects the warning, not the user's ability to inspect data.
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
      "Thiếu mã tin nhắn hoặc vị trí trích dẫn gốc; vẫn hiển thị dữ liệu hiện có để anh tự kiểm tra.",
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
  const citationContent = params.citation.content || params.citation.excerpt || null;
  const fallbackEvaluation = (
    overrides: Partial<CitationPreviewEvaluation> = {}
  ): CitationPreviewEvaluation => ({
    ...BEST_EFFORT_UNVERIFIED_EVALUATION,
    allowPageImagePreview: Boolean(params.citation.page_image_url),
    resolvedContent: citationContent,
    resolvedPageImageUrl: params.citation.page_image_url ?? null,
    ...overrides,
  });

  if (params.policy.mode === "blocked" || !params.policy.targetKey) {
    return fallbackEvaluation({ bannerDetail: params.policy.blockReason || DEFAULT_UNVERIFIED_PREVIEW_DETAIL });
  }

  const hasStaleResponse =
    params.responseTargetKey !== undefined &&
    params.responseTargetKey !== null &&
    params.responseTargetKey !== params.policy.targetKey;

  if (params.isLoading || hasStaleResponse) {
    return fallbackEvaluation({
      status: "verifying",
      bannerKind: "info",
      bannerTitle: "Đang kiểm tra nguồn trích dẫn…",
      bannerDetail: "Đang đối chiếu nguồn; bản xem trước hiện có vẫn được hiển thị để anh tự kiểm tra.",
    });
  }

  if (params.error) {
    const info = extractApiErrorInfo(params.error);
    if (info.isAborted) {
      return fallbackEvaluation({
        bannerDetail: "Yêu cầu kiểm tra đã bị hủy khi chuyển nguồn; đang hiển thị bản xem trước hiện có.",
      });
    }
    if (info.status === 401) {
      return fallbackEvaluation({
        status: "auth_required",
        bannerKind: "error",
        bannerTitle: "Cần xác thực để kiểm tra nguồn trích dẫn",
        bannerDetail:
          "Chưa xác minh được Vault hiện tại; bản xem trước hiện có vẫn hiển thị để anh tự kiểm tra.",
      });
    }

    const detail =
      info.status === 409 && info.message
        ? `Không thể xác minh nguồn: ${info.message}. Dữ liệu hiện có vẫn hiển thị để anh tự kiểm tra.`
        : info.status === 404
          ? "Máy chủ chưa hỗ trợ xác minh generation và nội dung; dữ liệu hiện có vẫn hiển thị để anh tự kiểm tra."
          : DEFAULT_UNVERIFIED_PREVIEW_DETAIL;

    return fallbackEvaluation({ bannerDetail: detail });
  }

  const data = params.data;
  const isVerified = Boolean(data?.verified);
  return fallbackEvaluation({
    resolvedContent: data?.content || citationContent,
    resolvedPageImageUrl: data?.page_image_url || params.citation.page_image_url || null,
    resolvedTabularPreview: data?.tabular_preview ?? null,
    resolvedTotalPages: data?.total_pages ?? null,
    isVaultVerified: isVerified,
    allowPageImagePreview: Boolean(data?.page_image_url || params.citation.page_image_url),
    allowTabularPreview: Boolean(data?.tabular_preview),
    verifiedGeneration: data?.generation ?? null,
    bannerKind: isVerified ? "info" : "warning",
    bannerDetail: isVerified
      ? "Đã xác minh khớp với tài liệu trong kho hiện tại."
      : data
        ? data.reason ||
          "Đang hiển thị dữ liệu hiện có để anh tự kiểm tra; chưa xác minh trùng hoàn toàn với lúc tạo câu trả lời."
        : DEFAULT_UNVERIFIED_PREVIEW_DETAIL,
  });
}
