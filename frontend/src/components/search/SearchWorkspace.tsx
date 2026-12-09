"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowDown,
  Loader2,
  Menu,
  RefreshCw,
  Search,
  Sparkles,
  X,
} from "@/components/icons/Icons8";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type {
  ChatSession,
  LocalSearchHit,
  VaultFileItem,
  VaultSearchResponse,
} from "@/lib/api";
import {
  buildAvailableFileFormatOptions,
  formatFriendlySearchDuration,
  getPinnedEvidenceKey,
  hitMatchesFormatFilter,
  MAX_PINNED_EVIDENCE,
  searchHitToPinnedEvidence,
  type PinnedEvidenceItem,
  type SavedLocalSearchTurn,
} from "@/lib/localSearch";
import { cn } from "@/lib/utils";
import { ModeSwitchPills } from "./ModeSwitchPills";
import { ScopeSummaryBadges } from "./ScopeSummaryBadges";
import { SearchResultCard } from "./SearchResultCard";
import { SearchSelectionBar } from "./SearchSelectionBar";

interface SearchWorkspaceProps {
  session: ChatSession | undefined;
  vaultFiles: VaultFileItem[];
  selectedFiles: { id: string; title: string }[];
  onClearFileScope: () => void;
  activeQuery: string;
  formatFilter: string;
  baseAllCounts?: { all: number; tabular: number; document: number } | null;
  onChangeFormatFilter: (formatId: string) => void;
  searchResult: VaultSearchResponse | null;
  savedTurns: SavedLocalSearchTurn[];
  selectedTurnId: string | null;
  onSelectSavedTurn: (turnId: string) => void;
  isSearching: boolean;
  searchError: string | null;
  onExecuteSearch: (query: string, formatIdOverride?: string) => void;
  onRefreshSearch?: () => void;
  onResetFiltersAndSearch: () => void;
  onFallbackAskAi: (query: string) => void;
  onSwitchToChatMode: () => void;
  activePreviewHitId: string | null;
  onOpenSource: (hit: LocalSearchHit) => void;
  onAskAiSingle: (hit: LocalSearchHit) => void;
  onAskAiMultiple: (items: PinnedEvidenceItem[]) => void;
  onToggleSidebar: () => void;
  onOpenQuickSwitcher: () => void;
}

