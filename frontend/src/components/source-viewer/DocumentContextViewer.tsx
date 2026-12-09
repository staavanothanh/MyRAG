"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  CornerDownLeft,
  ListTree,
  Loader2,
  Type,
} from "@/components/icons/Icons8";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  myragApi,
  type ChunkContextResponse,
  type CitationItem,
  type DocumentTreeResponse,
} from "@/lib/api";
import { cn } from "@/lib/utils";

interface DocumentContextViewerProps {
  citation: CitationItem;
  resolvedContent?: string | null;
}

interface TreeNode {
  node_id: string;
  title: string;
  level: number;
  page_start?: number | null;
  line_start?: number | null;
}

function flattenTreeNodes(node: unknown, depth = 0): TreeNode[] {
  if (!node || typeof node !== "object") return [];
  const rec = node as {
    node_id?: string;
    title?: string;
    level?: number;
    page_start?: number | null;
    line_start?: number | null;
    children?: unknown[];
  };
  const out: TreeNode[] = [];
  if (rec.title && rec.node_id) {
    out.push({
      node_id: String(rec.node_id),
      title: String(rec.title),
      level: Number(rec.level ?? depth + 1),
      page_start: rec.page_start ?? null,
      line_start: rec.line_start ?? null,
    });
  }
  if (Array.isArray(rec.children)) {
    for (const child of rec.children) {
      out.push(...flattenTreeNodes(child, depth + 1));
    }
  }
  return out;
}

