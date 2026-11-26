"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Brain,
  Menu,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Table2,
  Undo2,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type {
  ChatMessage,
  ChatSession,
  CitationItem,
  ConflictEventPayload,
  MemoryEventPayload,
  VerificationResult,
} from "@/lib/api";
import { cn } from "@/lib/utils";

interface ChatWorkspaceProps {
  session: ChatSession | undefined;
  messages: ChatMessage[];
  selectedCollections: string[];
  streamingText: string;
  streamingStatus: string;
  streamingVerification: VerificationResult | null;
  pendingMemoryCard: MemoryEventPayload | null;
  pendingConflictCard: ConflictEventPayload | null;
  onApproveMemory: (content: string) => void;
  onDismissMemoryCard: () => void;
  onUndoAutoMemory: (id: string) => void;
  onOpenConflicts: () => void;
  isStreaming: boolean;
  onSendMessage: (query: string) => void;
  onSelectCitation: (citation: CitationItem) => void;
  selectedChunkId: number | null;
  onToggleSidebar: () => void;
}

function VerificationBadge({ verification }: { verification: VerificationResult }) {
  if (verification.status === "verifying") {
    return (
      <span
        className="inline-flex items-center gap-1 rounded-full border border-border bg-muted/60 px-2 py-0.5 text-[11px] text-muted-foreground"
        title="Đang chạy hậu kiểm Chốt 3"
      >
        <span className="h-1.5 w-1.5 rounded-full bg-primary animate-pulse" />
        Đang xác minh…
      </span>
    );
  }
  if (verification.status === "verified") {
    return (
      <span
        className="inline-flex items-center gap-1 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-400"
        title={verification.reason ?? "Đã xác minh bằng chứng & trích dẫn"}
      >
        <ShieldCheck className="h-3 w-3" />
        Verified
      </span>
    );
  }
  if (verification.status === "error") {
    return (
      <span
        className="inline-flex items-center gap-1 rounded-full border border-destructive/40 bg-destructive/10 px-2 py-0.5 text-[11px] font-medium text-destructive"
        title={verification.reason ?? "Lỗi kiểm chứng System One"}
      >
        <ShieldAlert className="h-3 w-3" />
        Lỗi xác minh
      </span>
    );
  }
  return (
    <span
      className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-700 dark:text-amber-400"
      title={verification.reason ?? "Một phần trích dẫn cần kiểm tra lại"}
    >
      <ShieldAlert className="h-3 w-3" />
      Cần kiểm tra lại
    </span>
  );
}

