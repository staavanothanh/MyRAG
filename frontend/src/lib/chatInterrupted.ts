import type {
  ChatMessage,
  UnresolvedAttemptsLoadResult,
  UnresolvedChatAttempt,
} from "@/lib/api";

export type ChatInterruptionKind =
  | "aborted"
  | "stream_error"
  | "premature_end"
  | "network_error";

export type InterruptedTurnReason =
  | ChatInterruptionKind
  | "unresolved_attempt"
  | "unanswered_reload";

export interface InterruptedChatTurn {
  sessionId: string;
  query: string;
  reasonKind: InterruptedTurnReason;
  detail: string;
  partialText: string;
  dismissKey: string;
  attemptId?: string | null;
}

export interface InterruptedTurnCopy {
  title: string;
  costNotice: string;
}

export const MANUAL_RETRY_COST_NOTICE =
  "Hệ thống không tự gửi lại câu hỏi. Thử lại thủ công sẽ tạo một request mới đến mô hình AI và có thể phát sinh thêm phí hoặc lượt sử dụng mới.";

/**
 * Only treat an attempt as proven answered when the backend provides a direct
 * `assistant_message_id` link to a persisted assistant message.
 * Never infer completion from timestamps or another turn's assistant message.
 */
export function hasReliableAttemptAnswerLink(
  attempt: Pick<UnresolvedChatAttempt, "assistant_message_id">,
  messages: Pick<ChatMessage, "id" | "role">[]
): boolean {
  const linkedId =
    typeof attempt.assistant_message_id === "string"
      ? attempt.assistant_message_id.trim()
      : "";
  if (!linkedId) return false;
  return messages.some((m) => m.role === "assistant" && m.id === linkedId);
}

function compareIsoDesc(a: string, b: string): number {
  const ta = Date.parse(a);
  const tb = Date.parse(b);
  if (Number.isFinite(ta) && Number.isFinite(tb) && ta !== tb) {
    return tb - ta;
  }
  if (b > a) return 1;
  if (b < a) return -1;
  return 0;
}

function compareAttemptDesc(
  a: Pick<UnresolvedChatAttempt, "created_at" | "id">,
  b: Pick<UnresolvedChatAttempt, "created_at" | "id">
): number {
  const byTime = compareIsoDesc(a.created_at, b.created_at);
  if (byTime !== 0) return byTime;
  if (b.id > a.id) return 1;
  if (b.id < a.id) return -1;
  return 0;
}

export function classifyStreamFailure(params: {
  err: unknown;
  query: string;
  sessionId: string;
  partialText: string;
  sequence?: number;
  attemptId?: string | null;
}): InterruptedChatTurn {
  const { err, query, sessionId, partialText, sequence = 0, attemptId = null } = params;
  const cleanQuery = query.trim();
  const errObj =
    err && typeof err === "object"
      ? (err as { name?: unknown; kind?: unknown; message?: unknown })
      : null;
  const isAbort = errObj?.name === "AbortError";

  let reasonKind: ChatInterruptionKind = "network_error";
  if (isAbort) {
    reasonKind = "aborted";
  } else if (
    errObj?.name === "ChatStreamInterruptedError" &&
    (errObj.kind === "aborted" ||
      errObj.kind === "stream_error" ||
      errObj.kind === "premature_end" ||
      errObj.kind === "network_error")
  ) {
    reasonKind = errObj.kind;
  }

  const rawMessage =
    typeof errObj?.message === "string" && errObj.message.trim()
      ? errObj.message.trim()
      : typeof err === "string" && err.trim()
        ? err.trim()
        : "";

  let detail = rawMessage;
  if (reasonKind === "aborted") {
    detail = "Bạn đã dừng phản hồi trước khi hoàn tất.";
  } else if (!detail) {
    detail =
      reasonKind === "premature_end"
        ? "Luồng phản hồi kết thúc trước khi máy chủ xác nhận hoàn tất."
        : "Không thể kết nối tới máy chủ để nhận phần phản hồi còn lại.";
  }

  return {
    sessionId,
    query: cleanQuery,
    reasonKind,
    detail,
    partialText,
    dismissKey: `stream:${sessionId}:${sequence}:${reasonKind}`,
    attemptId,
  };
}

