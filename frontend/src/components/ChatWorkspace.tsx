"use client";

import { useEffect, useRef, useState } from "react";
import type { Components } from "react-markdown";
import {
  AlertTriangle,
  ArrowDown,
  BookOpen,
  Brain,
  Check,
  Copy,
  List,
  Menu,
  PanelLeftOpen,
  Paperclip,
  RefreshCw,
  RotateCw,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Square,
  Table2,
  Trash2,
  Undo2,
  X,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type {
  ChatMessage,
  ChatSession,
  CitationItem,
  ConflictEventPayload,
  MemoryEventPayload,
  PinnedScopeMode,
  VaultFileItem,
  VerificationResult,
} from "@/lib/api";
import { getInterruptedTurnCopy, type InterruptedChatTurn } from "@/lib/chatInterrupted";
import {
  buildPinnedStarterPrompts,
  extractPinnedBadgesFromMessage,
  type PinnedEvidenceItem,
} from "@/lib/localSearch";
import { getVerificationDisplay } from "@/lib/verification";
import { cn } from "@/lib/utils";
import { ModeSwitchPills } from "./search/ModeSwitchPills";
import { PinnedEvidenceTray } from "./search/PinnedEvidenceTray";

interface ChatWorkspaceProps {
  session: ChatSession | undefined;
  messages: ChatMessage[];
  vaultFiles: VaultFileItem[];
  selectedFiles: { id: string; title: string }[];
  onClearScope: () => void;
  pinnedItems?: PinnedEvidenceItem[];
  pinnedScopeMode?: PinnedScopeMode;
  onChangePinnedScopeMode?: (mode: PinnedScopeMode) => void;
  onRemovePinnedItem?: (key: string) => void;
  onClearPinnedItems?: () => void;
  onPreviewPinnedCitation?: (citations: CitationItem[], index: number) => void;
  onSwitchToSearchMode?: () => void;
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
  interruptedTurn?: InterruptedChatTurn | null;
  onRetryInterrupted?: (query: string) => void;
  onDismissInterrupted?: (dismissKey: string) => void;
  unresolvedAttemptsIncompleteError?: string | null;
  isReloadingUnresolvedAttempts?: boolean;
  onReloadUnresolvedAttempts?: () => void;
  onSelectCitation: (citations: CitationItem[], index: number, messageId: string) => void;
  onResolveCitation: (citations: CitationItem[], label: string, messageId: string) => void;
  selectedChunkId: number | null;
  selectedCitationRef?: { messageId: string | null; sourceIndex: number | null } | null;
  onToggleSidebar: () => void;
  desktopSidebarOpen: boolean;
  onToggleDesktopSidebar: () => void;
  onOpenQuickSwitcher: () => void;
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

function formatCitationLocation(c: CitationItem): string {
  if (c.source_type === "tabular") {
    if (c.sheet_name && c.row_index !== null && c.row_index !== undefined) {
      return `${c.sheet_name} · Dòng ${c.row_index}`;
    }
    if (c.sheet_name) return c.sheet_name;
    if (c.row_index !== null && c.row_index !== undefined) return `Dòng ${c.row_index}`;
    return c.label;
  }
  if (c.page_start !== null && c.page_start !== undefined) {
    if (c.page_end && c.page_end !== c.page_start) {
      return `Trang ${c.page_start}–${c.page_end}`;
    }
    return `Trang ${c.page_start}`;
  }
  if (c.line_start !== null && c.line_start !== undefined) {
    if (c.line_end && c.line_end !== c.line_start) {
      return `Dòng ${c.line_start}–${c.line_end}`;
    }
    return `Dòng ${c.line_start}`;
  }
  return c.section_path || c.label;
}

const KNOWN_CITATION_EXTS = [".pdf", ".md", ".txt", ".docx", ".xlsx", ".csv"];
const STRUCTURAL_SPAN_RE = /^([^\d,\[\]|]+?)\s*#?\s*\d+(?:\s*[-–]\s*\d+)?$/;
const TRAILING_SPAN_RE = /\s*#?\s*\d+(?:\s*[-–]\s*\d+)?$/;

function extractEvidencePrefixes(citations: CitationItem[]): {
  titles: Set<string>;
  prefixes: Set<string>;
} {
  const titles = new Set<string>();
  const prefixes = new Set<string>();
  for (const c of citations) {
    const title = (c.title ?? "").trim().toLowerCase();
    if (title) titles.add(title);
    const lbl = (c.label ?? "").trim();
    if (!lbl) continue;
    const loc = lbl.includes("|") ? lbl.slice(lbl.indexOf("|") + 1).trim() : lbl;
    const spanPart = loc.includes(",") ? loc.slice(loc.lastIndexOf(",") + 1).trim() : loc;
    const prefix = spanPart.replace(TRAILING_SPAN_RE, "").replace(/#$/, "").trim().toLowerCase();
    if (prefix) prefixes.add(prefix);
  }
  return { titles, prefixes };
}

function isCitationBracketCandidate(
  inner: string,
  authority: { titles: Set<string>; prefixes: Set<string> }
): boolean {
  if (inner.includes("|")) return true;
  const low = inner.toLowerCase();
  if (KNOWN_CITATION_EXTS.some((ext) => low.includes(ext))) return true;
  if (authority.titles.has(low)) return true;
  const spanMatch = inner.match(STRUCTURAL_SPAN_RE);
  if (spanMatch) {
    const prefix = spanMatch[1].replace(/#$/, "").trim().toLowerCase();
    return authority.prefixes.has(prefix);
  }
  return false;
}

function linkifyInlineCitations(markdown: string, citations: CitationItem[]): string {
  if (!citations.length || !markdown.includes("[")) return markdown;
  const authority = extractEvidencePrefixes(citations);
  const codeSegments = markdown.split(/(```[\s\S]*?```|`[^`\n]+`)/g);
  return codeSegments
    .map((seg, idx) => {
      if (idx % 2 === 1) return seg;
      return seg.replace(/\[([^\]\n]{3,160})\](?!\()/g, (full, rawInner: string) => {
        const clean = rawInner.trim();
        if (!isCitationBracketCandidate(clean, authority)) return full;
        const pipeIdx = clean.indexOf("|");
        const display = pipeIdx >= 0 ? clean.slice(pipeIdx + 1).trim() || clean : clean;
        return `[${display}](#cite-resolve:${encodeURIComponent(clean)})`;
      });
    })
    .join("");
}

function buildStarterPrompts(
  vaultFiles: VaultFileItem[]
): { title: string; subtitle: string; query: string }[] {
  const active = vaultFiles.filter((f) => !f.lifecycle_status || f.lifecycle_status === "active");
  if (active.length === 0) return [];

  const spreadsheets = active.filter(
    (f) => f.track === "track_a" || f.file_ext === ".xlsx" || f.file_ext === ".csv"
  );
  const documents = active.filter(
    (f) => f.track !== "track_a" && f.file_ext !== ".xlsx" && f.file_ext !== ".csv"
  );

  const prompts: { title: string; subtitle: string; query: string }[] = [];
  if (spreadsheets.length > 0) {
    const tab = spreadsheets[0];
    prompts.push({
      title: `Tra cứu bảng ${tab.title}`,
      subtitle: "Liệt kê các trang tính hoặc nội dung chính trong bảng",
      query: `Trong file ${tab.title}, liệt kê các trang tính chính và tóm tắt nội dung từng bảng.`,
    });
  }
  if (documents.length > 0) {
    const doc = documents[0];
    prompts.push({
      title: `Tóm tắt ${doc.title}`,
      subtitle: "Cơ quan ban hành, ngày hiệu lực và đối tượng áp dụng",
      query: `Tóm tắt nội dung chính, cơ quan ban hành và đối tượng áp dụng của tài liệu ${doc.title}.`,
    });
    if (doc.file_ext === ".pdf") {
      prompts.push({
        title: `Đếm danh mục trong ${doc.title}`,
        subtitle: "Quét toàn bộ tài liệu để thống kê phụ lục hoặc danh mục",
        query: `Trong phần phụ lục hoặc danh mục của ${doc.title} có bao nhiêu mục/mặt hàng?`,
      });
    }
  }
  if (spreadsheets.length > 0 && documents.length > 0) {
    prompts.push({
      title: "Đối chiếu đa nguồn",
      subtitle: `Kết hợp ${documents[0].title} và ${spreadsheets[0].title}`,
      query: `Tìm các nội dung liên quan giữa ${documents[0].title} và bảng ${spreadsheets[0].title}.`,
    });
  }
  return prompts.slice(0, 4);
}

function MarkdownContent({
  content,
  citations,
  onResolveCitation,
}: {
  content: string;
  citations: CitationItem[];
  onResolveCitation?: (label: string) => void;
}) {
  const rendered = citations.length > 0 ? linkifyInlineCitations(content, citations) : content;
  return (
    <div className="prose prose-sm dark:prose-invert max-w-none break-words text-[15px] leading-[1.68]">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          ...MARKDOWN_COMPONENTS,
          a: ({ href, children, ...props }) => {
            if (href && href.startsWith("#cite-resolve:") && onResolveCitation) {
              const rawLabel = decodeURIComponent(href.slice("#cite-resolve:".length));
              return (
                <button
                  type="button"
                  onClick={() => onResolveCitation(rawLabel)}
                  title={`Kiểm tra và mở nguồn: [${rawLabel}]`}
                  className="inline-flex items-center rounded border border-teal/35 bg-teal-tint/70 px-1.5 py-0 mx-0.5 text-xs font-medium text-teal-deep hover:bg-teal-tint hover:underline cursor-pointer align-baseline"
                >
                  {children}
                </button>
              );
            }
            return (
              <a href={href} target="_blank" rel="noreferrer" {...props}>
                {children}
              </a>
            );
          },
        }}
      >
        {rendered}
      </ReactMarkdown>
    </div>
  );
}

