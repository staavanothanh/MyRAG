import type {
  ChunkDetailResponse,
  CitationItem,
  HistoricalCitationPreviewResponse,
  TabularPreviewResponse,
} from "@/lib/api";

export type CitationOrigin = "live" | "historical";

export type CitationPreviewStatus =
  | "live_unverified_identity"
  | "live_mismatch_blocked"
  | "live_error"
  | "historical_loading"
  | "historical_verified"
  | "historical_unverified"
  | "historical_auth_required";

export interface CitationInspectorState {
  messageId: string | null;
  origin: CitationOrigin;
  citations: CitationItem[];
  /** Parallel 0-based indices into the persisted message's original `citations` array; `-1` when unknown. */
  sourceIndices: number[];
  index: number;
  ambiguityNotice?: string | null;
}

export interface CitationPreviewPolicy {
  mode: "live" | "historical" | "blocked";
  historicalMessageId: string | null;
  historicalCitationIndex: number | null;
  blockReason: string;
}

export interface CitationPreviewEvaluation {
  status: CitationPreviewStatus;
  allowChunkPreview: boolean;
  allowTabularPreview: boolean;
  allowPageImagePreview: boolean;
  allowStoredContentPreview: boolean;
  bannerKind: "none" | "info" | "warning" | "error";
  bannerTitle: string;
  bannerDetail: string;
  resolvedContent: string | null;
  resolvedPageImageUrl: string | null;
  resolvedTabularPreview: TabularPreviewResponse | null;
  verifiedGeneration: string | null;
}

export const DEFAULT_UNVERIFIED_HISTORICAL_DETAIL =
  "Không thể xác minh phiên bản nguồn của trích dẫn này; bản xem trước không khả dụng.";

export const FAIL_CLOSED_UNVERIFIED_EVALUATION: CitationPreviewEvaluation = {
  status: "historical_unverified",
  allowChunkPreview: false,
  allowTabularPreview: false,
  allowPageImagePreview: false,
  allowStoredContentPreview: false,
  bannerKind: "warning",
  bannerTitle: "Không xác minh được nguồn trích dẫn lịch sử",
  bannerDetail: DEFAULT_UNVERIFIED_HISTORICAL_DETAIL,
  resolvedContent: null,
  resolvedPageImageUrl: null,
  resolvedTabularPreview: null,
  verifiedGeneration: null,
};

export function hasValidHistoricalCitationTarget(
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

export function isLiveTurnMessageEligible(params: {
  messageId: string | null | undefined;
  liveTurnTokens: Record<string, string>;
  currentGenerationToken: string;
  hasPendingVaultChanges: boolean;
}): boolean {
  if (params.hasPendingVaultChanges) return false;
  if (typeof params.messageId !== "string" || !params.messageId.trim()) return false;
  const recordedToken = params.liveTurnTokens[params.messageId];
  return typeof recordedToken === "string" && recordedToken === params.currentGenerationToken;
}

export function decideCitationPreviewPolicy(params: {
  origin: CitationOrigin | null | undefined;
  messageId: string | null | undefined;
  citationIndex: number | null | undefined;
  isLiveEligible: boolean;
}): CitationPreviewPolicy {
  if (params.origin === "live" && params.isLiveEligible) {
    return {
      mode: "live",
      historicalMessageId: null,
      historicalCitationIndex: null,
      blockReason: "",
    };
  }

  if (hasValidHistoricalCitationTarget(params.messageId, params.citationIndex)) {
    return {
      mode: "historical",
      historicalMessageId: params.messageId!.trim(),
      historicalCitationIndex: params.citationIndex!,
      blockReason: "",
    };
  }

  return {
    mode: "blocked",
    historicalMessageId: null,
    historicalCitationIndex: null,
    blockReason:
      "Thiếu mã tin nhắn hoặc vị trí trích dẫn gốc đáng tin cậy; bản xem trước bị khóa mặc định.",
  };
}

export function extractApiErrorInfo(err: unknown): {
  status: number | null;
  errorCode: string | null;
  message: string;
} {
  if (!err || typeof err !== "object") {
    return {
      status: null,
      errorCode: null,
      message: typeof err === "string" ? err : "",
    };
  }
  const record = err as {
    status?: unknown;
    errorCode?: unknown;
    error_code?: unknown;
    message?: unknown;
    detail?: unknown;
  };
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
  };
}

