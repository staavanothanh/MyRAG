"use client";

import { MessageSquare, Search } from "lucide-react";
import type { WorkspaceMode } from "@/lib/localSearch";
import { cn } from "@/lib/utils";

interface ModeSwitchPillsProps {
  mode: WorkspaceMode;
  onChangeMode: (next: WorkspaceMode) => void;
  compact?: boolean;
}

export function ModeSwitchPills({
  mode,
  onChangeMode,
  compact = false,
}: ModeSwitchPillsProps) {
  return (
    <div
      role="tablist"
      aria-label="Chế độ làm việc"
      className={cn(
        "inline-flex items-center gap-1.5",
        compact ? "text-xs" : "text-sm"
      )}
    >
      <button
        type="button"
        role="tab"
        aria-selected={mode === "chat"}
        data-testid="mode-pill-chat"
        onClick={() => onChangeMode("chat")}
        className={cn(
          "inline-flex items-center gap-1.5 rounded-[5px] border transition-colors duration-[120ms] cursor-pointer",
          compact
            ? "min-h-[36px] sm:min-h-0 sm:h-7 px-2.5 text-xs"
            : "min-h-[44px] sm:min-h-0 sm:h-9 px-3.5 text-sm",
          mode === "chat"
            ? "border-teal/55 bg-teal-tint text-teal-deep font-medium"
            : "border-border bg-card text-muted-foreground hover:text-foreground hover:bg-muted/50"
        )}
      >
        <MessageSquare
          className={cn(
            compact ? "h-3.5 w-3.5" : "h-4 w-4",
            mode === "chat" ? "text-teal" : "text-muted-foreground"
          )}
        />
        <span>Trò chuyện</span>
      </button>

      <button
        type="button"
        role="tab"
        aria-selected={mode === "search"}
        data-testid="mode-pill-search"
        onClick={() => onChangeMode("search")}
        className={cn(
          "inline-flex items-center gap-1.5 rounded-[5px] border transition-colors duration-[120ms] cursor-pointer",
          compact
            ? "min-h-[36px] sm:min-h-0 sm:h-7 px-2.5 text-xs"
            : "min-h-[44px] sm:min-h-0 sm:h-9 px-3.5 text-sm",
          mode === "search"
            ? "border-primary/55 bg-fern-tint text-fern-deep font-medium"
            : "border-border bg-card text-muted-foreground hover:text-foreground hover:bg-muted/50"
        )}
      >
        <Search
          className={cn(
            compact ? "h-3.5 w-3.5" : "h-4 w-4",
            mode === "search" ? "text-primary" : "text-muted-foreground"
          )}
        />
        <span>Tra cứu</span>
        {!compact && (
          <span
            className={cn(
              "rounded-[4px] border px-1.5 py-0.5 text-[10px] font-mono",
              mode === "search"
                ? "border-primary/35 bg-background/75 text-fern-deep"
                : "border-border bg-muted text-muted-foreground"
            )}
          >
            0% AI
          </span>
        )}
      </button>
    </div>
  );
}
