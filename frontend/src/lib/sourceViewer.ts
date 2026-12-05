import type { CitationItem } from "@/lib/api";

export type SourceViewerKind = "tabular" | "pdf" | "document";

export const INTERNAL_TABULAR_COLS = new Set([
  "row_index",
  "parent_row_index",
  "parent_context",
]);

export function detectSourceViewerKind(citation: CitationItem): SourceViewerKind {
  if (citation.source_type === "tabular") {
    return "tabular";
  }
  const rel = (citation.rel_path || citation.title || "").toLowerCase();
  if (rel.endsWith(".pdf") || Boolean(citation.page_image_url)) {
    return "pdf";
  }
  return "document";
}

export function excelColLetter(zeroBasedIndex: number): string {
  let n = Math.max(0, Math.floor(zeroBasedIndex));
  let label = "";
  while (true) {
    label = String.fromCharCode(65 + (n % 26)) + label;
    n = Math.floor(n / 26) - 1;
    if (n < 0) break;
  }
  return label;
}

export function computeVisibleTabularColumns(
  columns: string[],
  rows: Record<string, unknown>[],
  showEmptyCols: boolean
): string[] {
  const dataCols = columns.filter((col) => !INTERNAL_TABULAR_COLS.has(col));
  if (showEmptyCols || rows.length === 0) {
    return dataCols;
  }
  return dataCols.filter((col) =>
    rows.some((r) => String(r[col] ?? "").trim() !== "")
  );
}

export function formatCleanTabularText(content: string): string {
  const cleanedLines = content
    .replace(/^\s*\[[^\]]+\]\s*/, "")
    .replace(/\s+\|\s+/g, "\n")
    .replace(/,\s+(?=[^,\n|]{1,80}=)/g, "\n")
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => {
      if (!line) return false;
      const lower = line.toLowerCase();
      if (lower.startsWith("row_index=")) return false;
      if (lower.startsWith("parent_row_index=")) return false;
      if (lower.startsWith("parent_context=")) return false;
      if (/^\d+\.\d+\s*>\s*\d+\.\d+=/.test(line)) return false;
      return true;
    });
  return cleanedLines.join("\n");
}

export interface HighlightBoxPercent {
  leftPct: number;
  topPct: number;
  widthPct: number;
  heightPct: number;
}

export function transformPdfHighlightRect(
  rect: number[],
  pageWidth: number,
  pageHeight: number,
  rotation: number
): HighlightBoxPercent | null {
  if (!Array.isArray(rect) || rect.length < 4 || pageWidth <= 0 || pageHeight <= 0) {
    return null;
  }
  const [x0, y0, x1, y1] = rect;
  const rot = ((rotation % 360) + 360) % 360;

  let bx0 = x0;
  let by0 = y0;
  let bx1 = x1;
  let by1 = y1;
  let dispW = pageWidth;
  let dispH = pageHeight;

  if (rot === 90) {
    bx0 = pageHeight - y1;
    by0 = x0;
    bx1 = pageHeight - y0;
    by1 = x1;
    dispW = pageHeight;
    dispH = pageWidth;
  } else if (rot === 180) {
    bx0 = pageWidth - x1;
    by0 = pageHeight - y1;
    bx1 = pageWidth - x0;
    by1 = pageHeight - y0;
  } else if (rot === 270) {
    bx0 = y0;
    by0 = pageWidth - x1;
    bx1 = y1;
    by1 = pageWidth - x0;
    dispW = pageHeight;
    dispH = pageWidth;
  }

  const leftPct = Math.max(0, Math.min(100, (bx0 / dispW) * 100));
  const topPct = Math.max(0, Math.min(100, (by0 / dispH) * 100));
  const widthPct = Math.max(1, Math.min(100 - leftPct, ((bx1 - bx0) / dispW) * 100));
  const heightPct = Math.max(0.8, Math.min(100 - topPct, ((by1 - by0) / dispH) * 100));

  return { leftPct, topPct, widthPct, heightPct };
}
