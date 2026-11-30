import type { ChatMessage } from "@/lib/api";

export type ChatInterruptionKind =
  | "aborted"
  | "stream_error"
  | "premature_end"
  | "network_error";

export type InterruptedTurnReason = ChatInterruptionKind | "unanswered_reload";

export interface InterruptedChatTurn {
  sessionId: string;
  query: string;
  reasonKind: InterruptedTurnReason;
  detail: string;
  partialText: string;
  dismissKey: string;
}

export interface InterruptedTurnCopy {
  title: string;
  costNotice: string;
}

export const MANUAL_RETRY_COST_NOTICE =
  "Hệ thống không tự gửi lại câu hỏi. Thử lại thủ công sẽ tạo một request mới đến mô hình AI và có thể phát sinh thêm phí hoặc lượt sử dụng mới.";

export function classifyStreamFailure(params: {
  err: unknown;
  query: string;
  sessionId: string;
  partialText: string;
  sequence?: number;
}): InterruptedChatTurn {
  const { err, query, sessionId, partialText, sequence = 0 } = params;
  const cleanQuery = query.trim();
  const errObj = err && typeof err === "object" ? (err as { name?: unknown; kind?: unknown; message?: unknown }) : null;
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
  };
}

export function resolveInterruptedTurnForSession(params: {
  sessionId: string | null | undefined;
  isStreaming: boolean;
  recordedTurn: InterruptedChatTurn | null;
  messages: Pick<ChatMessage, "id" | "role" | "content">[];
  dismissedKeys?: Record<string, boolean>;
}): InterruptedChatTurn | null {
  const { sessionId, isStreaming, recordedTurn, messages, dismissedKeys } = params;
  if (!sessionId || isStreaming) return null;

  if (recordedTurn && recordedTurn.sessionId === sessionId) {
    if (dismissedKeys?.[recordedTurn.dismissKey]) {
      return null;
    }
    return recordedTurn;
  }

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
          "Câu hỏi cuối chưa có phản hồi được lưu. Lượt trước có thể đã bị dừng hoặc gián đoạn trước khi hoàn tất.",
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
  } else if (turn.reasonKind === "unanswered_reload") {
    title = "Câu hỏi cuối chưa có phản hồi";
  }

  return {
    title,
    costNotice: MANUAL_RETRY_COST_NOTICE,
  };
}