export function evaluateHistoricalPreview(params: {
  citation: CitationItem;
  hasValidTarget: boolean;
  blockReason?: string;
  isLoading: boolean;
  data?: HistoricalCitationPreviewResponse | null;
  error?: unknown;
}): CitationPreviewEvaluation {
  if (!params.hasValidTarget) {
    return {
      ...FAIL_CLOSED_UNVERIFIED_EVALUATION,
      bannerDetail:
        params.blockReason?.trim() ||
        "Thiếu mã tin nhắn hoặc vị trí trích dẫn gốc đáng tin cậy; bản xem trước bị khóa mặc định.",
    };
  }

  if (params.isLoading) {
    return {
      status: "historical_loading",
      allowChunkPreview: false,
      allowTabularPreview: false,
      allowPageImagePreview: false,
      allowStoredContentPreview: false,
      bannerKind: "info",
      bannerTitle: "Đang kiểm tra xác minh nguồn trích dẫn lịch sử…",
      bannerDetail:
        "Hệ thống đang đối chiếu phiên bản và nội dung gốc trước khi hiển thị bản xem trước.",
      resolvedContent: null,
      resolvedPageImageUrl: null,
      resolvedTabularPreview: null,
      verifiedGeneration: null,
    };
  }

  if (params.error) {
    const info = extractApiErrorInfo(params.error);
    if (info.status === 401) {
      return {
        status: "historical_auth_required",
        allowChunkPreview: false,
        allowTabularPreview: false,
        allowPageImagePreview: false,
        allowStoredContentPreview: false,
        bannerKind: "error",
        bannerTitle: "Cần xác thực để kiểm tra nguồn trích dẫn",
        bannerDetail:
          "Vui lòng nhập mật khẩu truy cập trong Cài đặt rồi mở lại trích dẫn này; bản xem trước đang bị khóa.",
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
          ? "Máy chủ chưa hỗ trợ xác minh thế hệ cho trích dẫn lịch sử; bản xem trước bị khóa để tránh hiển thị nhầm phiên bản."
          : DEFAULT_UNVERIFIED_HISTORICAL_DETAIL;

    return {
      ...FAIL_CLOSED_UNVERIFIED_EVALUATION,
      bannerDetail: detail,
    };
  }

  const data = params.data;
  const verifiedGen =
    typeof data?.generation === "string" && data.generation.trim() ? data.generation.trim() : null;
  const fileMatches =
    !data?.file_id || !params.citation.file_id || data.file_id === params.citation.file_id;
  const hasExplicitVerification = Boolean(data && data.verified === true && verifiedGen && fileMatches);

  if (!hasExplicitVerification || !data) {
    return {
      ...FAIL_CLOSED_UNVERIFIED_EVALUATION,
      bannerDetail:
        data?.reason?.trim() ||
        "Phản hồi máy chủ không đủ bằng chứng gắn generation và nội dung; bản xem trước bị khóa.",
    };
  }

  const resolvedContent =
    typeof data.content === "string" && data.content.trim().length > 0 ? data.content : null;
  const resolvedPageImageUrl =
    typeof data.page_image_url === "string" && data.page_image_url.trim().length > 0
      ? data.page_image_url
      : null;
  const resolvedTabularPreview = data.tabular_preview ?? null;

  return {
    status: "historical_verified",
    allowChunkPreview: resolvedContent !== null,
    allowTabularPreview: resolvedTabularPreview !== null,
    allowPageImagePreview: resolvedPageImageUrl !== null,
    allowStoredContentPreview: false,
    bannerKind: "none",
    bannerTitle: "",
    bannerDetail: "",
    resolvedContent,
    resolvedPageImageUrl,
    resolvedTabularPreview,
    verifiedGeneration: verifiedGen,
  };
}

export function evaluateLivePreview(params: {
  citation: CitationItem;
  isChunkCitation: boolean;
  chunkDetail?: ChunkDetailResponse | null;
  chunkLoading: boolean;
  chunkError?: unknown;
  isTabularCitation: boolean;
  tabularPreview?: TabularPreviewResponse | null;
  tabularLoading: boolean;
  tabularError?: unknown;
}): CitationPreviewEvaluation {
  const {
    citation,
    isChunkCitation,
    chunkDetail,
    chunkLoading,
    chunkError,
    isTabularCitation,
    tabularPreview,
    tabularLoading,
    tabularError,
  } = params;

  if (
    isChunkCitation &&
    chunkDetail &&
    (chunkDetail.id !== citation.chunk_id || chunkDetail.file_id !== citation.file_id)
  ) {
    return {
      status: "live_mismatch_blocked",
      allowChunkPreview: false,
      allowTabularPreview: false,
      allowPageImagePreview: false,
      allowStoredContentPreview: false,
      bannerKind: "warning",
      bannerTitle: "Phát hiện lệch định danh nguồn trong chỉ mục",
      bannerDetail:
        "Đoạn trích trả về từ chỉ mục không khớp tệp hoặc chunk của câu trả lời này; bản xem trước đã bị khóa.",
      resolvedContent: null,
      resolvedPageImageUrl: null,
      resolvedTabularPreview: null,
      verifiedGeneration: null,
    };
  }

  if (
    isTabularCitation &&
    tabularPreview &&
    (tabularPreview.file_id !== citation.file_id ||
      (citation.sheet_name && tabularPreview.sheet_name !== citation.sheet_name))
  ) {
    return {
      status: "live_mismatch_blocked",
      allowChunkPreview: false,
      allowTabularPreview: false,
      allowPageImagePreview: false,
      allowStoredContentPreview: false,
      bannerKind: "warning",
      bannerTitle: "Phát hiện lệch bảng dữ liệu trong chỉ mục",
      bannerDetail:
        "Bảng xem trước không khớp tệp hoặc trang tính của câu trả lời này; bản xem trước đã bị khóa.",
      resolvedContent: null,
      resolvedPageImageUrl: null,
      resolvedTabularPreview: null,
      verifiedGeneration: null,
    };
  }

  if ((isChunkCitation && chunkError) || (isTabularCitation && tabularError)) {
    const info = extractApiErrorInfo(chunkError ?? tabularError);
    return {
      status: "live_error",
      allowChunkPreview: false,
      allowTabularPreview: false,
      allowPageImagePreview: false,
      allowStoredContentPreview: false,
      bannerKind: info.status === 401 ? "error" : "warning",
      bannerTitle:
        info.status === 401
          ? "Cần xác thực để tải bản xem trước"
          : "Không thể tải bản xem trước từ chỉ mục hiện tại",
      bannerDetail:
        info.status === 401
          ? "Vui lòng kiểm tra mật khẩu truy cập trong Cài đặt."
          : info.message ||
            "Nguồn trong chỉ mục có thể đã thay đổi hoặc bị xóa sau lượt trả lời; không tự hiển thị bản thay thế.",
      resolvedContent: null,
      resolvedPageImageUrl: null,
      resolvedTabularPreview: null,
      verifiedGeneration: null,
    };
  }

  const resolvedContent = chunkDetail?.content || citation.content || citation.excerpt || null;
  const resolvedPageImageUrl = isChunkCitation
    ? chunkLoading
      ? null
      : (chunkDetail?.page_image_url ?? citation.page_image_url ?? null)
    : (citation.page_image_url ?? null);

  return {
    status: "live_unverified_identity",
    allowChunkPreview: isChunkCitation && !chunkLoading,
    allowTabularPreview: isTabularCitation && !tabularLoading && Boolean(tabularPreview),
    allowPageImagePreview: resolvedPageImageUrl !== null,
    allowStoredContentPreview: resolvedContent !== null,
    bannerKind: "info",
    bannerTitle: "Xem trước từ chỉ mục hiện tại",
    bannerDetail:
      "Nội dung đọc theo chỉ mục đang mở trong phiên này (chưa khóa cứng generation lịch sử).",
    resolvedContent,
    resolvedPageImageUrl,
    resolvedTabularPreview: tabularPreview ?? null,
    verifiedGeneration: null,
  };
}