function SlashCommandIcon({ kind }: { kind: SlashCommandOption["icon"] }) {
  if (kind === "memory") return <Brain className="h-4 w-4 text-primary shrink-0" />;
  if (kind === "list") return <List className="h-4 w-4 text-teal shrink-0" />;
  if (kind === "forget") return <Trash2 className="h-4 w-4 text-warn shrink-0" />;
  return <RefreshCw className="h-4 w-4 text-primary shrink-0" />;
}

function VerificationBadge({ verification }: { verification: VerificationResult }) {
  const display = getVerificationDisplay(verification);

  if (display.kind === "verifying") {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted/60 px-2.5 py-0.5 text-xs text-muted-foreground"
        title={display.tooltip}
      >
        <span className="h-1.5 w-1.5 rounded-full bg-teal animate-pulse" />
        {display.label}
      </span>
    );
  }
  if (display.kind === "verified") {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full border border-fern/30 bg-fern-tint px-2.5 py-0.5 text-xs font-medium text-fern-deep"
        title={display.tooltip}
      >
        <ShieldCheck className="h-3.5 w-3.5" />
        {display.label}
      </span>
    );
  }
  if (display.kind === "error") {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full border border-destructive/35 bg-destructive-tint px-2.5 py-0.5 text-xs font-medium text-destructive"
        title={display.tooltip}
      >
        <ShieldAlert className="h-3.5 w-3.5" />
        {display.label}
      </span>
    );
  }
  if (display.kind === "partial" || display.kind === "legacy_unverified_coverage") {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full border border-gold/40 bg-gold-tint px-2.5 py-0.5 text-xs font-medium text-gold-deep"
        title={display.tooltip}
        aria-label={
          display.coverageSummary
            ? `${display.label} (${display.coverageSummary})`
            : display.label
        }
      >
        <ShieldAlert className="h-3.5 w-3.5" />
        <span>{display.label}</span>
        {display.coverageSummary && (
          <span className="font-mono text-[11px] opacity-80">({display.coverageSummary})</span>
        )}
      </span>
    );
  }
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full border border-warn/35 bg-warn-tint px-2.5 py-0.5 text-xs font-medium text-warn-deep"
      title={display.tooltip}
    >
      <ShieldAlert className="h-3.5 w-3.5" />
      {display.label}
    </span>
  );
}