export function DocumentContextViewer({
  citation,
  resolvedContent,
}: DocumentContextViewerProps) {
  const citationKey = `${citation.file_id}::${citation.chunk_id}`;
  const [navState, setNavState] = useState<{
    key: string;
    centerIndex: number | undefined;
    fontSize: "sm" | "base";
    tocOpen: boolean;
  }>({
    key: citationKey,
    centerIndex: undefined,
    fontSize: "sm",
    tocOpen: false,
  });

  const centerIndex = navState.key === citationKey ? navState.centerIndex : undefined;
  const fontSize = navState.key === citationKey ? navState.fontSize : "sm";
  const tocOpen = navState.key === citationKey ? navState.tocOpen : false;

  const [ctxState, setCtxState] = useState<{
    reqKey: string;
    data: ChunkContextResponse | null;
    error: string | null;
  }>({ reqKey: "", data: null, error: null });

  const [treeState, setTreeState] = useState<{
    fileId: string;
    data: DocumentTreeResponse | null;
  }>({ fileId: "", data: null });

  const targetChunkRef = useRef<HTMLDivElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const reqKey = `${citationKey}::${centerIndex ?? "target"}`;
  const loading = Boolean(citation.chunk_id > 0 && ctxState.reqKey !== reqKey);

  useEffect(() => {
    if (!citation.chunk_id || citation.chunk_id <= 0) return;
    const ac = new AbortController();
    myragApi
      .getChunkContext(citation.chunk_id, {
        radius: 3,
        centerIndex,
        signal: ac.signal,
      })
      .then((data) => {
        if (!ac.signal.aborted) {
          setCtxState({ reqKey, data, error: null });
        }
      })
      .catch((err) => {
        if (!ac.signal.aborted) {
          const msg = err instanceof Error ? err.message : "Không tải được ngữ cảnh tài liệu.";
          setCtxState({ reqKey, data: null, error: msg });
        }
      });
    return () => {
      ac.abort();
    };
  }, [centerIndex, citation.chunk_id, reqKey]);

  useEffect(() => {
    if (!tocOpen || !citation.file_id || treeState.fileId === citation.file_id) return;
    myragApi
      .getDocumentTree(citation.file_id)
      .then((data) => setTreeState({ fileId: citation.file_id, data }))
      .catch(() => setTreeState({ fileId: citation.file_id, data: null }));
  }, [citation.file_id, tocOpen, treeState.fileId]);

  const activeCtx = ctxState.reqKey === reqKey ? ctxState.data : null;

  useEffect(() => {
    const vp = scrollRef.current;
    const el = targetChunkRef.current;
    if (!vp || !el) return;
    const frame = requestAnimationFrame(() => {
      const top = el.offsetTop - Math.max(40, vp.clientHeight * 0.25);
      vp.scrollTop = Math.max(0, top);
    });
    return () => cancelAnimationFrame(frame);
  }, [activeCtx]);

  const updateNav = (patch: Partial<Omit<typeof navState, "key">>) => {
    setNavState((prev) => {
      const base =
        prev.key === citationKey
          ? prev
          : { key: citationKey, centerIndex: undefined, fontSize: "sm" as const, tocOpen: false };
      return { ...base, ...patch };
    });
  };

  const tocNodes = useMemo(() => {
    if (treeState.fileId !== citation.file_id || !treeState.data?.tree) return [];
    const root = treeState.data.tree as { root?: unknown };
    return flattenTreeNodes(root.root ?? treeState.data.tree);
  }, [citation.file_id, treeState]);

  const isTxt = (activeCtx?.file_ext || citation.rel_path || "").toLowerCase().endsWith(".txt");
  const totalChunks = activeCtx?.total_chunks ?? 0;
  const effCenter =
    centerIndex !== undefined
      ? centerIndex
      : activeCtx?.target_chunk_index ?? 0;
  const winStart = activeCtx?.window_start ?? 0;
  const winEnd = activeCtx?.window_end ?? 0;
  const isAtTarget =
    centerIndex === undefined ||
    (activeCtx !== null && centerIndex === activeCtx.target_chunk_index);

  const fallbackText = resolvedContent || citation.content || citation.excerpt || "";

  return (
    <div className="flex flex-1 min-h-0 flex-col">
      {/* Sub-bar điều hướng tài liệu văn bản / DOCX / MD */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-card px-3 py-2 shrink-0">
        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
          <Badge variant="secondary" className="font-mono text-[11px]">
            {totalChunks > 0
              ? `đoạn ${effCenter + 1} / ${totalChunks}`
              : citation.line_start
                ? `dòng ${citation.line_start}${citation.line_end && citation.line_end !== citation.line_start ? `–${citation.line_end}` : ""}`
                : "đoạn trích"}
          </Badge>
          {citation.section_path && (
            <Badge variant="outline" className="text-[11px] max-w-[220px] truncate">
              {citation.section_path}
            </Badge>
          )}
          {loading && <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {citation.chunk_id > 0 && totalChunks > 1 && (
            <>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-7 px-2 text-xs"
                disabled={winStart <= 0 || loading}
                onClick={() => updateNav({ centerIndex: Math.max(0, effCenter - 5) })}
              >
                <ChevronLeft className="h-3.5 w-3.5 mr-0.5" />
                Đoạn trước
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-7 px-2 text-xs"
                disabled={winEnd >= totalChunks - 1 || loading}
                onClick={() =>
                  updateNav({ centerIndex: Math.min(totalChunks - 1, effCenter + 5) })
                }
              >
                Đoạn sau
                <ChevronRight className="h-3.5 w-3.5 ml-0.5" />
              </Button>
              {!isAtTarget && (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="h-7 px-2 text-xs gap-1 border border-clay/40 bg-clay-tint text-clay-deep hover:bg-clay-tint/80"
                  onClick={() => updateNav({ centerIndex: undefined })}
                >
                  <CornerDownLeft className="h-3 w-3" />
                  Về đoạn đích
                </Button>
              )}
            </>
          )}

          <Button
            type="button"
            variant={tocOpen ? "secondary" : "ghost"}
            size="sm"
            className="h-7 px-2 text-xs gap-1"
            onClick={() => updateNav({ tocOpen: !tocOpen })}
          >
            <ListTree className="h-3.5 w-3.5" />
            Mục lục
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-7 px-2 text-xs gap-1"
            onClick={() => updateNav({ fontSize: fontSize === "sm" ? "base" : "sm" })}
          >
            <Type className="h-3.5 w-3.5" />
            {fontSize === "sm" ? "100%" : "115%"}
          </Button>
        </div>
      </div>

      {/* Panel mục lục thu gọn */}
      {tocOpen && (
        <div className="border-b border-border bg-muted/30 px-3 py-2 max-h-40 overflow-y-auto shrink-0">
          {tocNodes.length === 0 ? (
            <div className="text-xs text-muted-foreground">
              Tài liệu này chưa có cây mục lục chi tiết.
            </div>
          ) : (
            <div className="space-y-0.5">
              {tocNodes.map((n) => (
                <div
                  key={n.node_id}
                  style={{ paddingLeft: `${Math.max(0, n.level - 1) * 12}px` }}
                  className="flex items-center justify-between gap-2 text-xs py-0.5 text-foreground/90"
                >
                  <span className="truncate">{n.title}</span>
                  {(n.page_start || n.line_start) && (
                    <span className="font-mono text-[10px] text-muted-foreground shrink-0">
                      {n.page_start ? `Tr.${n.page_start}` : `D.${n.line_start}`}
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Khung trang giấy đọc tài liệu */}
      <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto bg-muted/35 p-3 sm:p-4">
        <div className="mx-auto max-w-3xl rounded-md border border-border bg-background shadow-xs p-4 sm:p-5 space-y-3">
          {activeCtx && activeCtx.chunks.length > 0 ? (
            activeCtx.chunks.map((ch) => {
              const isTarget = ch.id === activeCtx.target_chunk_id;
              return (
                <div
                  key={ch.id}
                  ref={isTarget ? targetChunkRef : undefined}
                  data-anchor={isTarget ? "1" : undefined}
                  className={cn(
                    "rounded-md transition-colors",
                    isTarget
                      ? "border-l-4 border-clay bg-clay-tint/35 dark:bg-clay-tint/15 p-3.5"
                      : "px-2 py-1.5 opacity-85 hover:opacity-100"
                  )}
                >
                  <div className="mb-1.5 flex flex-wrap items-center justify-between gap-1.5 text-[11px] text-muted-foreground">
                    <span className="font-medium truncate">
                      {ch.section_path || `Đoạn #${ch.chunk_index + 1}`}
                    </span>
                    <div className="flex items-center gap-1.5 shrink-0 font-mono">
                      {ch.line_start !== null && (
                        <span>
                          Dòng {ch.line_start}
                          {ch.line_end && ch.line_end !== ch.line_start ? `–${ch.line_end}` : ""}
                        </span>
                      )}
                      {isTarget && (
                        <Badge className="h-4 px-1.5 text-[10px] bg-clay text-white hover:bg-clay">
                          Trích dẫn đích
                        </Badge>
                      )}
                    </div>
                  </div>

                  {isTxt ? (
                    <pre
                      className={cn(
                        "whitespace-pre-wrap break-words font-mono leading-relaxed text-foreground",
                        fontSize === "base" ? "text-sm" : "text-xs"
                      )}
                    >
                      {ch.content}
                    </pre>
                  ) : (
                    <div
                      className={cn(
                        "prose dark:prose-invert max-w-none break-words leading-relaxed",
                        fontSize === "base" ? "prose-base" : "prose-sm"
                      )}
                    >
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{ch.content}</ReactMarkdown>
                    </div>
                  )}
                </div>
              );
            })
          ) : (
            <div className="border-l-4 border-clay bg-clay-tint/35 dark:bg-clay-tint/15 rounded-r-md p-3.5">
              {isTxt ? (
                <pre
                  className={cn(
                    "whitespace-pre-wrap break-words font-mono leading-relaxed text-foreground",
                    fontSize === "base" ? "text-sm" : "text-xs"
                  )}
                >
                  {fallbackText}
                </pre>
              ) : (
                <div
                  className={cn(
                    "prose dark:prose-invert max-w-none break-words leading-relaxed",
                    fontSize === "base" ? "prose-base" : "prose-sm"
                  )}
                >
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{fallbackText}</ReactMarkdown>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
