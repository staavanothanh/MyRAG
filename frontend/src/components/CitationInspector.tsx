"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Columns2,
  ExternalLink,
  FileText,
  Info,
  Loader2,
  Maximize2,
  Minimize2,
  Sparkles,
  Table2,
  X,
  ZoomIn,
} from "@/components/icons/Icons8";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { CitationItem, TabularPreviewResponse } from "@/lib/api";
import {
  BEST_EFFORT_UNVERIFIED_EVALUATION,
  type CitationPreviewEvaluation,
} from "@/lib/citationSafety";
import { cn } from "@/lib/utils";
import { openRawVaultFile } from "./source-viewer/AuthenticatedPageImg";
import { SourceFullscreenModal } from "./source-viewer/SourceFullscreenModal";
import { SourcePane } from "./source-viewer/SourcePane";

interface CitationInspectorProps {
  citations: CitationItem[];
  activeIndex: number;
  onNavigate: (index: number) => void;
  fullContent?: string;
  pageImageUrl?: string | null;
  tabularPreview?: TabularPreviewResponse | null;
  previewEvaluation?: CitationPreviewEvaluation | null;
  ambiguityNotice?: string | null;
  isLocalSearchPreview?: boolean;
  onAskAiAboutCurrent?: (citation: CitationItem) => void;
  onClose: () => void;
}

