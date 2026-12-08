"use client";

import { AlertTriangle, ExternalLink } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { CitationItem, TabularPreviewResponse } from "@/lib/api";
import type { CitationPreviewEvaluation } from "@/lib/citationSafety";
import { detectSourceViewerKind } from "@/lib/sourceViewer";
import { openRawVaultFile } from "./AuthenticatedPageImg";
import { DocumentContextViewer } from "./DocumentContextViewer";
import { PdfPageViewer } from "./PdfPageViewer";
import { TabularSheetViewer } from "./TabularSheetViewer";

interface SourcePaneProps {
  citation: CitationItem;
  resolvedContent?: string | null;
  tabularPreview?: TabularPreviewResponse | null;
  previewEvaluation?: CitationPreviewEvaluation | null;
  isSplit?: boolean;
  paneRoleLabel?: string;
  compareCitations?: CitationItem[];
  compareIndex?: number;
  onChangeCompareIndex?: (index: number) => void;
}

export function SourcePane({
  citation,
  resolvedContent,
  tabularPreview,
  previewEvaluation,
  isSplit = false,
  paneRoleLabel,
  compareCitations,
  compareIndex,
  onChangeCompareIndex,
}: SourcePaneProps) {
  const kind = detectSourceViewerKind(citation);
  const isUnverifiedLocked =
    previewEvaluation?.status === "unverified" || previewEvaluation?.status === "auth_required";

  const handleOpenRaw = async () => {
    try {
      await openRawVaultFile(citation.file_id, citation.title);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không thể mở tệp gốc.");
    }
  };

  return (
    <div className="flex flex-1 min-w-0 min-h-0 flex-col bg-background">
      {isSplit && (
        <div className="flex items-center justify-between gap-2 border-b border-border bg-muted/40 px-3 py-1.5 shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            {paneRoleLabel && (
              <Badge variant="outline" className="text-[11px] shrink-0">
                {paneRoleLabel}
              </Badge>
            )}
            {compareCitations && onChangeCompareIndex ? (
              <select
                value={compareIndex ?? 0}
                onChange={(e) => onChangeCompareIndex(Number(e.target.value))}
                aria-label="Chọn nguồn để đối chiếu"
                className="h-7 max-w-[260px] rounded border border-border bg-card px-2 text-xs text-foreground truncate"
              >
                {compareCitations.map((c, idx) => (
                  <option key={`${c.file_id}-${idx}`} value={idx}>
                    #{idx + 1}: {c.label}
                  </option>
                ))}
              </select>
            ) : (
              <span className="text-xs font-medium truncate">{citation.title}</span>
            )}
          </div>
          {citation.file_id && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-[11px] gap-1 shrink-0"
              onClick={handleOpenRaw}
            >
              <ExternalLink className="h-3 w-3" />
              Mở tệp
            </Button>
          )}
        </div>
      )}

      {citation.source_type !== "tabular" && citation.is_conflict && (
        <div className="flex items-center gap-1.5 border-b border-warn/40 bg-warn-tint px-3 py-1.5 text-[11px] text-warn-deep shrink-0">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          <span>Đoạn này có dấu hiệu mâu thuẫn với giả định trong câu hỏi.</span>
        </div>
      )}

      {kind === "tabular" ? (
        <TabularSheetViewer
          citation={citation}
          initialPreview={tabularPreview}
          fallbackContent={resolvedContent ?? citation.content ?? citation.excerpt}
        />
      ) : kind === "pdf" ? (
        <PdfPageViewer
          citation={citation}
          resolvedTotalPages={previewEvaluation?.resolvedTotalPages ?? null}
          resolvedContent={resolvedContent ?? citation.content ?? citation.excerpt}
        />
      ) : (
        <DocumentContextViewer
          citation={citation}
          resolvedContent={resolvedContent ?? citation.content ?? citation.excerpt}
        />
      )}

      <details className="border-t border-border bg-card px-3 py-1.5 text-[11px] text-muted-foreground shrink-0">
        <summary className="cursor-pointer font-medium text-foreground/80 hover:text-foreground">
          Thông tin kỹ thuật
        </summary>
        <div className="mt-1.5 space-y-1 pb-1">
          <div className="font-mono break-all">
            Đường dẫn: {citation.rel_path} · Nhóm:{" "}
            {citation.collection === "root" ? "Thư mục gốc" : citation.collection}
          </div>
          {(!isUnverifiedLocked || previewEvaluation?.isVaultVerified) &&
            citation.source_type !== "tabular" &&
            previewEvaluation?.bannerTitle !== "Nguồn từ kho · 0% AI" && (
              <div className="flex flex-wrap gap-4 font-mono">
                <span>Liên quan: {(citation.s1_rel * 100).toFixed(0)}%</span>
                <span>Bằng chứng: {(citation.s1_evid * 100).toFixed(0)}%</span>
                <span>Mâu thuẫn: {(citation.s1_contra * 100).toFixed(0)}%</span>
              </div>
            )}
        </div>
      </details>
    </div>
  );
}
