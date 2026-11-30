import type { ChatMessage, UnresolvedChatAttempt } from "@/lib/api";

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

export interface ParsedIsoMicros {
  sec: number;
  micros: number;
}

/**
 * Parse an ISO-8601 timestamp into UTC integer seconds + microseconds so fast
 * consecutive operations within the same millisecond remain strictly ordered.
 */
export function parseIsoTimestampMicros(
  iso: string | null | undefined
): ParsedIsoMicros | null {
  if (!iso || typeof iso !== "string") return null;
  const trimmed = iso.trim();
  if (!trimmed) return null;
  const ms = Date.parse(trimmed);
  if (!Number.isFinite(ms)) return null;

  const fracMatch = /\.(\d+)(?:Z|[+-]\d{2}:?\d{2})?$/i.exec(trimmed);
  const fracMicros = fracMatch ? Number(fracMatch[1].padEnd(6, "0").slice(0, 6)) : 0;
  return {
    sec: Math.floor(ms / 1000),
    micros: fracMicros,
  };
}

export function compareParsedIsoMicros(a: ParsedIsoMicros, b: ParsedIsoMicros): number {
  if (a.sec !== b.sec) return a.sec < b.sec ? -1 : 1;
  if (a.micros !== b.micros) return a.micros < b.micros ? -1 : 1;
  return 0;
}

/**
 * Return true only when we can prove from persisted session messages that an
 * assistant reply was saved at or after the unresolved attempt started.
 */
export function hasSavedAssistantReplyForAttempt(
  attempt: Pick<UnresolvedChatAttempt, "created_at" | "assistant_message_id">,
  messages: (Pick<ChatMessage, "id" | "role" | "content"> & { created_at?: string })[]
): boolean {
  if (
    attempt.assistant_message_id &&
    messages.some((m) => m.role === "assistant" && m.id === attempt.assistant_message_id)
  ) {
    return true;
  }
  if (messages.length === 0) return false;
  const last = messages[messages.length - 1];
  if (!last || last.role !== "assistant") return false;

  const attemptTs = parseIsoTimestampMicros(attempt.created_at);
  const replyTs = parseIsoTimestampMicros(last.created_at);
  if (attemptTs === null || replyTs === null) return false;

  return compareParsedIsoMicros(replyTs, attemptTs) >= 0;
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
  isUnresolvedAttemptsLoading?: boolean;
  isMessagesLoading?: boolean;
  messages: (Pick<ChatMessage, "id" | "role" | "content"> & { created_at?: string })[];
  dismissedKeys?: Record<string, boolean>;
}): InterruptedChatTurn | null {
  const {
    sessionId,
    isStreaming,
    recordedTurn,
    unresolvedAttempts,
    isUnresolvedAttemptsLoading = false,
    isMessagesLoading = false,
    messages,
    dismissedKeys,
  } = params;
  if (!sessionId || isStreaming) return null;

  if (recordedTurn && recordedTurn.sessionId === sessionId) {
    if (
      dismissedKeys?.[recordedTurn.dismissKey] ||
      (recordedTurn.attemptId && dismissedKeys?.[`attempt:${recordedTurn.attemptId}`])
    ) {
      return null;
    }
    const matchingAttempt =
      recordedTurn.attemptId && Array.isArray(unresolvedAttempts)
        ? unresolvedAttempts.find((a) => a.id === recordedTurn.attemptId)
        : undefined;
    if (matchingAttempt && hasSavedAssistantReplyForAttempt(matchingAttempt, messages)) {
      return null;
    }
    return recordedTurn;
  }

  if (isMessagesLoading || isUnresolvedAttemptsLoading) {
    return null;
  }

  if (Array.isArray(unresolvedAttempts)) {
    const candidates = unresolvedAttempts
      .filter(
        (a) =>
          a.session_id === sessionId &&
          a.status === "unresolved" &&
          typeof a.query === "string" &&
          a.query.trim().length > 0
      )
      .slice()
      .sort((a, b) => {
        const ta = parseIsoTimestampMicros(a.created_at);
        const tb = parseIsoTimestampMicros(b.created_at);
        if (ta !== null && tb !== null) {
          return compareParsedIsoMicros(tb, ta);
        }
        return String(b.created_at).localeCompare(String(a.created_at));
      });

    const latestAttempt = candidates[0];
    if (!latestAttempt) return null;

    const dismissKey = `attempt:${latestAttempt.id}`;
    if (dismissedKeys?.[dismissKey]) {
      return null;
    }

    if (hasSavedAssistantReplyForAttempt(latestAttempt, messages)) {
      return null;
    }

    return {
      sessionId,
      query: latestAttempt.query.trim(),
      reasonKind: "unresolved_attempt",
      detail:
        "Yêu cầu này hiện ở trạng thái chưa xác nhận hoàn tất trên máy chủ (có thể vẫn đang xử lý, đã bị ngắt kết nối hoặc dừng giữa chừng). Không thể chắc chắn mô hình AI đã nhận hay xử lý yêu cầu này chưa.",
      partialText: "",
      dismissKey,
      attemptId: latestAttempt.id,
    };
  }

  // Fallback only when unresolved-attempts could not be loaded (e.g. endpoint failure).
  if (messages.length > 0) {
    const last = messages[messages.length - 1];
    if (last && last.role === "user" && last.content.trim()) {
      const dismissKey = `reload:${last.id}`;
      if (dismissedKeys?.[dismissKey]) {
        return null;
      }
      return {
        sessionId,
        query: last.content.trim(),
        reasonKind: "unanswered_reload",
        detail:
          "Không thể kiểm tra danh sách lượt chưa hoàn tất từ máy chủ; câu hỏi cuối hiện chưa có phản hồi được lưu và không rõ trạng thái xử lý trước đó.",
        partialText: "",
        dismissKey,
      };
    }
  }

  return null;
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
