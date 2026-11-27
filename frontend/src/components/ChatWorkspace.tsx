"use client";

import { useEffect, useRef, useState } from "react";
import type { Components } from "react-markdown";
import {
  AlertTriangle,
  ArrowDown,
  BookOpen,
  Brain,
  List,
  Menu,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Square,
  Table2,
  Trash2,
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
  pendingUserQuery: string | null;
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
  onStopStreaming: () => void;
  onSelectCitation: (citation: CitationItem) => void;
  selectedChunkId: number | null;
  onToggleSidebar: () => void;
}

interface SlashCommandOption {
  command: string;
  fill: string;
  title: string;
  description: string;
  hint: string;
  icon: "memory" | "list" | "forget" | "sync";
}

const SLASH_COMMANDS: SlashCommandOption[] = [
  {
    command: "/memory",
    fill: "/memory ",
    title: "Lưu ghi nhớ mới",
    description: "Nhắc trợ lý ghi nhớ thói quen hoặc quy tắc trả lời của bạn",
    hint: 'Nhập điều muốn trợ lý nhớ (VD: "Luôn trình bày thuế suất dạng bảng") rồi nhấn Enter để lưu.',
    icon: "memory",
  },
  {
    command: "/memory list",
    fill: "/memory list",
    title: "Xem các ghi nhớ đã lưu",
    description: "Liệt kê toàn bộ quy tắc trợ lý đang ghi nhớ",
    hint: "Nhấn Enter để xem toàn bộ danh sách ghi nhớ hiện có.",
    icon: "list",
  },
  {
    command: "/memory forget",
    fill: "/memory forget ",
    title: "Xóa một ghi nhớ",
    description: "Gỡ bỏ quy tắc đã lưu trước đó",
    hint: "Nhập nội dung hoặc từ khóa ghi nhớ cần xóa rồi nhấn Enter.",
    icon: "forget",
  },
  {
    command: "/docs-update",
    fill: "/docs-update",
    title: "Kiểm tra cập nhật tài liệu",
    description: "Quét file mới và phát hiện mâu thuẫn nội dung trong kho",
    hint: "Nhấn Enter ngay để đồng bộ kho và rà soát tài liệu mới hoặc mâu thuẫn.",
    icon: "sync",
  },
];

const MARKDOWN_COMPONENTS: Components = {
  table: ({ children, ...props }) => (
    <div className="my-3 w-full overflow-x-auto rounded-md border border-border bg-card">
      <table className="w-full border-collapse text-sm" {...props}>
        {children}
      </table>
    </div>
  ),
  thead: ({ children, ...props }) => (
    <thead className="bg-muted/70 text-foreground" {...props}>
      {children}
    </thead>
  ),
  th: ({ children, ...props }) => (
    <th
      className="border-b border-border px-3 py-2 text-left text-xs font-semibold whitespace-nowrap"
      {...props}
    >
      {children}
    </th>
  ),
  td: ({ children, ...props }) => (
    <td className="border-t border-border/60 px-3 py-2 align-top text-sm" {...props}>
      {children}
    </td>
  ),
};

function SlashCommandIcon({ kind }: { kind: SlashCommandOption["icon"] }) {
  if (kind === "memory") return <Brain className="h-4 w-4 text-primary shrink-0" />;
  if (kind === "list") return <List className="h-4 w-4 text-teal shrink-0" />;
  if (kind === "forget") return <Trash2 className="h-4 w-4 text-warn shrink-0" />;
  return <RefreshCw className="h-4 w-4 text-primary shrink-0" />;
}

function VerificationBadge({ verification }: { verification: VerificationResult }) {
  if (verification.status === "verifying") {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted/60 px-2.5 py-0.5 text-xs text-muted-foreground"
        title="Đang đối chiếu câu trả lời với tài liệu gốc"
      >
        <span className="h-1.5 w-1.5 rounded-full bg-teal animate-pulse" />
        Đang kiểm tra nguồn…
      </span>
    );
  }
  if (verification.status === "verified") {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full border border-fern/30 bg-fern-tint px-2.5 py-0.5 text-xs font-medium text-fern-deep"
        title={verification.reason ?? "Nội dung đã được đối chiếu với tài liệu gốc"}
      >
        <ShieldCheck className="h-3.5 w-3.5" />
        Đã đối chiếu nguồn
      </span>
    );
  }
  if (verification.status === "error") {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full border border-destructive/35 bg-destructive-tint px-2.5 py-0.5 text-xs font-medium text-destructive"
        title={verification.reason ?? "Chưa thể kiểm chứng tự động"}
      >
        <ShieldAlert className="h-3.5 w-3.5" />
        Chưa kiểm chứng được
      </span>
    );
  }
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full border border-warn/35 bg-warn-tint px-2.5 py-0.5 text-xs font-medium text-warn-deep"
      title={verification.reason ?? "Một phần trích dẫn cần xem lại trực tiếp"}
    >
      <ShieldAlert className="h-3.5 w-3.5" />
      Cần xem lại nguồn
    </span>
  );
}

