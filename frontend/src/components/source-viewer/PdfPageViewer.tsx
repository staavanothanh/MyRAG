"use client";

import { useEffect, useMemo, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  CornerDownLeft,
  FileText,
  Loader2,
  RotateCw,
  ZoomIn,
  ZoomOut,
} from "@/components/icons/Icons8";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { myragApi, type CitationItem, type PageMetaResponse } from "@/lib/api";
import { transformPdfHighlightRect } from "@/lib/sourceViewer";
import { cn } from "@/lib/utils";
import { AuthenticatedPageImg } from "./AuthenticatedPageImg";

interface PdfPageViewerProps {
  citation: CitationItem;
  resolvedTotalPages?: number | null;
  resolvedContent?: string | null;
}

export function PdfPageViewer({
  citation,
  resolvedTotalPages,
  resolvedContent,
}: PdfPageViewerProps) {
  const targetPage = Math.max(1, citation.page_start ?? 1);
  const citationKey = `${citation.file_id}::${citation.chunk_id}::${targetPage}`;

  const [viewState, setViewState] = useState<{
    key: string;
    page: number;
    rotation: number;
    zoom: "fit" | "140";
  }>({
    key: citationKey,
    page: targetPage,
    rotation: 0,
    zoom: "fit",
  });

  const currentPage = viewState.key === citationKey ? viewState.page : targetPage;
  const rotation = viewState.key === citationKey ? viewState.rotation : 0;
  const zoom = viewState.key === citationKey ? viewState.zoom : "fit";

  const [pageDraft, setPageDraft] = useState<{ key: string; val: string } | null>(null);
  const [metaState, setMetaState] = useState<{
    reqKey: string;
    data: PageMetaResponse | null;
  }>({ reqKey: "", data: null });

  const pageDraftKey = `${citationKey}::${currentPage}`;
  const pageInput = pageDraft?.key === pageDraftKey ? pageDraft.val : String(currentPage);

  const metaReqKey = `${citation.file_id}::${currentPage}::${currentPage === targetPage ? citation.chunk_id : 0}`;
  const metaLoading = Boolean(citation.file_id && metaState.reqKey !== metaReqKey);

  useEffect(() => {
    if (!citation.file_id) return;
    const ac = new AbortController();
    const cid = currentPage === targetPage && citation.chunk_id > 0 ? citation.chunk_id : null;
    myragApi
      .getPageMeta(citation.file_id, currentPage, cid, { signal: ac.signal })
      .then((data) => {
        if (!ac.signal.aborted) {
          setMetaState({ reqKey: metaReqKey, data });
        }
      })
      .catch(() => {
        if (!ac.signal.aborted) {
          setMetaState({ reqKey: metaReqKey, data: null });
        }
      });
    return () => {
      ac.abort();
    };
  }, [citation.chunk_id, citation.file_id, currentPage, metaReqKey, targetPage]);

  const activeMeta = metaState.reqKey === metaReqKey ? metaState.data : null;
  const totalPages = activeMeta?.total_pages ?? resolvedTotalPages ?? null;

  const updateView = (patch: Partial<Omit<typeof viewState, "key">>) => {
    setViewState((prev) => {
      const base =
        prev.key === citationKey
          ? prev
          : { key: citationKey, page: targetPage, rotation: 0, zoom: "fit" as const };
      return { ...base, ...patch };
    });
  };

  const handleJumpPage = () => {
    const parsed = Number.parseInt(pageInput, 10);
    setPageDraft(null);
    if (!Number.isFinite(parsed)) {
      return;
    }
    const clamped = Math.max(1, totalPages ? Math.min(totalPages, parsed) : parsed);
    updateView({ page: clamped });
  };

  const imgWidth = zoom === "fit" ? 1240 : 1720;
  const imageSrc = `/api/vault/pages/${encodeURIComponent(citation.file_id)}/${currentPage}?width=${imgWidth}`;

  const highlightBoxes = useMemo(() => {
    if (!activeMeta || currentPage !== targetPage || !activeMeta.highlights.length) {
      return [];
    }
    return activeMeta.highlights
      .map((rect) =>
        transformPdfHighlightRect(rect, activeMeta.page_width, activeMeta.page_height, 0)
      )
      .filter((b): b is NonNullable<typeof b> => b !== null);
  }, [activeMeta, currentPage, targetPage]);

  const isRotatedQuarter = rotation === 90 || rotation === 270;

  return (
    <div className="flex flex-1 min-h-0 flex-col">
      {/* Navigation Sub-bar chuẩn đồng bộ với hiepRAG */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-card px-3 py-2 shrink-0">
        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
          <Badge variant="secondary" className="font-mono text-[11px]">
            trang {currentPage}
            {totalPages ? ` / ${totalPages}` : ""}
          </Badge>
          {citation.section_path && citation.section_path !== `Trang ${targetPage}` && (
            <Badge variant="outline" className="text-[11px] max-w-[200px] truncate">
              {citation.section_path}
            </Badge>
          )}
          {activeMeta?.is_ocr && (
            <Badge variant="outline" className="border-warn/40 bg-warn-tint text-warn-deep text-[11px]">
              Bản scan OCR
            </Badge>
          )}
          {metaLoading && <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2 text-xs"
            disabled={currentPage <= 1}
            onClick={() => updateView({ page: Math.max(1, currentPage - 1) })}
          >
            <ChevronLeft className="h-3.5 w-3.5 mr-0.5" />
            Trang trước
          </Button>
          <div className="flex items-center gap-1">
            <Input
              type="number"
              min={1}
              max={totalPages ?? undefined}
              value={pageInput}
              onChange={(e) => setPageDraft({ key: pageDraftKey, val: e.target.value })}
              onBlur={handleJumpPage}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  handleJumpPage();
                }
              }}
              aria-label="Số trang"
              className="h-7 w-14 px-1.5 text-center font-mono text-xs"
            />
            {totalPages !== null && (
              <span className="font-mono text-[11px] text-muted-foreground">/ {totalPages}</span>
            )}
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2 text-xs"
            disabled={totalPages !== null && currentPage >= totalPages}
            onClick={() =>
              updateView({
                page: totalPages ? Math.min(totalPages, currentPage + 1) : currentPage + 1,
              })
            }
          >
            Trang sau
            <ChevronRight className="h-3.5 w-3.5 ml-0.5" />
          </Button>

          {(currentPage !== targetPage || rotation !== 0) && (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              className="h-7 px-2 text-xs gap-1 border border-clay/40 bg-clay-tint text-clay-deep hover:bg-clay-tint/80"
              onClick={() => updateView({ page: targetPage, rotation: 0 })}
            >
              <CornerDownLeft className="h-3 w-3" />
              Về trích dẫn
            </Button>
          )}

          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-7 px-2 text-xs gap-1"
            onClick={() => updateView({ rotation: (rotation + 90) % 360 })}
            title="Xoay 90°"
          >
            <RotateCw className="h-3.5 w-3.5" />
            Xoay 90°
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-7 px-2 text-xs gap-1"
            onClick={() => updateView({ zoom: zoom === "fit" ? "140" : "fit" })}
          >
            {zoom === "fit" ? (
              <>
                <ZoomIn className="h-3.5 w-3.5" />
                Phóng 140%
              </>
            ) : (
              <>
                <ZoomOut className="h-3.5 w-3.5" />
                Vừa khung
              </>
            )}
          </Button>
        </div>
      </div>

      {/* Stage hiển thị ảnh trang PDF + lớp phủ highlight */}
      <div className="flex-1 min-h-0 overflow-auto bg-muted/35 p-3 flex flex-col gap-2">
        {activeMeta?.is_ocr && (
          <div className="rounded-md border border-warn/40 bg-warn-tint px-3 py-1.5 text-[11px] text-warn-deep shrink-0">
            Trang này là bản scan/OCR — đối chiếu trực tiếp nội dung trên ảnh trang gốc bên dưới.
          </div>
        )}

        <div className="flex-1 min-h-0 overflow-auto flex justify-center items-start">
          <div
            className={cn(
              "relative bg-white border border-border rounded shadow-sm overflow-hidden transition-transform origin-center",
              isRotatedQuarter && "my-8"
            )}
            style={{
              width: zoom === "fit" ? "100%" : "140%",
              maxWidth: zoom === "fit" ? "960px" : "1440px",
              transform: rotation ? `rotate(${rotation}deg)` : undefined,
            }}
          >
            <AuthenticatedPageImg
              src={imageSrc}
              alt={`${citation.title} - Trang ${currentPage}`}
              className="block w-full h-auto"
            />
            {highlightBoxes.map((box, idx) => (
              <div
                key={idx}
                aria-hidden="true"
                className="pointer-events-none absolute rounded-[2px] border-2 border-clay bg-clay/15"
                style={{
                  left: `${box.leftPct}%`,
                  top: `${box.topPct}%`,
                  width: `${box.widthPct}%`,
                  height: `${box.heightPct}%`,
                }}
              />
            ))}
          </div>
        </div>

        {resolvedContent && (
          <details className="rounded-md border border-border bg-card px-3 py-2 text-xs shrink-0">
            <summary className="cursor-pointer font-medium text-muted-foreground flex items-center gap-1.5">
              <FileText className="h-3.5 w-3.5" />
              Văn bản trích từ trang (copy nhanh)
            </summary>
            <div className="mt-2 max-h-48 overflow-auto prose prose-sm dark:prose-invert max-w-none text-xs leading-relaxed">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{resolvedContent}</ReactMarkdown>
            </div>
          </details>
        )}
      </div>
    </div>
  );
}
