"use client";

import { AlertTriangle, FileText, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import type { CitationItem } from "@/lib/api";

interface CitationInspectorProps {
  citation: CitationItem | null;
  fullContent?: string;
  onClose: () => void;
}

export function CitationInspector({ citation, fullContent, onClose }: CitationInspectorProps) {
  if (!citation) return null;

  return (
    <aside className="flex h-full w-80 lg:w-96 shrink-0 flex-col border-l border-border bg-card">
      <div className="flex items-center justify-between px-4 py-3 border-b border-border">
        <div className="flex items-center gap-2 min-w-0">
          <FileText className="h-4 w-4 text-primary shrink-0" />
          <span className="text-sm font-semibold truncate">Chi tiết nguồn trích dẫn</span>
        </div>
        <Button variant="ghost" size="icon" className="h-7 w-7" onClick={onClose}>
          <X className="h-4 w-4" />
        </Button>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-3 text-xs">
        <div className="space-y-1">
          <div className="font-semibold text-sm text-foreground break-words">{citation.title}</div>
          <div className="font-mono text-[11px] text-muted-foreground break-all">
            {citation.rel_path}
          </div>
        </div>

        <div className="flex flex-wrap gap-1.5">
          <Badge variant="secondary">{citation.collection}</Badge>
          {citation.page_start !== null && (
            <Badge variant="outline">
              Trang {citation.page_start}
              {citation.page_end && citation.page_end !== citation.page_start
                ? `–${citation.page_end}`
                : ""}
            </Badge>
          )}
          {citation.line_start !== null && (
            <Badge variant="outline">
              Dòng {citation.line_start}
              {citation.line_end && citation.line_end !== citation.line_start
                ? `–${citation.line_end}`
                : ""}
            </Badge>
          )}
          {citation.section_path && <Badge variant="outline">{citation.section_path}</Badge>}
        </div>

        <div className="rounded-md border border-border bg-background p-2.5 space-y-1">
          <div className="text-[11px] font-medium text-muted-foreground">
            Điểm kiểm chứng System One
          </div>
          <div className="grid grid-cols-3 gap-2 font-mono text-[11px]">
            <div>Rel: {(citation.s1_rel * 100).toFixed(0)}%</div>
            <div>Evid: {(citation.s1_evid * 100).toFixed(0)}%</div>
            <div>Contra: {(citation.s1_contra * 100).toFixed(0)}%</div>
          </div>
          {citation.is_conflict && (
            <div className="flex items-center gap-1.5 text-amber-600 pt-1">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
              <span>Đoạn này có dấu hiệu mâu thuẫn với giả định trong câu hỏi.</span>
            </div>
          )}
        </div>

        <Separator />

        <div className="space-y-1.5">
          <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Nội dung đoạn gốc (#{citation.chunk_id})
          </div>
          <pre className="whitespace-pre-wrap font-sans text-xs leading-relaxed text-foreground rounded-md border border-border bg-background p-3">
            {fullContent || citation.content || citation.excerpt}
          </pre>
        </div>
      </div>
    </aside>
  );
}
