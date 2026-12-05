import test from "node:test";
import assert from "node:assert/strict";
import {
  computeVisibleTabularColumns,
  detectSourceViewerKind,
  excelColLetter,
  formatCleanTabularText,
  transformPdfHighlightRect,
} from "../src/lib/sourceViewer.ts";

test("detectSourceViewerKind routes tabular, pdf, and document formats accurately", () => {
  assert.equal(
    detectSourceViewerKind({
      source_type: "tabular",
      chunk_id: -1,
      file_id: "f1",
      title: "BIEU THUE.xlsx",
      rel_path: "BIEU THUE.xlsx",
      collection: "root",
      label: "BIEU THUE.xlsx | Sheet1, Row 2",
      page_start: null,
      page_end: null,
      line_start: 2,
      line_end: 2,
      section_path: "Sheet Sheet1",
      excerpt: "",
      content: "",
      s1_rel: 1,
      s1_evid: 1,
      s1_contra: 0,
      is_conflict: false,
    }),
    "tabular"
  );

  assert.equal(
    detectSourceViewerKind({
      source_type: "chunk",
      chunk_id: 10,
      file_id: "f2",
      title: "QuyDinh.pdf",
      rel_path: "docs/QuyDinh.pdf",
      collection: "docs",
      label: "QuyDinh.pdf | Trang 8",
      page_start: 8,
      page_end: 8,
      line_start: null,
      line_end: null,
      section_path: "Trang 8",
      excerpt: "",
      content: "",
      s1_rel: 0.9,
      s1_evid: 0.85,
      s1_contra: 0,
      is_conflict: false,
    }),
    "pdf"
  );

  assert.equal(
    detectSourceViewerKind({
      source_type: "chunk",
      chunk_id: 11,
      file_id: "f3",
      title: "HuongDan.docx",
      rel_path: "docs/HuongDan.docx",
      collection: "docs",
      label: "HuongDan.docx | Muc 1",
      page_start: null,
      page_end: null,
      line_start: null,
      line_end: null,
      section_path: "Muc 1",
      excerpt: "",
      content: "",
      s1_rel: 0.9,
      s1_evid: 0.85,
      s1_contra: 0,
      is_conflict: false,
    }),
    "document"
  );
});

test("excelColLetter converts 0-based indices to Excel column letters", () => {
  assert.equal(excelColLetter(0), "A");
  assert.equal(excelColLetter(25), "Z");
  assert.equal(excelColLetter(26), "AA");
  assert.equal(excelColLetter(27), "AB");
});

test("computeVisibleTabularColumns excludes internal metadata and hides empty columns when requested", () => {
  const cols = ["row_index", "parent_row_index", "parent_context", "col_a", "col_b", "col_c"];
  const rows = [
    { row_index: 1, parent_row_index: null, parent_context: "Group", col_a: "HS", col_b: "", col_c: "5%" },
  ];
  assert.deepEqual(computeVisibleTabularColumns(cols, rows, true), ["col_a", "col_b", "col_c"]);
  assert.deepEqual(computeVisibleTabularColumns(cols, rows, false), ["col_a", "col_c"]);
});

test("formatCleanTabularText strips internal hierarchy and row_index lines", () => {
  const raw = "[BIEU THUE | BT2026, Dòng 3048] row_index=3048 | 3.0 > 4.0=3048.0 | Mã hàng=2513 | Thuế=0%";
  const clean = formatCleanTabularText(raw);
  assert.equal(clean, "Mã hàng=2513\nThuế=0%");
});

test("transformPdfHighlightRect converts page coords to percentage across rotations", () => {
  const b0 = transformPdfHighlightRect([100, 200, 300, 250], 1000, 1000, 0);
  assert.deepEqual(b0, { leftPct: 10, topPct: 20, widthPct: 20, heightPct: 5 });

  const b90 = transformPdfHighlightRect([100, 200, 300, 250], 1000, 800, 90);
  assert.ok(b90 !== null);
  assert.equal(Math.round(b90.leftPct * 100) / 100, 68.75);
  assert.equal(b90.topPct, 10);
});
