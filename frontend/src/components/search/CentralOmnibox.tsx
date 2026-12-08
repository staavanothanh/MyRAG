"use client";

import { useRef, useState } from "react";
import {
  Clock,
  Menu,
  PanelLeftOpen,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import type {
  CitationItem,
  PinnedScopeMode,
  SearchSourceKind,
  VaultFileItem,
} from "@/lib/api";
import {
  buildPinnedStarterPrompts,
  type PinnedEvidenceItem,
  type WorkspaceMode,
} from "@/lib/localSearch";
import { cn } from "@/lib/utils";
import { ModeSwitchPills } from "./ModeSwitchPills";
import { PinnedEvidenceTray } from "./PinnedEvidenceTray";

interface StarterPrompt {
  title: string;
  subtitle: string;
  query: string;
}

function buildVaultStarterPrompts(vaultFiles: VaultFileItem[]): StarterPrompt[] {
  const active = vaultFiles.filter((f) => !f.lifecycle_status || f.lifecycle_status === "active");
  if (active.length === 0) return [];

  const spreadsheets = active.filter(
    (f) => f.track === "track_a" || f.file_ext === ".xlsx" || f.file_ext === ".csv"
  );
  const documents = active.filter(
    (f) => f.track !== "track_a" && f.file_ext !== ".xlsx" && f.file_ext !== ".csv"
  );

  const prompts: StarterPrompt[] = [];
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

interface CentralOmniboxProps {
  mode: WorkspaceMode;
  onChangeMode: (mode: WorkspaceMode) => void;
  vaultFiles: VaultFileItem[];
  selectedFiles: { id: string; title: string }[];
  onClearScope: () => void;
  sourceKind: SearchSourceKind;
  onChangeSourceKind: (kind: SearchSourceKind) => void;
  recentSearches: string[];
  onClearRecentSearches: () => void;
  pinnedItems: PinnedEvidenceItem[];
  pinnedScopeMode: PinnedScopeMode;
  onChangePinnedScopeMode: (mode: PinnedScopeMode) => void;
  onRemovePinnedItem: (key: string) => void;
  onClearPinnedItems: () => void;
  onPreviewPinnedCitation: (citations: CitationItem[], index: number) => void;
  onSubmitChat: (query: string) => void;
  onSubmitSearch: (query: string, sourceKind?: SearchSourceKind) => void;
  isSearching?: boolean;
  isStreaming?: boolean;
  onToggleSidebar: () => void;
  desktopSidebarOpen: boolean;
  onToggleDesktopSidebar: () => void;
  onOpenQuickSwitcher: () => void;
}

const SOURCE_KIND_OPTIONS: Array<{ value: SearchSourceKind; label: string }> = [
  { value: "all", label: "Tất cả" },
  { value: "tabular", label: "Bảng tính" },
  { value: "document", label: "Văn bản" },
];

export function CentralOmnibox({
  mode,
  onChangeMode,
  vaultFiles,
  selectedFiles,
  onClearScope,
  sourceKind,
  onChangeSourceKind,
  recentSearches,
  onClearRecentSearches,
  pinnedItems,
  pinnedScopeMode,
  onChangePinnedScopeMode,
  onRemovePinnedItem,
  onClearPinnedItems,
  onPreviewPinnedCitation,
  onSubmitChat,
  onSubmitSearch,
  isSearching = false,
  isStreaming = false,
  onToggleSidebar,
  desktopSidebarOpen,
  onToggleDesktopSidebar,
  onOpenQuickSwitcher,
}: CentralOmniboxProps) {
  const [draft, setDraft] = useState("");
  const inputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const isSearchMode = mode === "search";
  const vaultEmpty = vaultFiles.length === 0;
  const starterPrompts =
    !isSearchMode && pinnedItems.length > 0
      ? buildPinnedStarterPrompts(pinnedItems)
      : buildVaultStarterPrompts(vaultFiles);

  const handleSubmit = () => {
    const clean = draft.trim();
    if (!clean) return;
    if (isSearchMode) {
      if (isSearching) return;
      onSubmitSearch(clean, sourceKind);
    } else {
      if (isStreaming) return;
      setDraft("");
      onSubmitChat(clean);
    }
  };

  return (
    <main className="relative flex flex-1 flex-col min-w-0 bg-background">
      {/* Compact top bar */}
      <header className="flex items-center justify-between gap-3 border-b border-border px-4 py-2.5 bg-card/60 shrink-0">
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
              {isSearchMode ? "Tra cứu tài liệu" : "MyRAG — Phiên mới"}
            </h1>
          </div>
        </div>

        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={onOpenQuickSwitcher}
          className="inline-flex h-9 sm:h-8 gap-2 px-2.5 text-xs text-muted-foreground hover:text-foreground shrink-0"
          aria-label="Tìm nhanh (Ctrl+K)"
        >
          <Search className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Tìm nhanh</span>
          <kbd className="hidden sm:inline rounded border border-border bg-background px-1.5 py-0.5 font-mono text-[10px]">
            Ctrl K
          </kbd>
        </Button>
      </header>

      {/* Gemini-Web-inspired centered workspace */}
      <div className="flex-1 overflow-y-auto px-4 py-8 flex flex-col items-center justify-center">
        <div className="w-full max-w-2xl space-y-4 my-auto">
          {/* Concise greeting & 1-line subtitle */}
          <div className="text-center space-y-1.5">
            <div className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
              {isSearchMode ? (
                <>
                  <ShieldCheck className="h-3.5 w-3.5 text-primary" />
                  <span>Chạy trên máy · 0% AI</span>
                </>
              ) : (
                <>
                  <Sparkles className="h-3.5 w-3.5 text-teal" />
                  <span>Hỏi đáp &amp; phân tích cùng AI</span>
                </>
              )}
            </div>
            <h2 className="font-display text-xl sm:text-2xl font-semibold tracking-tight text-foreground">
              {isSearchMode
                ? "Tìm nguyên văn & bảng tính trên máy"
                : pinnedItems.length > 0
                  ? "Hỏi AI từ các nguồn đã chọn"
                  : "Bạn muốn hỏi gì từ kho tài liệu?"}
            </h2>
            <p className="text-sm text-muted-foreground">
              {isSearchMode
                ? "Tìm nhanh trong tài liệu · Không dùng AI · Mở ngay trang PDF hoặc dòng Excel gốc."
                : "Mọi câu trả lời đều kèm trích dẫn nguồn và trang hoặc dòng gốc để đối chiếu."}
            </p>
          </div>

          {/* Pinned evidence tray when bridged to new chat */}
          {!isSearchMode && pinnedItems.length > 0 && (
            <PinnedEvidenceTray
              items={pinnedItems}
              scopeMode={pinnedScopeMode}
              onChangeScopeMode={onChangePinnedScopeMode}
              onRemoveItem={onRemovePinnedItem}
              onClearAll={onClearPinnedItems}
              onPreviewCitation={onPreviewPinnedCitation}
            />
          )}

          {/* Central Omnibox */}
          <div
            data-testid="central-omnibox"
            className={cn(
              "rounded-[6px] border bg-card p-3 space-y-2.5 transition-colors duration-[120ms]",
              isSearchMode
                ? "border-border focus-within:border-primary/60"
                : "border-border focus-within:border-teal/60"
            )}
          >
            {/* Scope + status line */}
            {(selectedFiles.length > 0 || isSearchMode) && (
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                  <span className="text-muted-foreground">Phạm vi:</span>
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
                          className="text-xs font-normal max-w-[160px]"
                          title={f.title}
                        >
                          <span className="truncate">{f.title}</span>
                        </Badge>
                      ))}
                      {selectedFiles.length > 2 && (
                        <Badge variant="secondary" className="text-xs font-normal">
                          +{selectedFiles.length - 2} tệp
                        </Badge>
                      )}
                      <button
                        type="button"
                        onClick={onClearScope}
                        className="inline-flex items-center gap-0.5 rounded-[4px] px-1.5 py-0.5 text-xs text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer"
                      >
                        <X className="h-3 w-3" /> Bỏ lọc
                      </button>
                    </>
                  )}
                </div>

                {isSearchMode && (
                  <span className="inline-flex items-center gap-1 rounded-[4px] border border-primary/30 bg-fern-tint px-2 py-0.5 text-[11px] font-medium text-fern-deep shrink-0">
                    Chạy trên máy · 0% AI
                  </span>
                )}
              </div>
            )}

            {/* Input + Action */}
            {isSearchMode ? (
              <div className="flex items-center gap-2">
                <div className="relative flex-1 min-w-0">
                  <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    ref={inputRef}
                    data-testid="omnibox-search-input"
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        handleSubmit();
                      }
                    }}
                    placeholder="Nhập mã số, số hiệu văn bản, tên hàng hoặc cụm từ…"
                    aria-label="Từ khóa tra cứu"
                    className="h-12 pl-9 pr-8 bg-background text-[15px]"
                    autoFocus
                  />
                  {draft && (
                    <button
                      type="button"
                      onClick={() => {
                        setDraft("");
                        inputRef.current?.focus();
                      }}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground cursor-pointer"
                      aria-label="Xóa từ khóa"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  )}
                </div>
                <Button
                  type="button"
                  data-testid="omnibox-search-submit"
                  onClick={handleSubmit}
                  disabled={!draft.trim() || isSearching}
                  className="h-12 px-5 shrink-0 gap-1.5"
                >
                  <Search className="h-4 w-4" />
                  <span>{isSearching ? "Đang tìm…" : "Tìm"}</span>
                </Button>
              </div>
            ) : (
              <div className="flex items-end gap-2">
                <Textarea
                  ref={textareaRef}
                  data-testid="omnibox-chat-input"
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      handleSubmit();
                    }
                  }}
                  placeholder={
                    pinnedItems.length > 0
                      ? "Đặt câu hỏi phân tích, tính toán hoặc đối chiếu từ các nguồn đã chọn…"
                      : "Đặt câu hỏi về văn bản, PDF scan hoặc bảng tính… (Enter để gửi)"
                  }
                  rows={2}
                  className="min-h-[56px] max-h-40 resize-none bg-background text-[15px]"
                  disabled={isStreaming}
                />
                <Button
                  type="button"
                  data-testid="omnibox-chat-submit"
                  onClick={handleSubmit}
                  disabled={!draft.trim() || isStreaming}
                  className="h-12 px-4 shrink-0"
                  aria-label="Gửi câu hỏi"
                  title="Gửi câu hỏi"
                >
                  <Send className="h-4 w-4" />
                </Button>
              </div>
            )}
          </div>

          {/* Two Mode Pills directly below Omnibox */}
          <div className="flex justify-center">
            <ModeSwitchPills
              mode={mode}
              onChangeMode={(next) => {
                onChangeMode(next);
                window.requestAnimationFrame(() => {
                  if (next === "search") {
                    inputRef.current?.focus();
                  } else {
                    textareaRef.current?.focus();
                  }
                });
              }}
            />
          </div>

          {/* Contextual secondary area */}
          {isSearchMode ? (
            <div className="space-y-3 pt-1">
              {/* Source kind filters */}
              <div className="flex flex-wrap items-center justify-center gap-1.5">
                {SOURCE_KIND_OPTIONS.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    data-testid={`omnibox-kind-${opt.value}`}
                    onClick={() => onChangeSourceKind(opt.value)}
                    className={cn(
                      "min-h-[36px] sm:min-h-0 sm:h-7 rounded-[5px] border px-3 text-xs transition-colors duration-[120ms] cursor-pointer",
                      sourceKind === opt.value
                        ? "border-primary/45 bg-fern-tint text-fern-deep font-medium"
                        : "border-border bg-card text-muted-foreground hover:text-foreground hover:bg-muted/50"
                    )}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>

              {/* Recent searches */}
              {recentSearches.length > 0 && (
                <div className="space-y-1.5 text-center">
                  <div className="flex items-center justify-center gap-2 text-xs text-muted-foreground">
                    <Clock className="h-3.5 w-3.5" />
                    <span>Tìm gần đây</span>
                    <button
                      type="button"
                      onClick={onClearRecentSearches}
                      className="inline-flex items-center gap-0.5 rounded-[4px] px-1.5 py-0.5 text-[11px] hover:bg-muted hover:text-foreground cursor-pointer"
                      title="Xóa lịch sử tìm kiếm trên máy"
                    >
                      <Trash2 className="h-3 w-3" />
                      <span>Xóa</span>
                    </button>
                  </div>
                  <div className="flex flex-wrap items-center justify-center gap-1.5">
                    {recentSearches.map((term) => (
                      <button
                        key={term}
                        type="button"
                        onClick={() => onSubmitSearch(term, sourceKind)}
                        className="min-h-[36px] sm:min-h-0 rounded-[4px] border border-border bg-card px-2.5 py-1 text-xs text-foreground hover:border-primary/45 hover:bg-fern-tint/40 transition-colors duration-[120ms] cursor-pointer max-w-[220px] truncate"
                      >
                        {term}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {vaultEmpty && (
                <div className="rounded-[5px] border border-dashed border-border bg-card p-3 text-center text-xs text-muted-foreground">
                  Kho tài liệu hiện đang trống. Hãy đặt tệp vào thư mục kho và bấm{" "}
                  <strong>Cập nhật</strong> ở thanh bên trước khi tra cứu.
                </div>
              )}
            </div>
          ) : (
            starterPrompts.length > 0 && (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 pt-1">
                {starterPrompts.map((item) => (
                  <button
                    key={item.title}
                    type="button"
                    onClick={() => onSubmitChat(item.query)}
                    className="rounded-[5px] border border-border bg-card p-3 text-left transition-colors duration-[120ms] hover:bg-accent/60 hover:border-teal/45 cursor-pointer"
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
            )
          )}
        </div>
      </div>
    </main>
  );
}