export function SearchWorkspace({
  session,
  vaultFiles,
  selectedFiles,
  onClearFileScope,
  activeQuery,
  formatFilter,
  baseAllCounts = null,
  onChangeFormatFilter,
  searchResult,
  savedTurns,
  selectedTurnId,
  onSelectSavedTurn,
  isSearching,
  searchError,
  onExecuteSearch,
  onRefreshSearch,
  onResetFiltersAndSearch,
  onFallbackAskAi,
  onSwitchToChatMode,
  activePreviewHitId,
  onOpenSource,
  onAskAiSingle,
  onAskAiMultiple,
  onToggleSidebar,
  onOpenQuickSwitcher,
}: SearchWorkspaceProps) {
  const [draftState, setDraftState] = useState<{ base: string; value: string }>({
    base: activeQuery,
    value: activeQuery,
  });
  const draftQuery = draftState.base === activeQuery ? draftState.value : activeQuery;
  const setDraftQuery = (val: string) => setDraftState({ base: activeQuery, value: val });
  const [selectedMap, setSelectedMap] = useState<Record<string, PinnedEvidenceItem>>({});
  const inputRef = useRef<HTMLInputElement | null>(null);
  const resultsContainerRef = useRef<HTMLDivElement | null>(null);
  const resultsEndRef = useRef<HTMLDivElement | null>(null);
  const [showScrollBottom, setShowScrollBottom] = useState(false);

  const hits = useMemo(() => searchResult?.results ?? [], [searchResult]);
  const counts = searchResult?.counts ?? {
    all: hits.length,
    tabular: hits.filter((h) => h.kind === "tabular").length,
    document: hits.filter((h) => h.kind === "document").length,
  };

  const formatOptions = useMemo(
    () => buildAvailableFileFormatOptions(vaultFiles),
    [vaultFiles]
  );
  const activeFormatId = formatOptions.some((o) => o.id === formatFilter)
    ? formatFilter
    : "all";
  const activeFormatOption = formatOptions.find((o) => o.id === activeFormatId) ?? formatOptions[0];

  const displayedHits = useMemo(() => {
    if (activeFormatId === "all") return hits;
    return hits.filter((h) => hitMatchesFormatFilter(h, activeFormatId));
  }, [hits, activeFormatId]);

  const activeHitIdx = activePreviewHitId
    ? displayedHits.findIndex((h) => h.hit_id === activePreviewHitId)
    : -1;

  const singleDocFormat =
    formatOptions.filter((o) => o.id !== "all" && o.sourceKind === "document").length === 1;
  const singleTabFormat =
    formatOptions.filter((o) => o.id !== "all" && o.sourceKind === "tabular").length === 1;

  const totalForActiveKind =
    activeFormatId === "all"
      ? counts.all
      : activeFormatOption?.sourceKind === "tabular"
        ? singleTabFormat
          ? counts.tabular
          : Math.max(displayedHits.length, searchResult ? counts.tabular : 0)
        : singleDocFormat
          ? counts.document
          : Math.max(displayedHits.length, searchResult ? counts.document : 0);

  const selectedItems = useMemo(() => Object.values(selectedMap), [selectedMap]);
  const selectedCount = selectedItems.length;
  const selectionAtCap = selectedCount >= MAX_PINNED_EVIDENCE;

  const toggleHitSelection = (hit: LocalSearchHit) => {
    const pinned = searchHitToPinnedEvidence(hit);
    setSelectedMap((prev) => {
      if (prev[pinned.key]) {
        const next = { ...prev };
        delete next[pinned.key];
        return next;
      }
      if (Object.keys(prev).length >= MAX_PINNED_EVIDENCE) {
        return prev;
      }
      return { ...prev, [pinned.key]: pinned };
    });
  };

  useEffect(() => {
    const container = resultsContainerRef.current;
    if (!container) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        target.closest('input, select, textarea, [contenteditable="true"]')
      ) {
        return;
      }
      if (displayedHits.length === 0) return;

      if (e.key === "ArrowDown") {
        e.preventDefault();
        const nextIdx =
          activeHitIdx < 0 ? 0 : Math.min(displayedHits.length - 1, activeHitIdx + 1);
        const hit = displayedHits[nextIdx];
        if (hit) onOpenSource(hit);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        const nextIdx = activeHitIdx <= 0 ? 0 : activeHitIdx - 1;
        const hit = displayedHits[nextIdx];
        if (hit) onOpenSource(hit);
      } else if (e.key === " " && activeHitIdx >= 0) {
        if (
          target &&
          target.closest('button, a, [role="checkbox"], [role="button"]')
        ) {
          return;
        }
        const hit = displayedHits[activeHitIdx];
        if (hit) {
          e.preventDefault();
          toggleHitSelection(hit);
        }
      }
    };

    container.addEventListener("keydown", handleKeyDown);
    return () => container.removeEventListener("keydown", handleKeyDown);
  }, [displayedHits, activeHitIdx, onOpenSource]);

  const submitDraft = () => {
    const clean = draftQuery.trim();
    if (!clean || isSearching) return;
    onExecuteSearch(clean, activeFormatId);
  };

  const hasFilters = selectedFiles.length > 0 || activeFormatId !== "all";

  const handleResultsScroll = useCallback(() => {
    const el = resultsContainerRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    setShowScrollBottom(distance >= 120);
  }, []);

  useEffect(() => {
    handleResultsScroll();
  }, [displayedHits.length, isSearching, selectedTurnId, handleResultsScroll]);

  const scrollToBottom = () => {
    setShowScrollBottom(false);
    resultsEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  return (
    <main className="relative flex flex-1 flex-col min-w-0 bg-background">
      {/* Header */}
      <header className="flex items-center justify-between gap-3 border-b border-border px-4 py-3 bg-card/60 shrink-0">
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
          <div className="min-w-0">
            <div className="flex items-center gap-2 min-w-0">
              <Search className="h-4 w-4 text-primary shrink-0" />
              <h1 className="truncate text-sm font-semibold text-foreground">
                {session?.title ?? (activeQuery || "Tra cứu tài liệu")}
              </h1>
            </div>
            <div className="mt-0.5">
              <ScopeSummaryBadges
                selectedFiles={selectedFiles}
                onClearScope={onClearFileScope}
              />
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

      {/* Filter Tabs + Summary Bar */}
      <div className="border-b border-border bg-card/40 px-4 py-2 shrink-0">
        <div className="mx-auto max-w-3xl space-y-2">
          {savedTurns.length > 1 && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <span className="text-muted-foreground shrink-0">Lượt tra cứu:</span>
              {savedTurns.map((turn) => (
                <button
                  key={turn.id}
                  type="button"
                  onClick={() => onSelectSavedTurn(turn.id)}
                  className={cn(
                    "rounded-[4px] border px-2 py-0.5 text-xs max-w-[180px] truncate transition-colors duration-[120ms] cursor-pointer",
                    selectedTurnId === turn.id
                      ? "border-primary/45 bg-fern-tint text-fern-deep font-medium"
                      : "border-border bg-card text-muted-foreground hover:text-foreground"
                  )}
                  title={turn.query}
                >
                  {turn.query}
                </button>
              ))}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {formatOptions.map((opt) => {
                const tabCounts = baseAllCounts ?? counts;
                const hasAllCounts = Boolean(baseAllCounts) || activeFormatId === "all";
                let countBadge: number | null = null;
                if (searchResult) {
                  if (opt.id === "all" && hasAllCounts) {
                    countBadge = tabCounts.all;
                  } else if (hasAllCounts) {
                    if (opt.sourceKind === "tabular" && singleTabFormat) {
                      countBadge = tabCounts.tabular;
                    } else if (opt.sourceKind === "document" && singleDocFormat) {
                      countBadge = tabCounts.document;
                    } else if (opt.id === activeFormatId) {
                      countBadge = displayedHits.length;
                    }
                  } else if (opt.id === activeFormatId) {
                    countBadge =
                      (opt.sourceKind === "tabular" && singleTabFormat) ||
                      (opt.sourceKind === "document" && singleDocFormat)
                        ? totalForActiveKind
                        : displayedHits.length;
                  }
                }
                const labelText =
                  countBadge !== null ? `${opt.label} (${countBadge})` : opt.label;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    data-testid={`search-filter-${opt.id}`}
                    onClick={() => onChangeFormatFilter(opt.id)}
                    className={cn(
                      "min-h-[36px] sm:min-h-0 sm:h-7 rounded-[5px] border px-2.5 text-xs transition-colors duration-[120ms] cursor-pointer",
                      activeFormatId === opt.id
                        ? "border-primary/45 bg-fern-tint text-fern-deep font-medium"
                        : "border-border bg-card text-muted-foreground hover:text-foreground hover:bg-muted/50"
                    )}
                  >
                    {labelText}
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-2 text-xs text-muted-foreground">
              {isSearching ? (
                <span className="inline-flex items-center gap-1.5">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
                  <span>Đang tìm trong kho…</span>
                </span>
              ) : searchResult ? (
                <span>
                  {totalForActiveKind > displayedHits.length ? (
                    <>
                      Hiển thị{" "}
                      <strong className="font-semibold text-foreground">
                        {displayedHits.length}
                      </strong>{" "}
                      /{" "}
                      <strong className="font-semibold text-foreground">
                        {totalForActiveKind}
                      </strong>{" "}
                      vị trí khớp · {formatFriendlySearchDuration(searchResult.elapsed_ms)}
                    </>
                  ) : (
                    <>
                      Tìm thấy{" "}
                      <strong className="font-semibold text-foreground">
                        {displayedHits.length}
                      </strong>{" "}
                      vị trí khớp · {formatFriendlySearchDuration(searchResult.elapsed_ms)}
                    </>
                  )}
                </span>
              ) : null}

              {activeQuery && !isSearching && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() =>
                    onRefreshSearch ? onRefreshSearch() : onExecuteSearch(activeQuery, activeFormatId)
                  }
                  className="h-7 px-2 text-xs gap-1 text-muted-foreground hover:text-foreground"
                  title="Tìm lại theo trạng thái kho mới nhất"
                >
                  <RefreshCw className="h-3 w-3" />
                  <span className="hidden sm:inline">Tìm lại</span>
                </Button>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Results Area */}
      <div
        ref={resultsContainerRef}
        onScroll={handleResultsScroll}
        tabIndex={0}
        aria-label="Danh sách kết quả tra cứu"
        className="flex-1 overflow-y-auto px-4 py-4 space-y-3 focus:outline-none"
      >
        <div className="mx-auto max-w-3xl space-y-3">
          {searchError && (
            <div
              role="alert"
              className="rounded-[5px] border border-destructive/45 bg-destructive-tint p-3.5 text-xs text-danger-deep flex items-start gap-2"
            >
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
              <div className="space-y-1">
                <div className="font-semibold">Không thể thực hiện tra cứu</div>
                <p>{searchError}</p>
              </div>
            </div>
          )}

          {!isSearching && !searchError && vaultFiles.length === 0 && (
            <div className="rounded-[5px] border border-dashed border-border bg-card p-6 text-center space-y-2">
              <p className="text-sm font-medium text-foreground">Kho tài liệu hiện đang trống</p>
              <p className="text-xs text-muted-foreground">
                Hãy đặt tài liệu vào thư mục kho rồi bấm <strong>Cập nhật</strong> ở thanh bên trái.
              </p>
            </div>
          )}

          {!isSearching &&
            !searchError &&
            vaultFiles.length > 0 &&
            searchResult &&
            displayedHits.length === 0 && (
              <div
                data-testid="search-empty-state"
                className="rounded-[5px] border border-border bg-card p-6 text-center space-y-3"
              >
                <Search className="mx-auto h-6 w-6 text-muted-foreground" />
                <div className="space-y-1">
                  <h2 className="text-sm font-semibold text-foreground">
                    Không tìm thấy vị trí khớp với &ldquo;{searchResult.query}&rdquo;
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    Thử rút gọn từ khóa, kiểm tra lại mã hiệu hoặc chuyển sang nhờ AI tìm theo ngữ nghĩa.
                  </p>
                </div>
                <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
                  {hasFilters && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={onResetFiltersAndSearch}
                      className="min-h-[44px] sm:min-h-0 sm:h-8 px-3 text-xs"
                    >
                      Bỏ lọc phạm vi
                    </Button>
                  )}
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => onFallbackAskAi(searchResult.query)}
                    className="min-h-[44px] sm:min-h-0 sm:h-8 px-3.5 text-xs gap-1.5"
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    <span>Chuyển sang hỏi AI theo ý nghĩa</span>
                  </Button>
                </div>
              </div>
            )}

          {displayedHits.map((hit, idx) => {
            const key = getPinnedEvidenceKey(
              hit.kind === "tabular"
                ? {
                    kind: "tabular",
                    file_id: hit.file_id,
                    sheet_name: hit.sheet_name ?? null,
                    row_index: hit.row_index ?? null,
                  }
                : {
                    kind: "document",
                    file_id: hit.file_id,
                    chunk_id: hit.chunk_id ?? null,
                  }
            );
            return (
              <SearchResultCard
                key={`${hit.hit_id}-${idx}`}
                hit={hit}
                isSelectedForAi={Boolean(selectedMap[key])}
                isActivePreview={activeHitIdx === idx}
                isKeyboardFocused={activeHitIdx === idx}
                selectionDisabled={selectionAtCap}
                onToggleSelect={toggleHitSelection}
                onOpenSource={onOpenSource}
                onAskAiSingle={onAskAiSingle}
              />
            );
          })}
        </div>

        <SearchSelectionBar
          selectedCount={selectedCount}
          onAskAiSelected={() => {
            if (selectedItems.length > 0) {
              onAskAiMultiple(selectedItems);
            }
          }}
          onClearSelection={() => setSelectedMap({})}
        />
        <div ref={resultsEndRef} />
      </div>

      {showScrollBottom && (
        <div className="pointer-events-none absolute bottom-28 right-6 z-20">
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={scrollToBottom}
            className="pointer-events-auto h-9 gap-1.5 rounded-full bg-card shadow-[var(--shadow-pop)] text-xs"
            aria-label="Cuộn xuống cuối kết quả tra cứu"
          >
            <ArrowDown className="h-3.5 w-3.5" />
            Xuống cuối
          </Button>
        </div>
      )}

      {/* Docked Bottom Search Omnibox with Mode Switcher */}
      <div className="border-t border-border bg-card/40 p-3 shrink-0">
        <div className="mx-auto max-w-3xl space-y-2">
          <div className="flex items-center gap-2">
            <div className="relative flex-1 min-w-0">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                ref={inputRef}
                data-testid="active-search-input"
                value={draftQuery}
                onChange={(e) => setDraftQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    submitDraft();
                  }
                }}
                placeholder="Nhập mã số, số văn bản hoặc cụm từ cần tra cứu… (Enter để tìm)"
                aria-label="Từ khóa tra cứu"
                className="h-11 pl-9 pr-8 bg-background text-[15px]"
              />
              {draftQuery && (
                <button
                  type="button"
                  onClick={() => {
                    setDraftQuery("");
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
              data-testid="active-search-submit"
              onClick={submitDraft}
              disabled={!draftQuery.trim() || isSearching}
              className="h-11 px-4 shrink-0 gap-1.5"
            >
              <Search className="h-4 w-4" />
              <span>{isSearching ? "Đang tìm…" : "Tìm"}</span>
            </Button>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 px-0.5 text-xs text-muted-foreground">
            <div className="flex flex-wrap items-center gap-2">
              <ModeSwitchPills
                mode="search"
                onChangeMode={(next) => {
                  if (next === "chat") onSwitchToChatMode();
                }}
                compact
              />
            </div>
            <span className="hidden md:inline text-[11px]">
              ↑ ↓ xem trước · Space chọn nhiều · Esc đóng khung nguồn
            </span>
          </div>
        </div>
      </div>
    </main>
  );
}
