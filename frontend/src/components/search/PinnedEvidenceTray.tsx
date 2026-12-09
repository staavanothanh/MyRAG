"use client";

import { FileText, Globe, Lock, Table2, X } from "@/components/icons/Icons8";
import type { CitationItem, PinnedScopeMode } from "@/lib/api";
import { MAX_PINNED_EVIDENCE, type PinnedEvidenceItem } from "@/lib/localSearch";
import { cn } from "@/lib/utils";

interface PinnedEvidenceTrayProps {
  items: PinnedEvidenceItem[];
  scopeMode: PinnedScopeMode;
  onChangeScopeMode: (mode: PinnedScopeMode) => void;
  onRemoveItem: (key: string) => void;
  onClearAll?: () => void;
  onPreviewCitation: (citations: CitationItem[], index: number) => void;
}

export function PinnedEvidenceTray({
  items,
  scopeMode,
  onChangeScopeMode,
  onRemoveItem,
  onClearAll,
  onPreviewCitation,
}: PinnedEvidenceTrayProps) {
  if (items.length === 0) return null;

  const citations = items.map((item) => item.citation);

  return (
    <div
      data-testid="pinned-evidence-tray"
      className="rounded-[6px] border border-border bg-card px-3 py-2.5 space-y-2"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs">
          <span className="font-semibold text-foreground">
            Nguồn đã đính kèm ({items.length}/{MAX_PINNED_EVIDENCE})
          </span>
          {onClearAll && items.length > 1 && (
            <button
              type="button"
              onClick={onClearAll}
              className="text-[11px] text-muted-foreground hover:text-foreground underline-offset-2 hover:underline cursor-pointer"
            >
              Gỡ tất cả
            </button>
          )}
        </div>

        <div
          role="radiogroup"
          aria-label="Phạm vi tìm kiếm bổ sung của AI"
          className="inline-flex flex-wrap items-center gap-1 rounded-[5px] border border-border bg-muted/50 p-0.5"
        >
          <button
            type="button"
            role="radio"
            aria-checked={scopeMode === "pinned_plus_retrieve"}
            onClick={() => onChangeScopeMode("pinned_plus_retrieve")}
            className={cn(
              "inline-flex items-center gap-1 rounded-[4px] px-2 py-1 text-[11px] transition-colors duration-[120ms] cursor-pointer",
              scopeMode === "pinned_plus_retrieve"
                ? "bg-card text-foreground font-medium border border-teal/40"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            <Globe className="h-3 w-3 text-teal" />
            <span>Cho phép AI tìm thêm tài liệu liên quan</span>
          </button>
          <button
            type="button"
            role="radio"
            aria-checked={scopeMode === "pinned_files_only"}
            onClick={() => onChangeScopeMode("pinned_files_only")}
            className={cn(
              "inline-flex items-center gap-1 rounded-[4px] px-2 py-1 text-[11px] transition-colors duration-[120ms] cursor-pointer",
              scopeMode === "pinned_files_only"
                ? "bg-card text-foreground font-medium border border-primary/40"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            <Lock className="h-3 w-3 text-primary" />
            <span>Chỉ dựa trên các tài liệu đã chọn</span>
          </button>
        </div>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {items.map((item, idx) => (
          <div
            key={item.key}
            className="inline-flex items-center gap-1 rounded-[4px] border border-border bg-muted/45 pl-2 pr-1 py-1 text-xs max-w-[280px]"
          >
            <button
              type="button"
              onClick={() => onPreviewCitation(citations, idx)}
              className="inline-flex items-center gap-1.5 min-w-0 text-left hover:text-primary transition-colors cursor-pointer"
              title={`Xem nguồn: ${item.title} (${item.locationLabel})`}
            >
              {item.ref.kind === "tabular" ? (
                <Table2 className="h-3.5 w-3.5 text-gold shrink-0" />
              ) : (
                <FileText className="h-3.5 w-3.5 text-sage shrink-0" />
              )}
              <span className="truncate font-medium text-foreground">{item.title}</span>
              {item.locationLabel && (
                <span className="shrink-0 font-mono text-[11px] text-muted-foreground">
                  · {item.locationLabel}
                </span>
              )}
            </button>
            <button
              type="button"
              onClick={() => onRemoveItem(item.key)}
              aria-label={`Gỡ nguồn ${item.title}`}
              className="rounded-[3px] p-1 text-muted-foreground hover:bg-background hover:text-foreground cursor-pointer shrink-0"
            >
              <X className="h-3 w-3" />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
