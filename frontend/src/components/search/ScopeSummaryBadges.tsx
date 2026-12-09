"use client";

import { X } from "@/components/icons/Icons8";
import { Badge } from "@/components/ui/badge";

interface ScopeSummaryBadgesProps {
  selectedFiles: { id: string; title: string }[];
  onClearScope: () => void;
  maxVisible?: number;
}

export function ScopeSummaryBadges({
  selectedFiles,
  onClearScope,
  maxVisible = 2,
}: ScopeSummaryBadgesProps) {
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground min-w-0">
      <span>Phạm vi:</span>
      {selectedFiles.length === 0 ? (
        <Badge variant="secondary" className="text-xs font-normal">
          Tất cả tài liệu
        </Badge>
      ) : (
        <>
          {selectedFiles.slice(0, maxVisible).map((f) => (
            <Badge
              key={f.id}
              variant="secondary"
              className="text-xs font-normal max-w-[180px]"
              title={f.title}
            >
              <span className="truncate">{f.title}</span>
            </Badge>
          ))}
          {selectedFiles.length > maxVisible && (
            <Badge variant="secondary" className="text-xs font-normal">
              +{selectedFiles.length - maxVisible} tệp khác
            </Badge>
          )}
          <button
            type="button"
            onClick={onClearScope}
            className="inline-flex items-center gap-0.5 rounded-[4px] px-1.5 py-0.5 text-xs text-muted-foreground hover:bg-accent hover:text-foreground cursor-pointer"
            title="Quay lại tìm trên tất cả tài liệu"
          >
            <X className="h-3 w-3" /> Bỏ lọc
          </button>
        </>
      )}
    </div>
  );
}
