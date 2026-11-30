"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  FileText,
  Info,
  Loader2,
  Lock,
  Maximize2,
  Minimize2,
  Table2,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import {
  buildAuthHeaders,
  type CitationItem,
  getStoredAuthToken,
  type TabularPreviewResponse,
} from "@/lib/api";
import {
  type CitationPreviewEvaluation,
  BEST_EFFORT_UNVERIFIED_EVALUATION,
} from "@/lib/citationSafety";
import { cn } from "@/lib/utils";

function formatTabularCitation(content: string): string {
  return content
    .replace(/^\s*\[[^\]]+\]\s*/, "")
    .replace(/\s+\|\s+/g, "\n")
    .replace(/,\s+(?=[^,\n|]{1,80}=)/g, "\n");
}

function AuthenticatedPageImg({
  src,
  alt,
  className,
}: {
  src: string;
  alt: string;
  className?: string;
}) {
  const token = getStoredAuthToken();
  const [unauthErrorSrc, setUnauthErrorSrc] = useState<string | null>(null);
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
    if (unauthErrorSrc === src) {
      return (
        <div className="p-4 text-center text-xs text-destructive">
          Không thể tải ảnh trang PDF từ chỉ mục hiện tại.
        </div>
      );
    }
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={src}
        alt={alt}
        className={className ?? "w-full h-auto object-contain"}
        onError={() => setUnauthErrorSrc(src)}
      />
    );
  }
  const activeUrl = blobState.src === src ? blobState.url : null;
  const hasErr = blobState.src === src && blobState.err;
  if (hasErr) {
    return (
      <div className="p-4 text-center text-xs text-destructive">
        Không thể tải ảnh trang PDF (kiểm tra mật khẩu truy cập trong Cài đặt).
      </div>
    );
  }
  if (!activeUrl) {
    return (
      <div className="p-4 text-center text-xs text-muted-foreground">Đang tải ảnh trang…</div>
    );
  }
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={activeUrl} alt={alt} className={className ?? "w-full h-auto object-contain"} />
  );
}

interface CitationInspectorProps {
  citations: CitationItem[];
  activeIndex: number;
  onNavigate: (index: number) => void;
  fullContent?: string;
  pageImageUrl?: string | null;
  tabularPreview?: TabularPreviewResponse | null;
  previewEvaluation?: CitationPreviewEvaluation | null;
  ambiguityNotice?: string | null;
  onClose: () => void;
}