export function ChatWorkspace({
  session,
  messages,
  vaultFiles,
  selectedFiles,
  onClearScope,
  pinnedItems = [],
  pinnedScopeMode = "pinned_plus_retrieve",
  onChangePinnedScopeMode,
  onRemovePinnedItem,
  onClearPinnedItems,
  onPreviewPinnedCitation,
  onSwitchToSearchMode,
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
  interruptedTurn,
  onRetryInterrupted,
  onDismissInterrupted,
  unresolvedAttemptsIncompleteError,
  isReloadingUnresolvedAttempts = false,
  onReloadUnresolvedAttempts,
  onSelectCitation,
  onResolveCitation,
  selectedChunkId,
  selectedCitationRef,
  onToggleSidebar,
  desktopSidebarOpen,
  onToggleDesktopSidebar,
  onOpenQuickSwitcher,
}: ChatWorkspaceProps) {
  const [draft, setDraft] = useState("");
  const [forcedSlashMenu, setForcedSlashMenu] = useState(false);
  const [dismissedSlashDraft, setDismissedSlashDraft] = useState<string | null>(null);
  const [selectedSlashIdx, setSelectedSlashIdx] = useState(0);
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const [copiedMsgId, setCopiedMsgId] = useState<string | null>(null);
  const [expandedCitations, setExpandedCitations] = useState<Record<string, boolean>>({});

  const starterPrompts =
    pinnedItems.length > 0
      ? buildPinnedStarterPrompts(pinnedItems)
      : buildStarterPrompts(vaultFiles);

  const handleCopyAnswer = async (msgId: string, content: string) => {
    try {
      await navigator.clipboard.writeText(content);
      setCopiedMsgId(msgId);
      toast.success("Đã sao chép câu trả lời");
      window.setTimeout(() => {
        setCopiedMsgId((cur) => (cur === msgId ? null : cur));
      }, 1800);
    } catch {
      toast.error("Không thể sao chép tự động");
    }
  };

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
            className="md:hidden h-11 w-11 shrink-0"
            onClick={onToggleSidebar}
            aria-label="Mở thanh kho tài liệu"
          >
            <Menu className="h-5 w-5" />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            className={desktopSidebarOpen ? "hidden" : "hidden md:inline-flex h-8 w-8 shrink-0"}
            onClick={onToggleDesktopSidebar}
            title="Mở rộng thanh bên"
            aria-label="Mở rộng thanh bên"
          >
            <PanelLeftOpen className="h-4 w-4" />
          </Button>
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold text-foreground">
              {session?.title ?? "MyRAG — Trợ lý tra cứu tài liệu"}
            </h1>
            <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
              <span>Phạm vi:</span>
              {selectedFiles.length === 0 ? (
                <Badge variant="secondary" className="text-xs font-normal">
                  Tất cả tài liệu
                </Badge>
              ) : (
                <>
                  {selectedFiles.slice(0, 2).map((f) => (
                    <Badge
                      key={f.id}
                      variant="secondary"
                      className="text-xs font-normal max-w-[180px]"
                      title={f.title}
                    >
                      <span className="truncate">{f.title}</span>
                    </Badge>
                  ))}
                  {selectedFiles.length > 2 && (
                    <Badge variant="secondary" className="text-xs font-normal">
                      +{selectedFiles.length - 2} tệp khác
                    </Badge>
                  )}
                  <button
                    type="button"
                    onClick={onClearScope}
                    className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-xs text-muted-foreground hover:bg-accent hover:text-foreground"
                    title="Quay lại tìm trên tất cả tài liệu"
                  >
                    <X className="h-3 w-3" /> Bỏ lọc
                  </button>
                </>
              )}
            </div>
          </div>
        </div>

        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={onOpenQuickSwitcher}
          className="hidden sm:inline-flex h-8 gap-2 px-2.5 text-xs text-muted-foreground hover:text-foreground shrink-0"
          aria-label="Tìm nhanh (Ctrl+K)"
        >
          <Search className="h-3.5 w-3.5" />
          <span>Tìm nhanh</span>
          <kbd className="rounded border border-border bg-background px-1.5 py-0.5 font-mono text-[10px]">
            Ctrl K
          </kbd>
        </Button>
      </header>

      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto px-4 py-6 space-y-6"
      >
        {messages.length === 0 && !pendingUserQuery && !isStreaming && (
          <div className="mx-auto max-w-2xl space-y-4 mt-6">
            <div className="rounded-lg border border-border bg-card p-6 text-center space-y-2.5">
              <Sparkles className="mx-auto h-6 w-6 text-primary" />
              <h2 className="font-display text-base font-semibold text-foreground">
                Hỏi đáp trực tiếp trên tài liệu của bạn
              </h2>
              <p className="text-sm text-muted-foreground leading-relaxed">
                Đặt câu hỏi về văn bản, PDF scan hoặc bảng tính Excel trên máy. Mọi câu trả lời
                đều kèm trích dẫn nguồn và trang/dòng gốc để bạn đối chiếu ngay.
              </p>
            </div>

            {starterPrompts.length > 0 && (
              <div
                className={cn(
                  "grid grid-cols-1 gap-2.5",
                  pinnedItems.length > 0 ? "sm:grid-cols-3" : "sm:grid-cols-2"
                )}
              >
                {starterPrompts.map((item) => (
                  <button
                    key={item.title}
                    type="button"
                    onClick={() => onSendMessage(item.query)}
                    className="group rounded-lg border border-border bg-card p-3.5 text-left transition-colors hover:bg-accent/60 hover:border-fern/40 cursor-pointer"
                  >
                    <div className="text-xs font-semibold text-foreground truncate">
                      {item.title}
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground line-clamp-2">
                      {item.subtitle}
                    </p>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {messages.map((m, msgIdx) => {
          const isLastAssistant =
            m.role === "assistant" && msgIdx === messages.length - 1;
          const prevUserMsg =
            msgIdx > 0 && messages[msgIdx - 1]?.role === "user"
              ? messages[msgIdx - 1]
              : null;
          const isCitExpanded = Boolean(expandedCitations[m.id]);
          const allCits = m.citations ?? [];
          const visibleCits = isCitExpanded ? allCits : allCits.slice(0, 5);
          const hiddenCitCount = Math.max(0, allCits.length - visibleCits.length);

          return (
            <div
              key={m.id}
              className={cn(
                "mx-auto max-w-3xl flex flex-col gap-2.5",
                m.role === "user"
                  ? "items-end"
                  : "items-start border-b border-border/50 pb-5 last:border-b-0"
              )}
            >
              {m.role === "user" ? (
                <div className="flex flex-col items-end gap-1.5 max-w-[85%]">
                  <div className="rounded-lg bg-primary px-4 py-2.5 text-[15px] leading-relaxed text-primary-foreground">
                    <p className="whitespace-pre-wrap">{m.content}</p>
                  </div>
                  {(() => {
                    const badges = extractPinnedBadgesFromMessage(m);
                    if (badges.length === 0) return null;
                    return (
                      <div
                        data-testid="user-message-pinned-badges"
                        className="flex flex-wrap justify-end gap-1"
                      >
                        {badges.map((b) => (
                          <span
                            key={b.key}
                            className="inline-flex items-center gap-1 rounded-[4px] border border-border bg-card px-2 py-0.5 text-[11px] text-muted-foreground max-w-[240px]"
                            title={
                              b.locationLabel ? `${b.title} · ${b.locationLabel}` : b.title
                            }
                          >
                            <Paperclip className="h-3 w-3 text-primary shrink-0" />
                            <span className="truncate font-medium text-foreground">{b.title}</span>
                            {b.locationLabel && (
                              <span className="shrink-0 font-mono text-[10px]">
                                · {b.locationLabel}
                              </span>
                            )}
                          </span>
                        ))}
                      </div>
                    );
                  })()}
                </div>
              ) : (
                <>
                  <div className="w-full text-[15px] leading-[1.68] text-foreground">
                    <MarkdownContent
                      content={m.content}
                      citations={allCits}
                      onResolveCitation={(label) => onResolveCitation(allCits, label, m.id)}
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-2 pt-0.5 w-full">
                    {m.metadata?.verification && (
                      <VerificationBadge verification={m.metadata.verification} />
                    )}

                    {visibleCits.map((c, idx) => {
                      const loc = formatCitationLocation(c);
                      const isActiveCit =
                        selectedCitationRef && selectedCitationRef.messageId
                          ? selectedCitationRef.messageId === m.id &&
                            selectedCitationRef.sourceIndex === idx
                          : selectedChunkId === c.chunk_id;
                      return (
                        <button
                          key={`${m.id}-${c.chunk_id}-${idx}`}
                          type="button"
                          onClick={() => onSelectCitation(allCits, idx, m.id)}
                          title={c.label}
                          className={cn(
                            "inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs transition-colors",
                            isActiveCit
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
                          <span className="truncate max-w-[145px]">{c.title}</span>
                          {loc && loc !== c.title && (
                            <span className="shrink-0 font-medium text-foreground/90">
                              · {loc}
                            </span>
                          )}
                        </button>
                      );
                    })}

                    {allCits.length > 5 && (
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedCitations((prev) => ({
                            ...prev,
                            [m.id]: !prev[m.id],
                          }))
                        }
                        className="inline-flex items-center rounded-md border border-border bg-muted/40 px-2.5 py-1 text-xs text-muted-foreground hover:bg-accent hover:text-foreground"
                      >
                        {isCitExpanded ? "Thu gọn" : `Xem thêm ${hiddenCitCount} nguồn`}
                      </button>
                    )}

                    <div className="ml-auto flex items-center gap-1">
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="h-7 px-2 text-xs gap-1 text-muted-foreground hover:text-foreground"
                        onClick={() => void handleCopyAnswer(m.id, m.content)}
                        title="Sao chép câu trả lời"
                      >
                        {copiedMsgId === m.id ? (
                          <>
                            <Check className="h-3.5 w-3.5 text-primary" /> Đã chép
                          </>
                        ) : (
                          <>
                            <Copy className="h-3.5 w-3.5" /> Sao chép
                          </>
                        )}
                      </Button>
                      {isLastAssistant && prevUserMsg && !isStreaming && (
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          className="h-7 px-2 text-xs gap-1 text-muted-foreground hover:text-foreground"
                          onClick={() => onSendMessage(prevUserMsg.content)}
                          title="Gửi lại câu hỏi này (tạo request mới và có thể phát sinh phí)"
                        >
                          <RotateCw className="h-3.5 w-3.5" /> Hỏi lại
                        </Button>
                      )}
                    </div>
                  </div>
                </>
              )}
            </div>
          );
        })}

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

        {!isStreaming && interruptedTurn && (() => {
          const copy = getInterruptedTurnCopy(interruptedTurn);
          return (
            <div
              role="alert"
              data-testid="interrupted-turn-card"
              data-interrupted-reason={interruptedTurn.reasonKind}
              className="mx-auto max-w-3xl rounded-lg border border-warn/45 bg-warn-tint p-3.5 text-xs space-y-2.5"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-start gap-2 min-w-0">
                  <AlertTriangle className="h-4 w-4 text-warn shrink-0 mt-0.5" />
                  <div className="space-y-1 min-w-0">
                    <div className="font-semibold text-sm text-foreground">{copy.title}</div>
                    <p className="text-muted-foreground leading-snug">{interruptedTurn.detail}</p>
                    {interruptedTurn.reasonKind === "unresolved_attempt" && (
                      <p
                        data-testid="interrupted-attempt-query"
                        className="text-xs text-foreground/90 font-medium break-words line-clamp-2 pt-0.5"
                      >
                        Câu hỏi: &ldquo;{interruptedTurn.query}&rdquo;
                      </p>
                    )}
                  </div>
                </div>
                {onDismissInterrupted && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="h-7 w-7 shrink-0 text-muted-foreground hover:text-foreground"
                    onClick={() => onDismissInterrupted(interruptedTurn.dismissKey)}
                    aria-label="Đóng thông báo gián đoạn"
                  >
                    <X className="h-3.5 w-3.5" />
                  </Button>
                )}
              </div>

              {interruptedTurn.partialText.trim() && (
                <div
                  data-testid="interrupted-partial-text"
                  className="rounded-md border border-border bg-background/90 p-2.5 space-y-1"
                >
                  <div className="text-[11px] font-medium text-muted-foreground">
                    Nội dung nhận được trước khi gián đoạn (chưa hoàn tất):
                  </div>
                  <p className="text-xs text-foreground whitespace-pre-wrap break-words line-clamp-6">
                    {interruptedTurn.partialText}
                  </p>
                </div>
              )}

              <p
                data-testid="interrupted-cost-notice"
                className="text-xs text-warn-deep leading-snug font-medium"
              >
                {copy.costNotice}
              </p>

              <div className="flex flex-wrap items-center gap-2 pt-0.5">
                <Button
                  type="button"
                  size="sm"
                  className="h-8 gap-1.5 text-xs"
                  disabled={isStreaming}
                  onClick={() =>
                    (onRetryInterrupted ?? onSendMessage)(interruptedTurn.query)
                  }
                >
                  <RotateCw className="h-3.5 w-3.5" />
                  Thử lại thủ công
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-8 text-xs bg-card"
                  disabled={isStreaming}
                  onClick={() => {
                    setDraft(interruptedTurn.query);
                    textareaRef.current?.focus();
                  }}
                >
                  Đưa vào ô nhập
                </Button>
                {onDismissInterrupted && (
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    className="h-8 text-xs"
                    onClick={() => onDismissInterrupted(interruptedTurn.dismissKey)}
                  >
                    Bỏ qua
                  </Button>
                )}
              </div>
            </div>
          );
        })()}

        {!isStreaming && unresolvedAttemptsIncompleteError && (
          <div
            role="status"
            data-testid="unresolved-attempts-incomplete-banner"
            className="mx-auto max-w-3xl rounded-lg border border-warn/45 bg-warn-tint/70 p-3 text-xs flex flex-wrap items-center justify-between gap-2"
          >
            <div className="flex items-start gap-2 min-w-0">
              <AlertTriangle className="h-4 w-4 text-warn shrink-0 mt-0.5" />
              <div className="space-y-0.5 min-w-0">
                <div className="font-medium text-foreground">
                  Chưa thể tải đầy đủ danh sách lượt xử lý chưa hoàn tất
                </div>
                <p className="text-muted-foreground leading-snug">
                  Danh sách hiện tại có thể chưa đầy đủ và vẫn có thể còn lượt cũ hơn chưa được kiểm tra ({unresolvedAttemptsIncompleteError}).
                </p>
              </div>
            </div>
            {onReloadUnresolvedAttempts && (
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="h-7 text-xs bg-card shrink-0"
                disabled={isReloadingUnresolvedAttempts}
                onClick={onReloadUnresolvedAttempts}
              >
                <RotateCw
                  className={cn("h-3 w-3 mr-1", isReloadingUnresolvedAttempts && "animate-spin")}
                />
                {isReloadingUnresolvedAttempts ? "Đang kiểm tra…" : "Kiểm tra lại"}
              </Button>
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
          {pinnedItems.length > 0 &&
            onChangePinnedScopeMode &&
            onRemovePinnedItem &&
            onPreviewPinnedCitation && (
              <PinnedEvidenceTray
                items={pinnedItems}
                scopeMode={pinnedScopeMode}
                onChangeScopeMode={onChangePinnedScopeMode}
                onRemoveItem={onRemovePinnedItem}
                onClearAll={onClearPinnedItems}
                onPreviewCitation={onPreviewPinnedCitation}
              />
            )}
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
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground px-1">
            <div className="flex flex-wrap items-center gap-2">
              {onSwitchToSearchMode && (
                <ModeSwitchPills
                  mode="chat"
                  onChangeMode={(next) => {
                    if (next === "search") onSwitchToSearchMode();
                  }}
                  compact
                />
              )}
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
            </div>
            <span>Luôn đối chiếu theo tài liệu gốc</span>
          </div>
        </div>
      </div>
    </main>
  );
}
