"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, FileText, Maximize2, Minimize2, Table2, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import {
  buildAuthHeaders,
  type CitationItem,
  getStoredAuthToken,
  type TabularPreviewResponse,
} from "@/lib/api";
import { cn } from "@/lib/utils";

function AuthenticatedPageImg({ src, alt }: { src: string; alt: string }) {
  const token = getStoredAuthToken();
  const [blobState, setBlobState] = useState<{ src: string; url: string | null; err: boolean }>({
    src: "",
    url: null,
    err: false,
  });

  useEffect(() => {
    if (!token) return;
    const ac = new AbortController();
    let created: string | null = null;
    fetch(src, { headers: buildAuthHeaders(), signal: ac.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.blob();
      })
      .then((blob) => {
        created = URL.createObjectURL(blob);
        setBlobState({ src, url: created, err: false });
      })
      .catch(() => {
        if (!ac.signal.aborted) {
          setBlobState({ src, url: null, err: true });
        }
      });
    return () => {
      ac.abort();
      if (created) URL.revokeObjectURL(created);
    };
  }, [src, token]);

  if (!token) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img src={src} alt={alt} className="w-full h-auto object-contain" />
    );
  }
  const activeUrl = blobState.src === src ? blobState.url : null;
  const hasErr = blobState.src === src && blobState.err;
  if (hasErr) {
    return (
      <div className="p-4 text-center text-[11px] text-destructive">
        Không thể tải ảnh trang PDF (kiểm tra Bearer Token trong Cài đặt).
      </div>
    );
  }
  if (!activeUrl) {
    return (
      <div className="p-4 text-center text-[11px] text-muted-foreground">Đang tải ảnh trang…</div>
    );
  }
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={activeUrl} alt={alt} className="w-full h-auto object-contain" />
  );
}

interface CitationInspectorProps {
  citation: CitationItem | null;
  fullContent?: string;
  pageImageUrl?: string | null;
  tabularPreview?: TabularPreviewResponse | null;
  onClose: () => void;
}

