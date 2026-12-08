"use client";

import { BookOpen, FileText, Sparkles, Table2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import type { LocalSearchHit } from "@/lib/api";
import { formatHitTypeBadge, formatSearchHitLocation } from "@/lib/localSearch";
import { cn } from "@/lib/utils";
import { HighlightedText } from "./HighlightedText";

interface SearchResultCardProps {
  hit: LocalSearchHit;
  isSelectedForAi: boolean;
  isActivePreview: boolean;
  isKeyboardFocused: boolean;
  selectionDisabled?: boolean;
  onToggleSelect: (hit: LocalSearchHit) => void;
  onOpenSource: (hit: LocalSearchHit) => void;
  onAskAiSingle: (hit: LocalSearchHit) => void;
  onFocusCard?: () => void;
}

export function SearchResultCard({
  hit,
  isSelectedForAi,
  isActivePreview,
  isKeyboardFocused,
  selectionDisabled = false,
  onToggleSelect,
  onOpenSource,
  onAskAiSingle,
  onFocusCard,
}: SearchResultCardProps) {
  const isTabular = hit.kind === "tabular";
  const typeBadgeLabel = formatHitTypeBadge(hit);
  const locationLabel = formatSearchHitLocation(hit);
  const matchedTerms = hit.matched_terms ?? [];
  const rowCells = hit.row_cells ?? [];

  return (
    <article
      data-testid="search-result-card"
      data-hit-id={hit.hit_id}
      data-hit-kind={hit.kind}
      onMouseEnter={onFocusCard}
      className={cn(
        "rounded-[5px] border bg-card p-3.5 transition-[border-color,background-color,transform] duration-[120ms] ease-out motion-reduce:transition-none",
        "hover:border-primary/45 hover:-translate-y-px motion-reduce:hover:translate-y-0",
        isActivePreview
          ? "border-teal/60 bg-excerpt-wash/55"
          : isSelectedForAi
            ? "border-primary/50 bg-fern-tint/35"
            : "border-border",
        isKeyboardFocused && "ring-2 ring-ring"
      )}
    >
      {/* Header row: file identity + location + kind chip + multi-select checkbox */}
      <div className="flex items-start justify-between gap-2">
        <button
          type="button"
          onClick={() => onOpenSource(hit)}
          className="flex flex-1 min-w-0 items-start gap-2 text-left cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-[4px]"
        >
          {isTabular ? (
            <Table2 className="h-4 w-4 text-gold shrink-0 mt-0.5" />
          ) : (
            <FileText className="h-4 w-4 text-sage shrink-0 mt-0.5" />
          )}
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-1.5 min-w-0">
              <span className="text-sm font-semibold text-foreground truncate max-w-[260px] sm:max-w-[360px]">
                {hit.title}
              </span>
              <span
                className={cn(
                  "inline-flex items-center rounded-[4px] border px-1.5 py-0.5 text-[11px] font-medium shrink-0",
                  isTabular
                    ? "border-gold/35 bg-gold-tint text-gold-deep"
                    : "border-sage/35 bg-sage-tint text-sage-deep"
                )}
              >
                {typeBadgeLabel}
              </span>
              <span className="font-mono text-[11px] text-muted-foreground truncate">
                {locationLabel}
              </span>
            </div>
            {isTabular && hit.parent_context && (
              <p className="text-xs text-muted-foreground truncate">
                <HighlightedText text={hit.parent_context} matchedTerms={matchedTerms} />
              </p>
            )}
          </div>
        </button>

        <label
          className="inline-flex h-11 w-11 sm:h-8 sm:w-8 -mr-1.5 -mt-1.5 items-center justify-center rounded-[4px] cursor-pointer hover:bg-muted/70 shrink-0"
          title={
            selectionDisabled && !isSelectedForAi
              ? "Đã đạt giới hạn 12 nguồn"
              : "Chọn để hỏi AI"
          }
        >
          <Checkbox
            checked={isSelectedForAi}
            disabled={selectionDisabled && !isSelectedForAi}
            onCheckedChange={() => onToggleSelect(hit)}
            aria-label={`Chọn nguồn ${hit.title} (${locationLabel})`}
          />
        </label>
      </div>

      {/* Body preview: tabular Column: Value grid or plain-text highlighted snippet */}
      <div
        onClick={() => onOpenSource(hit)}
        className="mt-2.5 cursor-pointer"
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            onOpenSource(hit);
          }
        }}
        aria-label={`Xem nguồn ${hit.title} (${locationLabel})`}
      >
        {isTabular && rowCells.length > 0 ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-4 gap-y-1.5 rounded-[4px] border border-border/75 bg-muted/40 px-3 py-2 text-xs">
            {rowCells.slice(0, 8).map((cell, idx) => (
              <div
                key={`${cell.header}-${idx}`}
                className={cn(
                  "min-w-0",
                  cell.matched && "border-l-2 border-teal pl-2 bg-excerpt-wash/70 rounded-r-[3px] py-0.5"
                )}
              >
                <div className="text-[11px] text-muted-foreground truncate">{cell.header}</div>
                <div className="text-foreground font-medium break-words">
                  <HighlightedText text={cell.value || "—"} matchedTerms={matchedTerms} />
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-sm leading-relaxed text-foreground/90 break-words">
            <HighlightedText text={hit.snippet} matchedTerms={matchedTerms} />
          </p>
        )}
      </div>

      {/* Footer actions */}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-border/60">
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => onOpenSource(hit)}
          className="min-h-[44px] sm:min-h-0 sm:h-7 px-2.5 text-xs gap-1.5"
        >
          <BookOpen className="h-3.5 w-3.5 text-primary" />
          <span>Xem gốc</span>
        </Button>

        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => onAskAiSingle(hit)}
          className="min-h-[44px] sm:min-h-0 sm:h-7 px-2.5 text-xs gap-1.5 text-primary hover:bg-fern-tint hover:text-fern-deep"
        >
          <Sparkles className="h-3.5 w-3.5" />
          <span>Hỏi AI về nguồn này</span>
        </Button>
      </div>
    </article>
  );
}
