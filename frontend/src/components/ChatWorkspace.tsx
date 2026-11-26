"use client";

import { useEffect, useRef, useState } from "react";
import { AlertTriangle, BookOpen, Menu, Send, Sparkles } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { ChatMessage, ChatSession, CitationItem } from "@/lib/api";
import { cn } from "@/lib/utils";

interface ChatWorkspaceProps {
  session: ChatSession | undefined;
  messages: ChatMessage[];
  selectedCollections: string[];
  streamingText: string;
  streamingStatus: string;
  isStreaming: boolean;
  onSendMessage: (query: string) => void;
  onSelectCitation: (citation: CitationItem) => void;
  selectedChunkId: number | null;
  onToggleSidebar: () => void;
}

export function ChatWorkspace({
  session,
  messages,
  selectedCollections,
  streamingText,
  streamingStatus,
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
  }, [messages, streamingText, streamingStatus]);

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
              Mọi câu hỏi đều đi qua Hybrid Search (FTS5 + sqlite-vec) và cổng kiểm chứng{" "}
              <strong>System One</strong> để lọc nhiễu / prompt injection trước khi sinh câu trả
              lời kèm trích dẫn trang hoặc dòng gốc.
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

            {m.role === "assistant" && m.citations && m.citations.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pl-1">
                {m.citations.map((c) => (
                  <button
                    key={`${m.id}-${c.chunk_id}`}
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
                    ) : (
                      <BookOpen className="h-3 w-3 text-primary shrink-0" />
                    )}
                    <span className="truncate max-w-[230px]">{c.label}</span>
                    <span className="font-mono text-[10px] opacity-75">
                      {Math.round(c.s1_evid * 100)}%
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}

        {isStreaming && (
          <div className="mx-auto max-w-3xl flex flex-col items-start gap-2">
            {streamingStatus && (
              <div className="inline-flex items-center gap-2 rounded-full border border-border bg-card px-3 py-1 text-xs text-muted-foreground">
                <span className="h-2 w-2 rounded-full bg-primary animate-pulse" />
                <span>{streamingStatus}</span>
              </div>
            )}
            {streamingText && (
              <div className="w-full rounded-lg border border-border bg-card px-4 py-3 text-sm leading-relaxed">
                <div className="prose prose-sm dark:prose-invert max-w-none break-words">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{streamingText}</ReactMarkdown>
                </div>
              </div>
            )}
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
              placeholder="Đặt câu hỏi về tài liệu trong kho... (Enter gửi, Shift+Enter xuống dòng)"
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
            <span>Hỗ trợ `/memory` &amp; `/docs-update` (Phase 3 hooks — 0 token khi chưa kích hoạt)</span>
            <span className="font-mono">Chốt 2: System One Active</span>
          </div>
        </div>
      </div>
    </main>
  );
}