export function CitationInspector({
  citation,
  fullContent,
  pageImageUrl,
  tabularPreview,
  onClose,
}: CitationInspectorProps) {
  const [expandedImage, setExpandedImage] = useState(false);

  useEffect(() => {
    if (!citation) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [citation, onClose]);

  if (!citation) return null;

  const resolvedImageUrl = pageImageUrl ?? citation.page_image_url ?? null;

  return (
    <aside
      className={cn(
        "fixed inset-0 z-50 flex h-full w-full shrink-0 flex-col border-l border-border bg-card transition-all md:static md:z-auto",
        expandedImage ? "md:w-[540px]" : "md:w-80 lg:w-96"
      )}
    >
      <div className="flex items-center justify-between px-4 py-3 border-b border-border">
        <div className="flex items-center gap-2 min-w-0">
          {citation.source_type === "tabular" ? (
            <Table2 className="h-4 w-4 text-primary shrink-0" />
          ) : (
            <FileText className="h-4 w-4 text-primary shrink-0" />
          )}
          <span className="text-sm font-semibold truncate">Chi tiết nguồn trích dẫn</span>
        </div>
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

      <div className="flex-1 overflow-y-auto p-4 space-y-3 text-xs">
        <div className="space-y-1">
          <div className="font-semibold text-sm text-foreground break-words">{citation.title}</div>
        </div>

        <div className="flex flex-wrap gap-1.5">
          <Badge variant="secondary">
            {citation.collection === "root" ? "Thư mục gốc" : citation.collection}
          </Badge>
          {citation.sheet_name && <Badge variant="outline">Trang tính {citation.sheet_name}</Badge>}
          {citation.row_index !== null && citation.row_index !== undefined && (
            <Badge variant="outline">Dòng {citation.row_index}</Badge>
          )}
          {citation.page_start !== null && (
            <Badge variant="outline">
              Trang {citation.page_start}
              {citation.page_end && citation.page_end !== citation.page_start
                ? `–${citation.page_end}`
                : ""}
            </Badge>
          )}
          {citation.source_type !== "tabular" && citation.line_start !== null && (
            <Badge variant="outline">
              Dòng {citation.line_start}
              {citation.line_end && citation.line_end !== citation.line_start
                ? `–${citation.line_end}`
                : ""}
            </Badge>
          )}
          {citation.section_path && <Badge variant="outline">{citation.section_path}</Badge>}
        </div>

        {citation.source_type !== "tabular" && citation.is_conflict && (
          <div className="flex items-center gap-1.5 rounded-md border border-warn/40 bg-warn-tint p-2.5 text-warn-deep">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>Đoạn này có dấu hiệu mâu thuẫn với giả định trong câu hỏi.</span>
          </div>
        )}

        {resolvedImageUrl && (
          <>
            <Separator />
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  Ảnh trang PDF gốc
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 px-2 text-[11px] gap-1"
                  onClick={() => setExpandedImage((v) => !v)}
                >
                  {expandedImage ? (
                    <>
                      <Minimize2 className="h-3 w-3" /> Thu gọn
                    </>
                  ) : (
                    <>
                      <Maximize2 className="h-3 w-3" /> Phóng to
                    </>
                  )}
                </Button>
              </div>
              <div className="overflow-hidden rounded-md border border-border bg-background">
                <AuthenticatedPageImg src={resolvedImageUrl} alt={`Trang gốc ${citation.label}`} />
              </div>
            </div>
          </>
        )}

        {tabularPreview && tabularPreview.rows.length > 0 && (
          <>
            <Separator />
            <div className="space-y-1.5">
              <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                Bảng dữ liệu gốc ({tabularPreview.sheet_name})
              </div>
              <div className="max-h-72 overflow-auto rounded-md border border-border bg-background">
                <table className="w-full border-collapse text-[11px]">
                  <thead className="bg-muted/60 sticky top-0">
                    <tr>
                      {tabularPreview.columns.map((col) => (
                        <th
                          key={col}
                          className="border-b border-border px-2 py-1 text-left font-mono font-semibold whitespace-nowrap"
                        >
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {tabularPreview.rows.map((row, rIdx) => {
                      const isHit =
                        tabularPreview.highlight_row !== null &&
                        Number(row.row_index) === tabularPreview.highlight_row;
                      return (
                        <tr
                          key={rIdx}
                          className={cn(
                            "border-b border-border/60 last:border-b-0",
                            isHit && "bg-primary/15 font-medium"
                          )}
                        >
                          {tabularPreview.columns.map((col) => (
                            <td key={col} className="px-2 py-1 align-top whitespace-nowrap">
                              {String(row[col] ?? "")}
                            </td>
                          ))}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}

        <Separator />

        <div className="space-y-1.5">
          <div className="text-xs font-medium text-muted-foreground">Nội dung đoạn trích</div>
          <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed text-foreground rounded-md border border-border bg-background p-3">
            {fullContent || citation.content || citation.excerpt}
          </pre>
        </div>

        <details className="rounded-md border border-border bg-muted/20 p-2.5 text-xs text-muted-foreground">
          <summary className="cursor-pointer font-medium text-foreground">
            Thông tin kỹ thuật
          </summary>
          <div className="mt-2 space-y-1.5">
            <div className="font-mono text-[11px] break-all">Đường dẫn: {citation.rel_path}</div>
            {citation.source_type !== "tabular" && (
              <div className="grid grid-cols-3 gap-2 font-mono text-[11px]">
                <div>Liên quan: {(citation.s1_rel * 100).toFixed(0)}%</div>
                <div>Bằng chứng: {(citation.s1_evid * 100).toFixed(0)}%</div>
                <div>Mâu thuẫn: {(citation.s1_contra * 100).toFixed(0)}%</div>
              </div>
            )}
          </div>
        </details>
      </div>
    </aside>
  );
}
