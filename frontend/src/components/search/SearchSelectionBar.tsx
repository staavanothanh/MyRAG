"use client";

import { Sparkles, X } from "@/components/icons/Icons8";
import { Button } from "@/components/ui/button";
import { MAX_PINNED_EVIDENCE } from "@/lib/localSearch";

interface SearchSelectionBarProps {
  selectedCount: number;
  onAskAiSelected: () => void;
  onClearSelection: () => void;
}

export function SearchSelectionBar({
  selectedCount,
  onAskAiSelected,
  onClearSelection,
}: SearchSelectionBarProps) {
  if (selectedCount <= 0) return null;

  return (
    <div
      data-testid="search-selection-bar"
      className="sticky bottom-3 z-20 mx-auto max-w-3xl px-2"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-[6px] border border-primary/40 bg-card px-3.5 py-2.5 shadow-[var(--shadow-pop)]">
        <div className="flex items-center gap-2 text-xs text-foreground">
          <span className="font-semibold font-mono text-primary">
            {selectedCount}/{MAX_PINNED_EVIDENCE}
          </span>
          <span>
            {selectedCount >= MAX_PINNED_EVIDENCE
              ? "Đã đạt giới hạn 12 nguồn đính kèm"
              : "nguồn đang được chọn"}
          </span>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={onClearSelection}
            className="min-h-[44px] sm:min-h-0 sm:h-8 px-3 text-xs gap-1"
          >
            <X className="h-3.5 w-3.5" />
            <span>Bỏ chọn</span>
          </Button>
          <Button
            type="button"
            size="sm"
            onClick={onAskAiSelected}
            className="min-h-[44px] sm:min-h-0 sm:h-8 px-3.5 text-xs gap-1.5"
          >
            <Sparkles className="h-3.5 w-3.5" />
            <span>Hỏi AI từ {selectedCount} nguồn này</span>
          </Button>
        </div>
      </div>
    </div>
  );
}