export function resolveInterruptedTurnForSession(params: {
  sessionId: string | null | undefined;
  isStreaming: boolean;
  recordedTurn: InterruptedChatTurn | null;
  unresolvedAttempts?: UnresolvedChatAttempt[] | null;
  unresolvedAttemptsComplete?: boolean;
  isUnresolvedAttemptsLoading?: boolean;
  isMessagesLoading?: boolean;
  messages: Pick<ChatMessage, "id" | "role" | "content">[];
  dismissedKeys?: Record<string, boolean>;
}): InterruptedChatTurn | null {
  const {
    sessionId,
    isStreaming,
    recordedTurn,
    unresolvedAttempts,
    unresolvedAttemptsComplete,
    isUnresolvedAttemptsLoading = false,
    isMessagesLoading = false,
    messages,
    dismissedKeys,
  } = params;
  if (!sessionId || isStreaming) return null;

  if (recordedTurn && recordedTurn.sessionId === sessionId) {
    const isRecordedDismissed =
      Boolean(dismissedKeys?.[recordedTurn.dismissKey]) ||
      Boolean(recordedTurn.attemptId && dismissedKeys?.[`attempt:${recordedTurn.attemptId}`]);
    const matchingAttempt =
      recordedTurn.attemptId && Array.isArray(unresolvedAttempts)
        ? unresolvedAttempts.find((a) => a.id === recordedTurn.attemptId)
        : undefined;
    const isRecordedReliablyAnswered = Boolean(
      matchingAttempt && hasReliableAttemptAnswerLink(matchingAttempt, messages)
    );
    if (!isRecordedDismissed && !isRecordedReliablyAnswered) {
      return recordedTurn;
    }
  }

  if (isMessagesLoading || isUnresolvedAttemptsLoading) {
    return null;
  }

  const isListComplete =
    Array.isArray(unresolvedAttempts) && unresolvedAttemptsComplete !== false;

  if (Array.isArray(unresolvedAttempts)) {
    const candidates = unresolvedAttempts
      .filter(
        (a) =>
          a.session_id === sessionId &&
          a.status === "unresolved" &&
          typeof a.query === "string" &&
          a.query.trim().length > 0 &&
          !dismissedKeys?.[`attempt:${a.id}`] &&
          !hasReliableAttemptAnswerLink(a, messages)
      )
      .slice()
      .sort(compareAttemptDesc);

    const latestAttempt = candidates[0];
    if (latestAttempt) {
      const dismissKey = `attempt:${latestAttempt.id}`;
      return {
        sessionId,
        query: latestAttempt.query.trim(),
        reasonKind: "unresolved_attempt",
        detail:
          "Yêu cầu này hiện ở trạng thái chưa xác nhận hoàn tất trên máy chủ (có thể vẫn đang xử lý, đã bị ngắt kết nối, dừng giữa chừng, hoặc câu trả lời đã lưu nhưng chưa gắn xác nhận hoàn tất). Không thể chắc chắn mô hình AI đã nhận hay xử lý yêu cầu này chưa. Nếu phía trên đã có câu trả lời bạn cần, hãy bấm Bỏ qua.",
        partialText: "",
        dismissKey,
        attemptId: latestAttempt.id,
      };
    }

    if (isListComplete) {
      return null;
    }
  }

  // Fallback only when unresolved-attempts could not be loaded completely (e.g. endpoint or later-page failure).
  if (messages.length > 0) {
    const last = messages[messages.length - 1];
    if (last && last.role === "user" && last.content.trim()) {
      const lastQuery = last.content.trim();
      if (
        recordedTurn &&
        recordedTurn.sessionId === sessionId &&
        dismissedKeys?.[recordedTurn.dismissKey] &&
        recordedTurn.query === lastQuery
      ) {
        return null;
      }
      const matchingKnownAttemptDismissedOrAnswered = Array.isArray(unresolvedAttempts)
        ? unresolvedAttempts.some(
            (a) =>
              a.session_id === sessionId &&
              typeof a.query === "string" &&
              a.query.trim() === lastQuery &&
              (Boolean(dismissedKeys?.[`attempt:${a.id}`]) ||
                hasReliableAttemptAnswerLink(a, messages))
          )
        : false;
      if (matchingKnownAttemptDismissedOrAnswered) {
        return null;
      }
      const dismissKey = `reload:${last.id}`;
      if (dismissedKeys?.[dismissKey]) {
        return null;
      }
      return {
        sessionId,
        query: lastQuery,
        reasonKind: "unanswered_reload",
        detail:
          "Không thể kiểm tra đầy đủ danh sách lượt chưa hoàn tất từ máy chủ; câu hỏi cuối hiện chưa có phản hồi được lưu và không rõ trạng thái xử lý trước đó.",
        partialText: "",
        dismissKey,
      };
    }
  }

  return null;
}

