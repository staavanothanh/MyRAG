"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, CornerDownLeft, Loader2, Table2 } from "@/components/icons/Icons8";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { myragApi, type CitationItem, type TabularPreviewResponse } from "@/lib/api";
import {
  computeVisibleTabularColumns,
  excelColLetter,
  formatCleanTabularText,
} from "@/lib/sourceViewer";
import { cn } from "@/lib/utils";

interface TabularSheetViewerProps {
  citation: CitationItem;
  initialPreview?: TabularPreviewResponse | null;
  fallbackContent?: string | null;
}

export function TabularSheetViewer({
  citation,
  initialPreview,
  fallbackContent,
}: TabularSheetViewerProps) {
  const targetSheet = citation.sheet_name || initialPreview?.sheet_name || "";
  const targetRow = citation.row_index ?? initialPreview?.target_row ?? initialPreview?.highlight_row ?? 1;
  const citationKey = `${citation.file_id}::${targetSheet}::${targetRow}`;

  const [navState, setNavState] = useState<{
    key: string;
    sheet: string;
    centerRow: number;
    jumpRow: number | null;
  }>({
    key: citationKey,
    sheet: targetSheet,
    centerRow: targetRow,
    jumpRow: null,
  });

  const activeSheet = navState.key === citationKey ? navState.sheet : targetSheet;
  const centerRow = navState.key === citationKey ? navState.centerRow : targetRow;
  const jumpRow = navState.key === citationKey ? navState.jumpRow : null;

  const [rowDraft, setRowDraft] = useState<{ key: string; val: string } | null>(null);
  const [showEmptyColsOverride, setShowEmptyColsOverride] = useState<boolean | null>(null);
  const [fetchedPreview, setFetchedPreview] = useState<{
    reqKey: string;
    data: TabularPreviewResponse | null;
    error: string | null;
  }>({ reqKey: "", data: null, error: null });

  const viewportRef = useRef<HTMLDivElement | null>(null);
  const anchorRowElRef = useRef<HTMLTableRowElement | null>(null);
  const jumpRowElRef = useRef<HTMLTableRowElement | null>(null);

  const rowDraftKey = `${citationKey}::${centerRow}`;
  const rowInput = rowDraft?.key === rowDraftKey ? rowDraft.val : String(centerRow);

  const canReuseInitial =
    Boolean(initialPreview) &&
    initialPreview!.file_id === citation.file_id &&
    initialPreview!.sheet_name === activeSheet &&
    centerRow === targetRow &&
    jumpRow === null &&
    Array.isArray(initialPreview!.available_sheets) &&
    initialPreview!.rows.length > 0;

  const reqKey = `${citation.file_id}::${activeSheet}::${centerRow}::${targetRow}`;
  const isLoading = Boolean(
    citation.file_id && activeSheet && !canReuseInitial && fetchedPreview.reqKey !== reqKey
  );

  useEffect(() => {
    if (!citation.file_id || !activeSheet || canReuseInitial) {
      return;
    }
    const ac = new AbortController();
    myragApi
      .getTabularPreview(citation.file_id, activeSheet, centerRow, {
        radius: 15,
        targetRow,
        signal: ac.signal,
      })
      .then((data) => {
        if (!ac.signal.aborted) {
          setFetchedPreview({ reqKey, data, error: null });
        }
      })
      .catch((err) => {
        if (!ac.signal.aborted) {
          const msg = err instanceof Error ? err.message : "Không tải được dữ liệu bảng.";
          setFetchedPreview({ reqKey, data: null, error: msg });
        }
      });
    return () => {
      ac.abort();
    };
  }, [activeSheet, canReuseInitial, centerRow, citation.file_id, reqKey, targetRow]);

  const activePreview = useMemo(() => {
    if (canReuseInitial) return initialPreview ?? null;
    if (fetchedPreview.reqKey === reqKey && fetchedPreview.data) return fetchedPreview.data;
    if (
      initialPreview &&
      initialPreview.file_id === citation.file_id &&
      initialPreview.sheet_name === activeSheet
    ) {
      return initialPreview;
    }
    return null;
  }, [activeSheet, canReuseInitial, citation.file_id, fetchedPreview, initialPreview, reqKey]);

  const activeError =
    fetchedPreview.reqKey === reqKey ? fetchedPreview.error : null;

  useEffect(() => {
    const vp = viewportRef.current;
    const hitEl = jumpRowElRef.current || anchorRowElRef.current;
    if (!vp || !hitEl) return;
    const frame = requestAnimationFrame(() => {
      const top = hitEl.offsetTop - Math.max(40, vp.clientHeight * 0.32);
      vp.scrollTop = Math.max(0, top);
    });
    return () => cancelAnimationFrame(frame);
  }, [activePreview, activeSheet, centerRow, jumpRow]);

  const updateNav = useCallback(
    (nextSheet: string, nextCenter: number, nextJump: number | null) => {
      setRowDraft(null);
      setNavState({
        key: citationKey,
        sheet: nextSheet,
        centerRow: Math.max(1, nextCenter),
        jumpRow: nextJump,
      });
    },
    [citationKey]
  );

  const handleGoRow = () => {
    const parsed = Number.parseInt(rowInput, 10);
    const maxR = activePreview?.total_rows && activePreview.total_rows > 0
      ? activePreview.total_rows
      : undefined;
    const bounded = Number.isFinite(parsed)
      ? Math.max(1, maxR ? Math.min(maxR, parsed) : parsed)
      : 1;
    updateNav(activeSheet, bounded, bounded);
  };

  const handlePrevWindow = () => {
    const step = 30;
    const nextR = Math.max(1, centerRow - step);
    updateNav(activeSheet, nextR, null);
  };

  const handleNextWindow = () => {
    const step = 30;
    const maxR = activePreview?.total_rows && activePreview.total_rows > 0
      ? activePreview.total_rows
      : undefined;
    const nextR = maxR ? Math.min(maxR, centerRow + step) : centerRow + step;
    updateNav(activeSheet, nextR, null);
  };

  const handleReturnTarget = () => {
    updateNav(targetSheet, targetRow, null);
  };

  const rows = useMemo(() => activePreview?.rows ?? [], [activePreview]);
  const allDataCols = useMemo(
    () => computeVisibleTabularColumns(activePreview?.columns ?? [], rows, true),
    [activePreview?.columns, rows]
  );
  const showEmptyCols = showEmptyColsOverride ?? allDataCols.length <= 10;
  const visibleCols = useMemo(
    () => computeVisibleTabularColumns(activePreview?.columns ?? [], rows, showEmptyCols),
    [activePreview?.columns, rows, showEmptyCols]
  );

  const sheets = useMemo(() => {
    const list = activePreview?.available_sheets ?? [];
    if (list.length > 0) return list;
    return activeSheet ? [activeSheet] : [];
  }, [activePreview?.available_sheets, activeSheet]);

  const totalRows = activePreview?.total_rows || 0;
  const winStart = activePreview?.window_start ?? 1;
  const winEnd = activePreview?.window_end ?? rows.length;
  const isAtTarget = activeSheet === targetSheet && centerRow === targetRow && jumpRow === null;

  const targetRowContext =
    activeSheet === targetSheet && activePreview?.row_contexts
      ? activePreview.row_contexts[String(targetRow)] || null
      : null;

  const cleanCopyText = fallbackContent ? formatCleanTabularText(fallbackContent) : "";

  return (
    <div className="flex flex-1 min-h-0 flex-col">
      {/* Sub-bar điều hướng bảng */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-card px-3 py-2 shrink-0">
        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
          <Badge variant="secondary" className="font-mono text-[11px]">
            sheet {activeSheet || "?"} · dòng {activeSheet === targetSheet ? targetRow : centerRow}
          </Badge>
          {isLoading && <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2 text-xs"
            disabled={winStart <= 1 || isLoading}
            onClick={handlePrevWindow}
          >
            <ChevronLeft className="h-3.5 w-3.5 mr-0.5" />
            Dòng trước
          </Button>
          <div className="flex items-center gap-1">
            <Input
              type="number"
              min={1}
              max={totalRows > 0 ? totalRows : undefined}
              value={rowInput}
              onChange={(e) => setRowDraft({ key: rowDraftKey, val: e.target.value })}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  handleGoRow();
                }
              }}
              aria-label="Số dòng cần tới"
              className="h-7 w-16 px-1.5 text-center font-mono text-xs"
            />
            {totalRows > 0 && (
              <span className="font-mono text-[11px] text-muted-foreground">/ {totalRows}</span>
            )}
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-7 px-2 text-xs"
            onClick={handleGoRow}
          >
            Tới dòng
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2 text-xs"
            disabled={(totalRows > 0 && winEnd >= totalRows) || isLoading}
            onClick={handleNextWindow}
          >
            Dòng sau
            <ChevronRight className="h-3.5 w-3.5 ml-0.5" />
          </Button>
          <Button
            type="button"
            variant={isAtTarget ? "ghost" : "secondary"}
            size="sm"
            className={cn(
              "h-7 px-2 text-xs gap-1",
              !isAtTarget && "border border-clay/40 bg-clay-tint text-clay-deep hover:bg-clay-tint/80"
            )}
            onClick={handleReturnTarget}
          >
            <CornerDownLeft className="h-3 w-3" />
            Về dòng đích
          </Button>
          {(allDataCols.length > visibleCols.length || showEmptyColsOverride === true) && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-[11px] text-muted-foreground"
              onClick={() => setShowEmptyColsOverride(!showEmptyCols)}
            >
              {showEmptyCols ? "Ẩn cột trống" : `Hiện đủ ${allDataCols.length} cột`}
            </Button>
          )}
        </div>
      </div>

      {/* Thanh Sheet Tabs */}
      {sheets.length > 0 && (
        <div
          className="flex items-center gap-1 overflow-x-auto border-b border-border bg-muted/40 px-3 py-1.5 shrink-0"
          role="tablist"
          aria-label="Danh sách trang tính"
        >
          {sheets.map((sh) => {
            const isActive = sh === activeSheet;
            return (
              <button
                key={sh}
                type="button"
                role="tab"
                aria-selected={isActive}
                onClick={() => {
                  const destRow = sh === targetSheet ? targetRow : 1;
                  updateNav(sh, destRow, null);
                }}
                className={cn(
                  "h-7 px-2.5 rounded border text-xs font-mono whitespace-nowrap transition-colors cursor-pointer",
                  isActive
                    ? "bg-foreground text-background border-foreground font-semibold"
                    : "bg-card text-muted-foreground border-border hover:bg-muted hover:text-foreground"
                )}
              >
                {sh}
              </button>
            );
          })}
        </div>
      )}

      {/* Breadcrumb nhóm cha nếu có */}
      {targetRowContext && (
        <div className="border-b border-border bg-muted/20 px-3 py-1 text-[11px] text-muted-foreground truncate shrink-0">
          Nhóm cha: <span className="text-foreground font-medium">{targetRowContext}</span>
        </div>
      )}

      {/* Lưới bảng tính kiểu Excel */}
      <div className="flex-1 min-h-0 overflow-hidden p-2 sm:p-3 bg-muted/25 flex flex-col gap-2">
        {activeError && !activePreview ? (
          <div className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive">
            {activeError}
          </div>
        ) : activePreview && rows.length > 0 ? (
          <div
            ref={viewportRef}
            className="flex-1 min-h-0 overflow-auto rounded-md border border-border bg-background shadow-xs"
          >
            <table className="w-full border-collapse text-xs">
              <thead className="sticky top-0 z-30">
                <tr>
                  <th className="sticky left-0 z-40 border-b border-r border-border bg-muted px-2.5 py-1.5 text-right font-mono text-[11px] font-semibold text-muted-foreground min-w-[48px]">
                    #
                  </th>
                  {visibleCols.map((col, idx) => {
                    const displayHeader = activePreview.column_headers?.[col] || col;
                    const letter = excelColLetter(idx);
                    return (
                      <th
                        key={col}
                        title={`${letter} · ${displayHeader} (${col})`}
                        className="border-b border-r border-border bg-muted px-2.5 py-1.5 text-left font-semibold whitespace-nowrap last:border-r-0"
                      >
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono text-[10px] text-muted-foreground/80">
                            {letter}
                          </span>
                          <span className="text-foreground">
                            {displayHeader !== col ? displayHeader : col}
                          </span>
                        </div>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {rows.map((row, rIdx) => {
                  const rn = Number(row.row_index ?? rIdx + 1);
                  const isAnchor = activeSheet === targetSheet && rn === targetRow;
                  const isJump = !isAnchor && jumpRow !== null && rn === jumpRow;
                  return (
                    <tr
                      key={`${activeSheet}-${rn}-${rIdx}`}
                      ref={isAnchor ? anchorRowElRef : isJump ? jumpRowElRef : undefined}
                      data-anchor={isAnchor ? "1" : undefined}
                      className={cn(
                        "border-b border-border/70 last:border-b-0 transition-colors",
                        isAnchor &&
                          "bg-clay-tint/70 dark:bg-clay-tint/25 [&>td]:border-y-2 [&>td]:border-y-clay font-medium",
                        isJump && "bg-gold-tint/70 dark:bg-gold-tint/20",
                        !isAnchor && !isJump && "hover:bg-muted/40"
                      )}
                    >
                      <td
                        className={cn(
                          "sticky left-0 z-20 border-r border-border px-2.5 py-1.5 text-right font-mono text-[11px] select-none",
                          isAnchor
                            ? "bg-clay text-white font-semibold"
                            : isJump
                              ? "bg-gold text-white font-semibold"
                              : "bg-muted/80 text-muted-foreground"
                        )}
                      >
                        {rn}
                      </td>
                      {visibleCols.map((col) => {
                        const rawVal = row[col];
                        const textVal = rawVal === null || rawVal === undefined ? "" : String(rawVal);
                        return (
                          <td
                            key={col}
                            className="border-r border-border/50 px-2.5 py-1.5 align-top whitespace-pre-wrap max-w-[380px] break-words last:border-r-0"
                          >
                            {textVal}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="flex-1 flex items-center justify-center rounded-md border border-dashed border-border bg-background p-6 text-xs text-muted-foreground">
            {isLoading
              ? "Đang tải dữ liệu trang tính…"
              : "Không có dữ liệu bảng trong khoảng dòng này."}
          </div>
        )}

        {cleanCopyText && (
          <details className="rounded-md border border-border bg-card px-3 py-2 text-xs shrink-0">
            <summary className="cursor-pointer font-medium text-muted-foreground flex items-center gap-1.5">
              <Table2 className="h-3.5 w-3.5" />
              Dữ liệu dòng trích dẫn (copy nhanh)
            </summary>
            <pre className="mt-2 max-h-36 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px] leading-5 text-foreground">
              {cleanCopyText}
            </pre>
          </details>
        )}
      </div>
    </div>
  );
}