export function ChatWorkspace({
  session,
  messages,
  selectedCollections,
  streamingText,
  streamingStatus,
  streamingVerification,
  pendingMemoryCard,
  pendingConflictCard,
  onApproveMemory,
  onDismissMemoryCard,
  onUndoAutoMemory,
  onOpenConflicts,
  isStreaming,
  onSendMessage,
  onSelectCitation,
  selectedChunkId,
  onToggleSidebar,
}: ChatWorkspaceProps) {
  const [draft, setDraft] = useState("");
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamingText, streamingStatus, streamingVerification, pendingMemoryCard]);

  const handleSubmit = () => {
    const trimmed = draft.trim();
    if (!trimmed || isStreaming) return;
    setDraft("");
    onSendMessage(trimmed);
  };

  return (
    <main className="flex flex-1 flex-col min-w-0 bg-background">
      <header className="flex items-center justify-between gap-3 border-b border-border px-4 py-3 bg-card/60">
        <div className="flex items-center gap-2 min-w-0">
          <Button
            variant="ghost"
            size="icon"
            className="md:hidden h-8 w-8 shrink-0"
            onClick={onToggleSidebar}
          >
            <Menu className="h-4 w-4" />
          </Button>
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold">
              {session?.title ?? "MyRAG — Hỏi đáp tài liệu"}
            </h1>
            <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
              <span>Phạm vi:</span>
              {selectedCollections.length === 0 ? (
                <Badge variant="secondary" className="text-[10px]">
                  Tất cả kho
                </Badge>
              ) : (
                selectedCollections.map((col) => (
                  <Badge key={col} variant="secondary" className="text-[10px]">
                    {col}
                  </Badge>
                ))
              )}
            </div>
          </div>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto px-4 py-5 space-y-5">
        {messages.length === 0 && !isStreaming && (
          <div className="mx-auto max-w-xl rounded-lg border border-border bg-card p-6 text-center space-y-2 mt-8">
            <Sparkles className="mx-auto h-6 w-6 text-primary" />
            <h2 className="font-display text-base font-semibold">Sẵn sàng tra cứu kho cục bộ</h2>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Hỗ trợ văn bản, PDF scan/biểu đồ (Track B), bảng biểu Excel/CSV (Track A DuckDB),
              <code className="font-mono"> /memory </code> và{" "}
              <code className="font-mono">/docs-update</code> qua 3 điểm chốt{" "}
              <strong>System One</strong>.
            </p>
          </div>
        )}

        {messages.map((m) => (
          <div
            key={m.id}
            className={cn(
              "mx-auto max-w-3xl flex flex-col gap-2",
              m.role === "user" ? "items-end" : "items-start"
            )}
          >
            <div
              className={cn(
                "rounded-lg px-4 py-3 text-sm leading-relaxed",
                m.role === "user"
                  ? "bg-primary text-primary-foreground max-w-[82%]"
                  : "bg-card border border-border text-card-foreground w-full"
              )}
            >
              {m.role === "user" ? (
                <p className="whitespace-pre-wrap">{m.content}</p>
              ) : (
                <div className="prose prose-sm dark:prose-invert max-w-none break-words">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown>
                </div>
              )}
            </div>

            {m.role === "assistant" && (m.citations?.length > 0 || m.metadata?.verification) && (
              <div className="flex flex-wrap items-center gap-1.5 pl-1">
                {m.metadata?.verification && (
                  <VerificationBadge verification={m.metadata.verification} />
                )}
                {m.citations?.map((c, idx) => (
                  <button
                    key={`${m.id}-${c.chunk_id}-${idx}`}
                    type="button"
                    onClick={() => onSelectCitation(c)}
                    className={cn(
                      "inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] transition-colors",
                      selectedChunkId === c.chunk_id
                        ? "border-primary bg-primary/10 text-primary font-medium"
                        : "border-border bg-card hover:bg-accent text-muted-foreground hover:text-foreground"
                    )}
                  >
                    {c.is_conflict ? (
                      <AlertTriangle className="h-3 w-3 text-amber-600 shrink-0" />
                    ) : c.source_type === "tabular" ? (
                      <Table2 className="h-3 w-3 text-primary shrink-0" />
                    ) : (
                      <BookOpen className="h-3 w-3 text-primary shrink-0" />
                    )}
                    <span className="truncate max-w-[240px]">{c.label}</span>
                    {c.source_type !== "tabular" && (
                      <span className="font-mono text-[10px] opacity-75">
                        {Math.round(c.s1_evid * 100)}%
                      </span>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}

        {isStreaming && (
          <div className="mx-auto max-w-3xl flex flex-col items-start gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {streamingStatus && (
                <div className="inline-flex items-center gap-2 rounded-full border border-border bg-card px-3 py-1 text-xs text-muted-foreground">
                  <span className="h-2 w-2 rounded-full bg-primary animate-pulse" />
                  <span>{streamingStatus}</span>
                </div>
              )}
              {streamingVerification && <VerificationBadge verification={streamingVerification} />}
            </div>
            {streamingText && (
              <div className="w-full rounded-lg border border-border bg-card px-4 py-3 text-sm leading-relaxed">
                <div className="prose prose-sm dark:prose-invert max-w-none break-words">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{streamingText}</ReactMarkdown>
                </div>
              </div>
            )}
          </div>
        )}

        {pendingMemoryCard &&
          (pendingMemoryCard.event_type === "proposed" ||
            pendingMemoryCard.event_type === "suggested") &&
          pendingMemoryCard.suggested_content && (
            <div className="mx-auto max-w-3xl rounded-md border border-primary/40 bg-primary/5 p-3 text-xs flex items-center justify-between gap-3">
              <div className="flex items-start gap-2 min-w-0">
                <Brain className="h-4 w-4 text-primary shrink-0 mt-0.5" />
                <div>
                  <div className="font-medium text-foreground">Lưu vào User Memory?</div>
                  <p className="text-muted-foreground mt-0.5">
                    {pendingMemoryCard.suggested_content}
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                <Button
                  size="sm"
                  className="h-7 px-2.5 text-xs"
                  onClick={() => onApproveMemory(pendingMemoryCard.suggested_content!)}
                >
                  Lưu
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-7 px-2 text-xs"
                  onClick={onDismissMemoryCard}
                >
                  Bỏ qua
                </Button>
              </div>
            </div>
          )}

        {pendingMemoryCard &&
          pendingMemoryCard.event_type === "auto_saved" &&
          pendingMemoryCard.memory && (
            <div className="mx-auto max-w-3xl rounded-md border border-border bg-card p-3 text-xs flex items-center justify-between gap-3">
              <div className="flex items-center gap-2 min-w-0">
                <Brain className="h-4 w-4 text-primary shrink-0" />
                <span className="truncate">
                  Đã tự lưu vào Memory: <strong>{pendingMemoryCard.memory.content}</strong>
                </span>
              </div>
              <Button
                size="sm"
                variant="outline"
                className="h-7 px-2 text-xs gap-1 shrink-0"
                onClick={() => onUndoAutoMemory(pendingMemoryCard.memory!.id)}
              >
                <Undo2 className="h-3 w-3" /> Hoàn tác
              </Button>
            </div>
          )}

        {pendingConflictCard && pendingConflictCard.total_pending > 0 && (
          <div className="mx-auto max-w-3xl rounded-md border border-amber-500/40 bg-amber-500/10 p-3 text-xs flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0" />
              <span>
                Phát hiện <strong>{pendingConflictCard.total_pending}</strong> xung đột tài liệu
                đang chờ bạn chọn phiên bản hiệu lực.
              </span>
            </div>
            <Button size="sm" variant="outline" className="h-7 text-xs" onClick={onOpenConflicts}>
              Mở bảng đối chiếu
            </Button>
          </div>
        )}

        <div ref={endRef} />
      </div>

      <div className="border-t border-border bg-card/40 p-3">
        <div className="mx-auto max-w-3xl space-y-1.5">
          <div className="flex items-end gap-2">
            <Textarea
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleSubmit();
                }
              }}
              placeholder="Đặt câu hỏi hoặc gõ /memory, /docs-update... (Enter gửi, Shift+Enter xuống dòng)"
              rows={2}
              className="min-h-[52px] max-h-40 resize-none bg-background text-sm"
              disabled={isStreaming}
            />
            <Button
              onClick={handleSubmit}
              disabled={isStreaming || !draft.trim()}
              className="h-[52px] px-4 shrink-0"
            >
              <Send className="h-4 w-4" />
            </Button>
          </div>
          <div className="flex items-center justify-between text-[11px] text-muted-foreground px-1">
            <span>Lệnh: `/memory &lt;text|list|forget&gt;` · `/docs-update`</span>
            <span className="font-mono">Chốt 1 · Chốt 2 · Chốt 3 Active</span>
          </div>
        </div>
      </div>
    </main>
  );
}