export interface InterruptedWorkspaceState {
  interruptedTurn: InterruptedChatTurn | null;
  incompleteError: string | null;
}

export function resolveInterruptedWorkspaceState(params: {
  sessionId: string | null | undefined;
  isStreaming: boolean;
  recordedTurn: InterruptedChatTurn | null;
  unresolvedAttemptsResult?: UnresolvedAttemptsLoadResult | null;
  unresolvedAttemptsQueryError?: string | null;
  isUnresolvedAttemptsLoading?: boolean;
  isMessagesLoading?: boolean;
  messages: Pick<ChatMessage, "id" | "role" | "content">[];
  dismissedKeys?: Record<string, boolean>;
}): InterruptedWorkspaceState {
  const {
    sessionId,
    isStreaming,
    recordedTurn,
    unresolvedAttemptsResult,
    unresolvedAttemptsQueryError = null,
    isUnresolvedAttemptsLoading = false,
    isMessagesLoading = false,
    messages,
    dismissedKeys,
  } = params;

  if (!sessionId || isStreaming) {
    return { interruptedTurn: null, incompleteError: null };
  }

  const interruptedTurn = resolveInterruptedTurnForSession({
    sessionId,
    isStreaming,
    recordedTurn,
    unresolvedAttempts: unresolvedAttemptsResult ? unresolvedAttemptsResult.attempts : undefined,
    unresolvedAttemptsComplete: unresolvedAttemptsResult
      ? unresolvedAttemptsResult.isComplete
      : false,
    isUnresolvedAttemptsLoading,
    isMessagesLoading,
    messages,
    dismissedKeys,
  });

  let incompleteError: string | null = null;
  if (!isMessagesLoading && !isUnresolvedAttemptsLoading) {
    if (unresolvedAttemptsQueryError) {
      incompleteError = unresolvedAttemptsQueryError;
    } else if (unresolvedAttemptsResult && !unresolvedAttemptsResult.isComplete) {
      incompleteError =
        unresolvedAttemptsResult.error ||
        "Không thể tải đầy đủ danh sách lượt xử lý chưa hoàn tất.";
    } else if (!unresolvedAttemptsResult) {
      incompleteError = "Không thể tải danh sách lượt xử lý chưa hoàn tất từ máy chủ.";
    }
  }

  return {
    interruptedTurn,
    incompleteError,
  };
}

export function getInterruptedTurnCopy(turn: InterruptedChatTurn): InterruptedTurnCopy {
  let title = "Phản hồi bị gián đoạn";
  if (turn.reasonKind === "aborted") {
    title = "Đã dừng tạo câu trả lời";
  } else if (turn.reasonKind === "premature_end") {
    title = "Kết nối phản hồi bị ngắt trước khi hoàn tất";
  } else if (turn.reasonKind === "unresolved_attempt") {
    title = "Lượt xử lý trước chưa xác nhận hoàn tất";
  } else if (turn.reasonKind === "unanswered_reload") {
    title = "Câu hỏi cuối chưa có phản hồi được lưu";
  }

  return {
    title,
    costNotice: MANUAL_RETRY_COST_NOTICE,
  };
}