export function ChatWorkspace({
  session,
  messages,
  selectedCollections,
  pendingUserQuery,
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
  onStopStreaming,
  onSelectCitation,
  selectedChunkId,
  onToggleSidebar,
}: ChatWorkspaceProps) {
  const [draft, setDraft] = useState("");
  const [forcedSlashMenu, setForcedSlashMenu] = useState(false);
  const [dismissedSlashDraft, setDismissedSlashDraft] = useState<string | null>(null);
  const [selectedSlashIdx, setSelectedSlashIdx] = useState(0);
  const [showScrollBottom, setShowScrollBottom] = useState(false);

  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);
  const nearBottomRef = useRef(true);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const trimmedDraft = draft.trimStart();
  const isTypingSlashPrefix = (() => {
    if (!trimmedDraft.startsWith("/") || draft.includes("\n")) return false;
    if (!trimmedDraft.includes(" ")) return true;
    if (trimmedDraft.startsWith("/memory ")) {
      const rest = trimmedDraft.slice(8);
      return rest.length > 0 && ("list".startsWith(rest.toLowerCase()) || "forget".startsWith(rest.toLowerCase()));
    }
    return false;
  })();

  const filteredSlashCommands = (() => {
    if (forcedSlashMenu && !trimmedDraft.startsWith("/")) return SLASH_COMMANDS;
    if (!trimmedDraft.startsWith("/")) return [];
    const q = trimmedDraft.toLowerCase();
    return SLASH_COMMANDS.filter((item) => item.command.toLowerCase().startsWith(q));
  })();

  const isSlashMenuOpen =
    !isStreaming &&
    filteredSlashCommands.length > 0 &&
    (forcedSlashMenu || (isTypingSlashPrefix && dismissedSlashDraft !== draft));

  const activeSlashIdx =
    filteredSlashCommands.length > 0
      ? Math.min(selectedSlashIdx, filteredSlashCommands.length - 1)
      : 0;

  const activeSlashHint: SlashCommandOption | null = (() => {
    const low = trimmedDraft.toLowerCase();
    if (low.startsWith("/memory forget")) return SLASH_COMMANDS[2];
    if (low.startsWith("/memory list")) return SLASH_COMMANDS[1];
    if (low.startsWith("/memory ")) return SLASH_COMMANDS[0];
    if (low.startsWith("/docs-update")) return SLASH_COMMANDS[3];
    return null;
  })();

  useEffect(() => {
    if (nearBottomRef.current) {
      endRef.current?.scrollIntoView({ behavior: isStreaming ? "auto" : "smooth" });
    }
  }, [
    messages,
    pendingUserQuery,
    streamingText,
    streamingStatus,
    streamingVerification,
    pendingMemoryCard,
    isStreaming,
  ]);

  const handleScroll = () => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    const near = distance < 120;
    nearBottomRef.current = near;
    setShowScrollBottom(!near);
  };

  const scrollToBottom = () => {
    nearBottomRef.current = true;
    setShowScrollBottom(false);
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  const applySlashCommand = (option: SlashCommandOption) => {
    setDraft(option.fill);
    setForcedSlashMenu(false);
    setDismissedSlashDraft(null);
    setSelectedSlashIdx(0);
    window.requestAnimationFrame(() => {
      textareaRef.current?.focus();
    });
  };

  const handleSubmit = () => {
    const trimmed = draft.trim();
    if (!trimmed || isStreaming) return;
    nearBottomRef.current = true;
    setShowScrollBottom(false);
    setDraft("");
    setForcedSlashMenu(false);
    setDismissedSlashDraft(null);
    onSendMessage(trimmed);
  };

  const handleToggleSlashMenu = () => {
    if (isSlashMenuOpen) {
      setForcedSlashMenu(false);
      setDismissedSlashDraft(draft);
    } else {
      setForcedSlashMenu(true);
      setSelectedSlashIdx(0);
      if (!draft.trim()) {
        setDraft("/");
      }
      window.requestAnimationFrame(() => {
        textareaRef.current?.focus();
      });
    }
  };

  return (
    <main className="relative flex flex-1 flex-col min-w-0 bg-background">
      <header className="flex items-center justify-between gap-3 border-b border-border px-4 py-3 bg-card/60">
        <div className="flex items-center gap-2 min-w-0">
          <Button
            variant="ghost"
            size="icon"
            className="md:hidden h-9 w-9 shrink-0"
            onClick={onToggleSidebar}
            aria-label="Mở thanh kho tài liệu"
          >
            <Menu className="h-4 w-4" />
          </Button>
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold text-foreground">
              {session?.title ?? "MyRAG — Trợ lý tra cứu tài liệu"}
            </h1>
            <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <span>Phạm vi:</span>
              {selectedCollections.length === 0 ? (
                <Badge variant="secondary" className="text-xs font-normal">
                  Tất cả kho
                </Badge>
              ) : (
                selectedCollections.map((col) => (
                  <Badge key={col} variant="secondary" className="text-xs font-normal">
                    {col === "root" ? "Thư mục gốc" : col}
                  </Badge>
                ))
              )}
            </div>
          </div>
        </div>
      </header>

      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto px-4 py-6 space-y-6"
      >
        {messages.length === 0 && !pendingUserQuery && !isStreaming && (
          <div className="mx-auto max-w-xl rounded-lg border border-border bg-card p-6 text-center space-y-2.5 mt-8">
            <Sparkles className="mx-auto h-6 w-6 text-primary" />
            <h2 className="font-display text-base font-semibold text-foreground">
              Hỏi đáp trực tiếp trên tài liệu của bạn
            </h2>
            <p className="text-sm text-muted-foreground leading-relaxed">
              Đặt câu hỏi về văn bản, PDF scan hoặc bảng tính Excel trên máy. Mọi câu trả lời
              đều kèm trích dẫn nguồn và trang/dòng gốc để bạn đối chiếu ngay.
            </p>
          </div>
        )}

        {messages.map((m) => (
          <div
            key={m.id}
            className={cn(
              "mx-auto max-w-3xl flex flex-col gap-2.5",
              m.role === "user" ? "items-end" : "items-start border-b border-border/50 pb-5 last:border-b-0"
            )}
          >
            {m.role === "user" ? (
              <div className="rounded-lg bg-primary px-4 py-2.5 text-[15px] leading-relaxed text-primary-foreground max-w-[82%]">
                <p className="whitespace-pre-wrap">{m.content}</p>
              </div>
            ) : (
              <div className="w-full text-[15px] leading-[1.68] text-foreground">
                <div className="prose prose-sm dark:prose-invert max-w-none break-words text-[15px] leading-[1.68]">
                  <ReactMarkdown remarkPlugins={[remarkGfm]} components={MARKDOWN_COMPONENTS}>
                    {m.content}
                  </ReactMarkdown>
                </div>
              </div>
            )}

            {m.role === "assistant" && (m.citations?.length > 0 || m.metadata?.verification) && (
              <div className="flex flex-wrap items-center gap-2 pt-0.5">
                {m.metadata?.verification && (
                  <VerificationBadge verification={m.metadata.verification} />
                )}
                {m.citations?.map((c, idx) => (
                  <button
                    key={`${m.id}-${c.chunk_id}-${idx}`}
                    type="button"
                    onClick={() => onSelectCitation(c)}
                    title={c.label}
                    className={cn(
                      "inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs transition-colors",
                      selectedChunkId === c.chunk_id
                        ? "border-teal/45 bg-teal-tint text-teal-deep font-medium"
                        : "border-border bg-card hover:bg-accent text-muted-foreground hover:text-foreground"
                    )}
                  >
                    {c.is_conflict ? (
                      <AlertTriangle className="h-3.5 w-3.5 text-warn shrink-0" />
                    ) : c.source_type === "tabular" ? (
                      <Table2 className="h-3.5 w-3.5 text-teal shrink-0" />
                    ) : (
                      <BookOpen className="h-3.5 w-3.5 text-teal shrink-0" />
                    )}
                    <span className="truncate max-w-[260px]">{c.label}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}

        {pendingUserQuery && (
          <div className="mx-auto max-w-3xl flex flex-col items-end">
            <div className="rounded-lg bg-primary px-4 py-2.5 text-[15px] leading-relaxed text-primary-foreground max-w-[82%]">
              <p className="whitespace-pre-wrap">{pendingUserQuery}</p>
            </div>
          </div>
        )}

        {isStreaming && (
          <div className="mx-auto max-w-3xl flex flex-col items-start gap-2.5">
            <div className="flex flex-wrap items-center gap-2">
              {streamingStatus && (
                <div className="inline-flex items-center gap-2 rounded-full border border-border bg-card px-3 py-1 text-xs text-muted-foreground">
                  <span className="h-2 w-2 rounded-full bg-teal animate-pulse" />
                  <span>{streamingStatus}</span>
                </div>
              )}
              {streamingVerification && <VerificationBadge verification={streamingVerification} />}
            </div>
            {streamingText && (
              <div className="w-full text-[15px] leading-[1.68] text-foreground">
                <div className="prose prose-sm dark:prose-invert max-w-none break-words text-[15px] leading-[1.68]">
                  <ReactMarkdown remarkPlugins={[remarkGfm]} components={MARKDOWN_COMPONENTS}>
                    {streamingText}
                  </ReactMarkdown>
                </div>
              </div>
            )}
          </div>
        )}

        {pendingMemoryCard &&
          (pendingMemoryCard.event_type === "proposed" ||
            pendingMemoryCard.event_type === "suggested") &&
          pendingMemoryCard.suggested_content && (
            <div className="mx-auto max-w-3xl rounded-md border border-fern/40 bg-fern-tint p-3 text-xs flex items-center justify-between gap-3">
              <div className="flex items-start gap-2 min-w-0">
                <Brain className="h-4 w-4 text-primary shrink-0 mt-0.5" />
                <div>
                  <div className="font-medium text-foreground">Lưu vào ghi nhớ cá nhân?</div>
                  <p className="text-muted-foreground mt-0.5">
                    {pendingMemoryCard.suggested_content}
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                <Button
                  size="sm"
                  className="h-8 px-3 text-xs"
                  onClick={() => onApproveMemory(pendingMemoryCard.suggested_content!)}
                >
                  Lưu
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-8 px-2.5 text-xs"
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
                  Đã tự lưu ghi nhớ: <strong>{pendingMemoryCard.memory.content}</strong>
                </span>
              </div>
              <Button
                size="sm"
                variant="outline"
                className="h-8 px-2.5 text-xs gap-1 shrink-0"
                onClick={() => onUndoAutoMemory(pendingMemoryCard.memory!.id)}
              >
                <Undo2 className="h-3.5 w-3.5" /> Hoàn tác
              </Button>
            </div>
          )}

        {pendingConflictCard && pendingConflictCard.total_pending > 0 && (
          <div className="mx-auto max-w-3xl rounded-md border border-warn/40 bg-warn-tint p-3 text-xs flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-warn shrink-0" />
              <span>
                Phát hiện <strong>{pendingConflictCard.total_pending}</strong> mâu thuẫn tài liệu
                đang chờ bạn chọn bản áp dụng.
              </span>
            </div>
            <Button size="sm" variant="outline" className="h-8 text-xs" onClick={onOpenConflicts}>
              Mở bảng đối chiếu
            </Button>
          </div>
        )}

        <div ref={endRef} />
      </div>

      {showScrollBottom && (
        <div className="pointer-events-none absolute bottom-28 right-6 z-20">
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={scrollToBottom}
            className="pointer-events-auto h-9 gap-1.5 rounded-full bg-card shadow-[var(--shadow-pop)] text-xs"
            aria-label="Cuộn xuống cuối cuộc trò chuyện"
          >
            <ArrowDown className="h-3.5 w-3.5" />
            Xuống cuối
          </Button>
        </div>
      )}

      <div className="border-t border-border bg-card/40 p-3">
        <div className="relative mx-auto max-w-3xl space-y-2">
          {isSlashMenuOpen && (
            <div
              role="listbox"
              aria-label="Danh sách lệnh nhanh"
              className="absolute bottom-full left-0 right-0 z-30 mb-2 overflow-hidden rounded-lg border border-border bg-popover shadow-[var(--shadow-pop)]"
            >
              <div className="flex items-center justify-between border-b border-border/70 bg-muted/40 px-3 py-1.5 text-xs text-muted-foreground">
                <span>Chọn lệnh nhanh</span>
                <span className="font-mono">↑ ↓ chọn · Tab điền · Esc đóng</span>
              </div>
              <div className="max-h-60 overflow-y-auto p-1">
                {filteredSlashCommands.map((item, idx) => {
                  const selected = idx === activeSlashIdx;
                  return (
                    <button
                      key={item.command}
                      type="button"
                      role="option"
                      aria-selected={selected}
                      onMouseEnter={() => setSelectedSlashIdx(idx)}
                      onMouseDown={(e) => {
                        e.preventDefault();
                        applySlashCommand(item);
                      }}
                      className={cn(
                        "flex w-full items-start gap-2.5 rounded-md px-3 py-2 text-left transition-colors",
                        selected
                          ? "bg-fern-tint text-foreground"
                          : "hover:bg-accent text-foreground"
                      )}
                    >
                      <span className="mt-0.5">
                        <SlashCommandIcon kind={item.icon} />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <code className="font-mono text-xs font-semibold text-primary">
                            {item.command}
                          </code>
                          <span className="text-xs font-medium">{item.title}</span>
                        </div>
                        <p className="text-xs text-muted-foreground truncate">{item.description}</p>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {activeSlashHint && (
            <div className="flex items-center gap-2 rounded-md border border-teal/35 bg-teal-tint/60 px-3 py-1.5 text-xs text-foreground">
              <SlashCommandIcon kind={activeSlashHint.icon} />
              <span className="font-mono font-semibold text-teal-deep shrink-0">
                {activeSlashHint.command}
              </span>
              <span className="text-muted-foreground">{activeSlashHint.hint}</span>
            </div>
          )}

          <div className="flex items-end gap-2">
            <Textarea
              ref={textareaRef}
              value={draft}
              onChange={(e) => {
                setDraft(e.target.value);
                setForcedSlashMenu(false);
                setDismissedSlashDraft(null);
              }}
              onKeyDown={(e) => {
                if (isSlashMenuOpen && filteredSlashCommands.length > 0) {
                  if (e.key === "ArrowDown") {
                    e.preventDefault();
                    setSelectedSlashIdx((prev) => (prev + 1) % filteredSlashCommands.length);
                    return;
                  }
                  if (e.key === "ArrowUp") {
                    e.preventDefault();
                    setSelectedSlashIdx(
                      (prev) => (prev - 1 + filteredSlashCommands.length) % filteredSlashCommands.length
                    );
                    return;
                  }
                  if (e.key === "Tab") {
                    e.preventDefault();
                    applySlashCommand(filteredSlashCommands[activeSlashIdx]);
                    return;
                  }
                  if (e.key === "Escape") {
                    e.preventDefault();
                    setForcedSlashMenu(false);
                    setDismissedSlashDraft(draft);
                    return;
                  }
                  if (e.key === "Enter" && !e.shiftKey) {
                    const picked = filteredSlashCommands[activeSlashIdx];
                    if (draft.trim() !== picked.fill.trim()) {
                      e.preventDefault();
                      applySlashCommand(picked);
                      return;
                    }
                  }
                }
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleSubmit();
                }
              }}
              placeholder="Nhập câu hỏi hoặc gõ / để mở lệnh nhanh… (Enter gửi, Shift+Enter xuống dòng)"
              rows={2}
              className="min-h-[52px] max-h-40 resize-none bg-background text-[15px]"
              disabled={isStreaming}
            />
            {isStreaming ? (
              <Button
                type="button"
                variant="outline"
                onClick={onStopStreaming}
                className="h-[52px] px-4 shrink-0 border-warn/50 text-warn-deep hover:bg-warn-tint"
                aria-label="Dừng trả lời"
                title="Dừng trả lời"
              >
                <Square className="h-4 w-4 fill-current" />
              </Button>
            ) : (
              <Button
                type="button"
                onClick={handleSubmit}
                disabled={!draft.trim()}
                className="h-[52px] px-4 shrink-0"
                aria-label="Gửi câu hỏi"
                title="Gửi câu hỏi"
              >
                <Send className="h-4 w-4" />
              </Button>
            )}
          </div>
          <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground px-1">
            <button
              type="button"
              onClick={handleToggleSlashMenu}
              className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 hover:bg-accent hover:text-foreground transition-colors"
            >
              <span>Gõ</span>
              <code className="rounded border border-border bg-background px-1 font-mono text-[11px]">
                /
              </code>
              <span>để mở lệnh nhanh</span>
            </button>
            <span>Luôn đối chiếu theo tài liệu gốc</span>
          </div>
        </div>
      </div>
    </main>
  );
}
