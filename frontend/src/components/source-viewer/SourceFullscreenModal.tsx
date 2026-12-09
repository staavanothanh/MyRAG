"use client";

import { useEffect } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Columns2,
  ExternalLink,
  FileText,
  Minimize2,
  Table2,
  X,
} from "@/components/icons/Icons8";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { CitationItem, TabularPreviewResponse } from "@/lib/api";
import type { CitationPreviewEvaluation } from "@/lib/citationSafety";
import { openRawVaultFile } from "./AuthenticatedPageImg";
import { SourcePane } from "./SourcePane";

interface SourceFullscreenModalProps {
  open: boolean;
  onClose: () => void;
  citations: CitationItem[];
  activeIndex: number;
  onNavigate: (index: number) => void;
  splitMode: boolean;
  onToggleSplitMode: () => void;
  compareIndex: number;
  onChangeCompareIndex: (index: number) => void;
  resolvedContent?: string | null;
  tabularPreview?: TabularPreviewResponse | null;
  previewEvaluation?: CitationPreviewEvaluation | null;
}

export function SourceFullscreenModal({
  open,
  onClose,
  citations,
  activeIndex,
  onNavigate,
  splitMode,
  onToggleSplitMode,
  compareIndex,
  onChangeCompareIndex,
  resolvedContent,
  tabularPreview,
  previewEvaluation,
}: SourceFullscreenModalProps) {
  const citation = citations[activeIndex] ?? null;
  const secondaryCitation = citations[compareIndex] ?? citations[0] ?? null;
  const hasMultiple = citations.length > 1;

  useEffect(() => {
    if (!open) return;
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [open, onClose]);

  if (!open || !citation) return null;

  const handleOpenRaw = async () => {
    try {
      await openRawVaultFile(citation.file_id, citation.title);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không thể mở tệp gốc.");
    }
  };

  return (
    <div
      className="fixed inset-0 z-[70] flex flex-col bg-background text-foreground"
      role="dialog"
      aria-modal="true"
      aria-label={`Xem toàn màn hình ${citation.title}`}
    >
      {/* Header Workbench Toàn màn hình */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-card px-4 py-2.5 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          {citation.source_type === "tabular" ? (
            <Table2 className="h-4 w-4 text-primary shrink-0" />
          ) : (
            <FileText className="h-4 w-4 text-primary shrink-0" />
          )}
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold truncate">
                {splitMode && hasMultiple
                  ? "Đối chiếu song song hai nguồn"
                  : citation.title}
              </span>
              {hasMultiple && (
                <Badge variant="secondary" className="font-mono text-[11px] shrink-0">
                  Nguồn {activeIndex + 1} / {citations.length}
                </Badge>
              )}
            </div>
            <div className="text-[11px] text-muted-foreground truncate">
              {splitMode && secondaryCitation && hasMultiple
                ? `${citation.label}  ↔  ${secondaryCitation.label}`
                : `${citation.label} · ${citation.rel_path}`}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
          {hasMultiple && (
            <>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-8 px-2 text-xs"
                disabled={activeIndex <= 0}
                onClick={() => onNavigate(activeIndex - 1)}
              >
                <ChevronLeft className="h-3.5 w-3.5" />
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-8 px-2 text-xs"
                disabled={activeIndex >= citations.length - 1}
                onClick={() => onNavigate(activeIndex + 1)}
              >
                <ChevronRight className="h-3.5 w-3.5" />
              </Button>
              <Button
                type="button"
                variant={splitMode ? "secondary" : "outline"}
                size="sm"
                className="h-8 px-2.5 text-xs gap-1.5"
                onClick={onToggleSplitMode}
              >
                <Columns2 className="h-3.5 w-3.5" />
                {splitMode ? "1 khung" : "Đối chiếu song song"}
              </Button>
            </>
          )}
          {citation.file_id && !splitMode && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-8 px-2.5 text-xs gap-1.5 border-clay/40 text-clay-deep hover:bg-clay-tint/50"
              onClick={handleOpenRaw}
            >
              <ExternalLink className="h-3.5 w-3.5" />
              Mở tệp gốc
            </Button>
          )}
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-8 px-2.5 text-xs gap-1.5"
            onClick={onClose}
          >
            <Minimize2 className="h-3.5 w-3.5" />
            Thu gọn khung
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-8 w-8"
            onClick={onClose}
            aria-label="Đóng toàn màn hình"
          >
            <X className="h-4 w-4" />
          </Button>
        </div>
      </div>

      {/* Body: 1 pane hoặc Split 2 panes */}
      <div
        className={
          splitMode && hasMultiple && secondaryCitation
            ? "flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-border"
            : "flex-1 min-h-0 flex flex-col"
        }
      >
        <SourcePane
          citation={citation}
          resolvedContent={resolvedContent}
          tabularPreview={tabularPreview}
          previewEvaluation={previewEvaluation}
          isSplit={splitMode && hasMultiple}
          paneRoleLabel={`Nguồn chính (#${activeIndex + 1})`}
        />
        {splitMode && hasMultiple && secondaryCitation && (
          <SourcePane
            citation={secondaryCitation}
            isSplit
            paneRoleLabel="Nguồn đối chiếu"
            compareCitations={citations}
            compareIndex={compareIndex}
            onChangeCompareIndex={onChangeCompareIndex}
          />
        )}
      </div>
    </div>
  );
}