export function CitationInspector({
  citations,
  activeIndex,
  onNavigate,
  fullContent,
  pageImageUrl,
  tabularPreview,
  previewEvaluation,
  ambiguityNotice,
  onClose,
}: CitationInspectorProps) {
  const [expandedImage, setExpandedImage] = useState(false);
  const [lightboxOpen, setLightboxOpen] = useState(false);
  const [lightboxZoom, setLightboxZoom] = useState<number>(1);
  const [showEmptyColsOverride, setShowEmptyColsOverride] = useState<boolean | null>(null);

  const citation = citations[activeIndex] ?? null;

  useEffect(() => {
    if (!citation) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (lightboxOpen) {
          setLightboxOpen(false);
        } else {
          onClose();
        }
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [citation, lightboxOpen, onClose]);

  if (!citation) return null;

  const effectiveEval = previewEvaluation ?? BEST_EFFORT_UNVERIFIED_EVALUATION;
  const resolvedImageUrl = effectiveEval.allowPageImagePreview
    ? (effectiveEval.resolvedPageImageUrl ?? pageImageUrl ?? citation.page_image_url ?? null)
    : null;
  const activeTabularPreview = effectiveEval.allowTabularPreview
    ? (effectiveEval.resolvedTabularPreview ?? tabularPreview ?? null)
    : null;
  const activeContent =
    effectiveEval.allowChunkPreview || effectiveEval.allowStoredContentPreview
      ? (effectiveEval.resolvedContent ?? fullContent ?? citation.content ?? citation.excerpt ?? null)
      : null;
  const isUnverifiedLocked =
    effectiveEval.status === "unverified" || effectiveEval.status === "auth_required";
  const hasMultiple = citations.length > 1;

  const allTabCols = activeTabularPreview?.columns ?? [];
  const defaultShowEmpty = allTabCols.length <= 10;
  const showEmptyCols = showEmptyColsOverride ?? defaultShowEmpty;
  const visibleTabCols =
    activeTabularPreview && !showEmptyCols
      ? allTabCols.filter(
          (col) =>
            col === "row_index" ||
            activeTabularPreview.rows.some((r) => String(r[col] ?? "").trim() !== "")
        )
      : allTabCols;

  return (
    <>
      <aside
        className={cn(
          "fixed inset-0 z-50 flex h-full w-full shrink-0 flex-col border-l border-border bg-card transition-all md:static md:z-auto",
          expandedImage ? "md:w-[560px]" : "md:w-80 lg:w-[400px]"
        )}
      >
        <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-border">
          <div className="flex items-center gap-2 min-w-0">
            {citation.source_type === "tabular" ? (
              <Table2 className="h-4 w-4 text-primary shrink-0" />
            ) : (
              <FileText className="h-4 w-4 text-primary shrink-0" />
            )}
            <span className="text-sm font-semibold truncate">
              {hasMultiple
                ? `Nguồn ${activeIndex + 1} / ${citations.length}`
                : "Chi tiết nguồn trích dẫn"}
            </span>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            {hasMultiple && (
              <>
                <Button
                  variant="ghost"
                  size="icon"
                  className="h-11 w-11 md:h-8 md:w-8"
                  disabled={activeIndex <= 0}
                  onClick={() => onNavigate(activeIndex - 1)}
                  title="Nguồn trước"
                  aria-label="Nguồn trước"
                >
                  <ChevronLeft className="h-4 w-4" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  className="h-11 w-11 md:h-8 md:w-8"
                  disabled={activeIndex >= citations.length - 1}
                  onClick={() => onNavigate(activeIndex + 1)}
                  title="Nguồn tiếp theo"
                  aria-label="Nguồn tiếp theo"
                >
                  <ChevronRight className="h-4 w-4" />
                </Button>
              </>
            )}
            <Button
              variant="ghost"
              size="icon"
              className="h-11 w-11 md:h-8 md:w-8"
              onClick={onClose}
              aria-label="Đóng chi tiết nguồn"
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-3 text-xs">
          <div
            role={
              effectiveEval.bannerKind === "warning" || effectiveEval.bannerKind === "error"
                ? "alert"
                : "status"
            }
            data-testid="citation-verification-banner"
            data-preview-status={effectiveEval.status}
            className={cn(
              "flex items-start gap-2 rounded-md border p-2.5",
              effectiveEval.bannerKind === "error"
                ? "border-destructive/40 bg-destructive/10 text-destructive"
                : effectiveEval.bannerKind === "warning"
                  ? "border-warn/40 bg-warn-tint text-warn-deep"
                  : "border-border bg-muted/40 text-muted-foreground"
            )}
          >
            {effectiveEval.status === "verifying" ? (
              <Loader2 className="h-4 w-4 shrink-0 mt-0.5 animate-spin" />
            ) : effectiveEval.bannerKind === "warning" || effectiveEval.bannerKind === "error" ? (
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
            ) : (
              <Info className="h-4 w-4 shrink-0 mt-0.5" />
            )}
            <div className="space-y-0.5 min-w-0">
              <div className="font-semibold text-foreground">{effectiveEval.bannerTitle}</div>
              <p className="leading-snug">{effectiveEval.bannerDetail}</p>
            </div>
          </div>

          {ambiguityNotice && (
            <div
              role="status"
              className="flex items-start gap-2 rounded-md border border-warn/40 bg-warn-tint p-2.5 text-warn-deep"
            >
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{ambiguityNotice}</span>
            </div>
          )}

          <div className="space-y-1">
            <div className="font-semibold text-sm text-foreground break-words">
              {citation.title}
            </div>
            {(isUnverifiedLocked || effectiveEval.status === "verifying") && (
              <div className="text-[11px] font-medium text-muted-foreground">
                Tham chiếu đã lưu · Chưa xác minh với kho hiện tại
              </div>
            )}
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
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-muted-foreground">
                    Ảnh trang PDF gốc
                  </span>
                  <div className="flex items-center gap-1">
                    <Button
                      variant="ghost"
                      size="sm"
                      className="h-7 px-2 text-xs gap-1 hidden md:inline-flex"
                      onClick={() => setExpandedImage((v) => !v)}
                    >
                      {expandedImage ? (
                        <>
                          <Minimize2 className="h-3 w-3" /> Thu gọn
                        </>
                      ) : (
                        <>
                          <Maximize2 className="h-3 w-3" /> Mở rộng
                        </>
                      )}
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-7 px-2 text-xs gap-1"
                      onClick={() => {
                        setLightboxZoom(1);
                        setLightboxOpen(true);
                      }}
                    >
                      <ZoomIn className="h-3 w-3" /> Toàn màn hình
                    </Button>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setLightboxZoom(1);
                    setLightboxOpen(true);
                  }}
                  className="block w-full overflow-hidden rounded-md border border-border bg-background cursor-zoom-in"
                  title="Bấm để xem toàn màn hình"
                >
                  <AuthenticatedPageImg
                    src={resolvedImageUrl}
                    alt={`Trang gốc ${citation.label}`}
                  />
                </button>
              </div>
            </>
          )}

          {activeTabularPreview && activeTabularPreview.rows.length > 0 && (
            <>
              <Separator />
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-muted-foreground">
                    Bảng dữ liệu gốc ({activeTabularPreview.sheet_name})
                  </span>
                  {allTabCols.length > visibleTabCols.length || showEmptyColsOverride === true ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="h-6 px-2 text-[11px]"
                      onClick={() => setShowEmptyColsOverride(!showEmptyCols)}
                    >
                      {showEmptyCols
                        ? "Ẩn cột trống"
                        : `Hiện đủ ${allTabCols.length} cột`}
                    </Button>
                  ) : null}
                </div>
                <div className="max-h-72 overflow-auto rounded-md border border-border bg-background">
                  <table className="w-full border-collapse text-xs">
                    <thead className="bg-muted/70 sticky top-0">
                      <tr>
                        {visibleTabCols.map((col) => {
                          const displayHeader = activeTabularPreview.column_headers?.[col] || col;
                          return (
                            <th
                              key={col}
                              title={col}
                              className="border-b border-border px-2.5 py-1.5 text-left font-semibold whitespace-nowrap"
                            >
                              {displayHeader}
                            </th>
                          );
                        })}
                      </tr>
                    </thead>
                    <tbody>
                      {activeTabularPreview.rows.map((row, rIdx) => {
                        const isHit =
                          activeTabularPreview.highlight_row !== null &&
                          Number(row.row_index) === activeTabularPreview.highlight_row;
                        return (
                          <tr
                            key={rIdx}
                            className={cn(
                              "border-b border-border/60 last:border-b-0",
                              isHit && "bg-fern-tint font-medium"
                            )}
                          >
                            {visibleTabCols.map((col) => (
                              <td key={col} className="px-2.5 py-1.5 align-top whitespace-nowrap">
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

          {activeContent !== null ? (
            <div className="space-y-1.5">
              <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                {citation.source_type === "tabular" && <Table2 className="h-3.5 w-3.5" />}
                <span>{citation.source_type === "tabular" ? "Dữ liệu dòng trích dẫn" : "Nội dung đoạn trích"}</span>
              </div>
              {citation.source_type === "tabular" ? (
                <div className="max-h-80 overflow-auto rounded-lg border border-border bg-muted/20 p-3 font-mono text-[11px] leading-5 text-foreground whitespace-pre-wrap break-words">
                  {formatTabularCitation(activeContent)}
                </div>
              ) : (
                <div className="prose prose-sm dark:prose-invert max-w-none rounded-md border border-border bg-background p-3 text-sm leading-relaxed break-words">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{activeContent}</ReactMarkdown>
                </div>
              )}
            </div>
          ) : (
            <div
              data-testid="citation-preview-blocked"
              className="rounded-md border border-dashed border-border bg-muted/20 p-3.5 text-xs text-muted-foreground space-y-1.5"
            >
              <div className="flex items-center gap-1.5 font-medium text-foreground">
                {effectiveEval.status === "verifying" ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin shrink-0" />
                ) : (
                  <Lock className="h-3.5 w-3.5 shrink-0" />
                )}
                <span>
                  {effectiveEval.status === "verifying"
                    ? "Đang kiểm tra bản xem trước nguồn…"
                    : "Bản xem trước tham khảo"}
                </span>
              </div>
              <p className="leading-snug">
                {effectiveEval.status === "verifying"
                  ? "Đang kiểm tra nguồn; dữ liệu hiện có vẫn hiển thị để anh tự đối chiếu."
                  : "Dữ liệu hiện có trong Vault được hiển thị để anh tự kiểm tra; chưa khẳng định trùng với dữ liệu tại thời điểm câu trả lời được tạo."}
              </p>
            </div>
          )}

          <details className="rounded-md border border-border bg-muted/20 p-2.5 text-xs text-muted-foreground">
            <summary className="cursor-pointer font-medium text-foreground">
              Thông tin kỹ thuật
            </summary>
            <div className="mt-2 space-y-1.5">
              <div className="font-mono text-[11px] break-all">Đường dẫn tham chiếu: {citation.rel_path}</div>
              {!isUnverifiedLocked && effectiveEval.status !== "verifying" && citation.source_type !== "tabular" && (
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

      {lightboxOpen && resolvedImageUrl && (
        <div
          className="fixed inset-0 z-[70] flex flex-col bg-black/90 text-white"
          role="dialog"
          aria-modal="true"
          aria-label="Xem toàn màn hình ảnh trang tài liệu"
        >
          <div className="flex items-center justify-between gap-3 border-b border-white/15 px-4 py-2.5">
            <span className="truncate text-sm font-medium">{citation.label}</span>
            <div className="flex items-center gap-1.5 shrink-0">
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="h-11 w-11 md:h-8 md:w-8 text-white hover:bg-white/15"
                disabled={lightboxZoom <= 1}
                onClick={() => setLightboxZoom((z) => Math.max(1, Number((z - 0.5).toFixed(1))))}
                aria-label="Thu nhỏ ảnh"
              >
                <ZoomOut className="h-4 w-4" />
              </Button>
              <span className="w-12 text-center font-mono text-xs">
                {Math.round(lightboxZoom * 100)}%
              </span>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="h-11 w-11 md:h-8 md:w-8 text-white hover:bg-white/15"
                disabled={lightboxZoom >= 2.5}
                onClick={() => setLightboxZoom((z) => Math.min(2.5, Number((z + 0.5).toFixed(1))))}
                aria-label="Phóng to ảnh"
              >
                <ZoomIn className="h-4 w-4" />
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="h-11 w-11 md:h-8 md:w-8 text-white hover:bg-white/15"
                onClick={() => setLightboxOpen(false)}
                aria-label="Đóng xem toàn màn hình"
              >
                <X className="h-4 w-4" />
              </Button>
            </div>
          </div>
          <div
            className="flex-1 overflow-auto p-4 flex items-start justify-center"
            onClick={(e) => {
              if (e.target === e.currentTarget) setLightboxOpen(false);
            }}
          >
            <div
              className="transition-all duration-150"
              style={{ width: `${lightboxZoom * 100}%`, maxWidth: `${lightboxZoom * 920}px` }}
            >
              <AuthenticatedPageImg
                src={resolvedImageUrl}
                alt={`Toàn màn hình ${citation.label}`}
                className="w-full h-auto rounded bg-white shadow-lg"
              />
            </div>
          </div>
        </div>
      )}
    </>
  );
}