export function CitationInspector({
  citations,
  activeIndex,
  onNavigate,
  fullContent,
  tabularPreview,
  previewEvaluation,
  ambiguityNotice,
  isLocalSearchPreview = false,
  onAskAiAboutCurrent,
  onClose,
}: CitationInspectorProps) {
  const [wideMode, setWideMode] = useState(false);
  const [fullscreenOpen, setFullscreenOpen] = useState(false);
  const [splitMode, setSplitMode] = useState(false);
  const [compareIndex, setCompareIndex] = useState<number>(1);
  const [verifyDetailOpen, setVerifyDetailOpen] = useState(false);

  const citation = citations[activeIndex] ?? null;

  const effectiveCompareIndex =
    citations.length > 1
      ? compareIndex === activeIndex || compareIndex < 0 || compareIndex >= citations.length
        ? activeIndex === 0
          ? 1
          : 0
        : compareIndex
      : 0;

  useEffect(() => {
    if (!citation) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !fullscreenOpen) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [citation, fullscreenOpen, onClose]);

  if (!citation) return null;

  const effectiveEval = previewEvaluation ?? BEST_EFFORT_UNVERIFIED_EVALUATION;
  const activeTabularPreview =
    effectiveEval.resolvedTabularPreview ?? tabularPreview ?? null;
  const activeContent =
    effectiveEval.resolvedContent ?? fullContent ?? citation.content ?? citation.excerpt ?? null;
  const hasMultiple = citations.length > 1;
  const isVaultVerified = Boolean(effectiveEval.isVaultVerified);
  const showCriticalBanner =
    effectiveEval.status === "auth_required" || effectiveEval.bannerKind === "error";

  const handleOpenRaw = async () => {
    try {
      await openRawVaultFile(citation.file_id, citation.title);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không thể mở tệp gốc.");
    }
  };

  const secondaryCitation = citations[effectiveCompareIndex] ?? citations[0] ?? null;

  return (
    <>
      <aside
        className={cn(
          "fixed inset-0 z-50 flex h-full w-full shrink-0 flex-col border-l border-border bg-card transition-all md:static md:z-auto",
          splitMode && hasMultiple
            ? "md:w-[760px] lg:w-[920px]"
            : wideMode
              ? "md:w-[640px] lg:w-[740px]"
              : "md:w-[440px] lg:w-[520px]"
        )}
      >
        {/* Header Workbench thống nhất */}
        <div className="border-b border-border bg-card px-3.5 py-2.5 space-y-1.5 shrink-0">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              {citation.source_type === "tabular" ? (
                <Table2 className="h-4 w-4 text-primary shrink-0" />
              ) : (
                <FileText className="h-4 w-4 text-primary shrink-0" />
              )}
              <span className="text-sm font-semibold truncate text-foreground">
                {citation.title}
              </span>
            </div>

            <div className="flex items-center gap-1 shrink-0">
              {hasMultiple && (
                <>
                  <Badge variant="secondary" className="font-mono text-[11px] mr-0.5">
                    {activeIndex + 1}/{citations.length}
                  </Badge>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    disabled={activeIndex <= 0}
                    onClick={() => onNavigate(activeIndex - 1)}
                    title="Nguồn trước"
                    aria-label="Nguồn trước"
                  >
                    <ChevronLeft className="h-4 w-4" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    disabled={activeIndex >= citations.length - 1}
                    onClick={() => onNavigate(activeIndex + 1)}
                    title="Nguồn tiếp theo"
                    aria-label="Nguồn tiếp theo"
                  >
                    <ChevronRight className="h-4 w-4" />
                  </Button>
                </>
              )}
              <Button
                variant="ghost"
                size="icon"
                className="h-8 w-8 hidden md:inline-flex"
                onClick={() => setWideMode((v) => !v)}
                title={wideMode ? "Thu hẹp khung" : "Mở rộng khung"}
                aria-label={wideMode ? "Thu hẹp khung" : "Mở rộng khung"}
              >
                {wideMode ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
              </Button>
              {hasMultiple && (
                <Button
                  variant={splitMode ? "secondary" : "ghost"}
                  size="icon"
                  className="h-8 w-8 hidden lg:inline-flex"
                  onClick={() => setSplitMode((v) => !v)}
                  title="Đối chiếu song song"
                  aria-label="Đối chiếu song song"
                >
                  <Columns2 className="h-4 w-4" />
                </Button>
              )}
              <Button
                variant="outline"
                size="sm"
                className="h-7 px-2 text-xs gap-1"
                onClick={() => setFullscreenOpen(true)}
                title="Xem toàn màn hình"
              >
                <ZoomIn className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Toàn màn hình</span>
              </Button>
              {citation.file_id && (
                <Button
                  variant="outline"
                  size="sm"
                  className="h-7 px-2 text-xs gap-1 border-clay/40 text-clay-deep hover:bg-clay-tint/50"
                  onClick={handleOpenRaw}
                  title="Mở hoặc tải tệp gốc"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">Mở tệp gốc</span>
                </Button>
              )}
              <Button
                variant="ghost"
                size="icon"
                className="h-8 w-8"
                onClick={onClose}
                aria-label="Đóng chi tiết nguồn"
              >
                <X className="h-4 w-4" />
              </Button>
            </div>
          </div>

          {/* Dòng phụ: vị trí neo + nút Hỏi AI / pill xác minh gọn */}
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <span className="text-muted-foreground truncate">
              {citation.label} · {citation.rel_path}
            </span>
            <div className="flex items-center gap-1.5 shrink-0">
              {onAskAiAboutCurrent && (
                <Button
                  type="button"
                  size="sm"
                  data-testid="inspector-ask-ai"
                  onClick={() => onAskAiAboutCurrent(citation)}
                  className="min-h-[36px] sm:min-h-0 sm:h-7 px-2.5 text-xs gap-1"
                >
                  <Sparkles className="h-3 w-3" />
                  <span>Hỏi AI về nguồn này</span>
                </Button>
              )}
              <button
                type="button"
                onClick={() => setVerifyDetailOpen((v) => !v)}
                data-testid="citation-verification-banner"
                data-preview-status={effectiveEval.status}
                className={cn(
                  "inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-medium border transition-colors cursor-pointer shrink-0",
                  effectiveEval.status === "verifying"
                    ? "border-border bg-muted/60 text-muted-foreground"
                    : showCriticalBanner
                      ? "border-destructive/40 bg-destructive/10 text-destructive"
                      : isVaultVerified
                        ? "border-fern/40 bg-fern-tint text-fern-deep"
                        : "border-warn/40 bg-warn-tint text-warn-deep"
                )}
                title={effectiveEval.bannerDetail}
              >
                {effectiveEval.status === "verifying" ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : isVaultVerified ? (
                  <CheckCircle2 className="h-3 w-3" />
                ) : effectiveEval.bannerKind === "warning" || effectiveEval.bannerKind === "error" ? (
                  <AlertTriangle className="h-3 w-3" />
                ) : (
                  <Info className="h-3 w-3" />
                )}
                <span>
                  {effectiveEval.status === "verifying"
                    ? "Đang đối chiếu kho…"
                    : isLocalSearchPreview
                      ? "Nguồn đối chiếu từ kho"
                      : isVaultVerified
                        ? "Đã xác minh khớp kho"
                        : effectiveEval.bannerTitle}
                </span>
              </button>
            </div>
          </div>

          {(verifyDetailOpen || showCriticalBanner) && (
            <div
              role={showCriticalBanner ? "alert" : "status"}
              className={cn(
                "rounded border px-2.5 py-1.5 text-[11px] leading-snug",
                showCriticalBanner
                  ? "border-destructive/40 bg-destructive/10 text-destructive"
                  : "border-border bg-muted/40 text-muted-foreground"
              )}
            >
              {effectiveEval.bannerDetail}
            </div>
          )}

          {ambiguityNotice && (
            <div
              role="status"
              className="flex items-start gap-1.5 rounded border border-warn/40 bg-warn-tint px-2.5 py-1.5 text-[11px] text-warn-deep"
            >
              <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
              <span>{ambiguityNotice}</span>
            </div>
          )}
        </div>

        {/* Nội dung chính: 1 pane hoặc Split 2 panes */}
        <div
          className={
            splitMode && hasMultiple && secondaryCitation
              ? "flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-border"
              : "flex-1 min-h-0 flex flex-col"
          }
        >
          <SourcePane
            citation={citation}
            resolvedContent={activeContent}
            tabularPreview={activeTabularPreview}
            previewEvaluation={effectiveEval}
            isSplit={splitMode && hasMultiple}
            paneRoleLabel={`Nguồn chính (#${activeIndex + 1})`}
          />
          {splitMode && hasMultiple && secondaryCitation && (
            <SourcePane
              citation={secondaryCitation}
              isSplit
              paneRoleLabel="Nguồn đối chiếu"
              compareCitations={citations}
              compareIndex={effectiveCompareIndex}
              onChangeCompareIndex={setCompareIndex}
            />
          )}
        </div>
      </aside>

      <SourceFullscreenModal
        open={fullscreenOpen}
        onClose={() => setFullscreenOpen(false)}
        citations={citations}
        activeIndex={activeIndex}
        onNavigate={onNavigate}
        splitMode={splitMode}
        onToggleSplitMode={() => setSplitMode((v) => !v)}
        compareIndex={effectiveCompareIndex}
        onChangeCompareIndex={setCompareIndex}
        resolvedContent={activeContent}
        tabularPreview={activeTabularPreview}
        previewEvaluation={effectiveEval}
      />
    </>
  );
}
