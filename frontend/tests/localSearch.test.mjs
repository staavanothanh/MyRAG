import test from "node:test";
import assert from "node:assert/strict";
import {
  MAX_PINNED_EVIDENCE,
  addPinnedEvidence,
  buildAvailableFileFormatOptions,
  buildLocalSearchCacheKey,
  buildPinnedStarterPrompts,
  citationToPinnedEvidence,
  createLocalSearchPreviewEvaluation,
  deriveLocalFilteredSearchResult,
  extractPinnedBadgesFromMessage,
  extractSavedSearchTurns,
  filterAndCountSessions,
  formatEvidenceLocation,
  formatFriendlySearchDuration,
  formatHitTypeBadge,
  getPinnedEvidenceKey,
  normalizeRecentSearches,
  putLocalSearchCacheEntry,
  removeLocalSearchCacheEntriesForScope,
  removePinnedEvidence,
  resolveSearchFormatQueryParams,
  searchHitToCitation,
  searchHitToPinnedEvidence,
  splitHighlightSegments,
  toPinnedEvidencePayload,
} from "../src/lib/localSearch.ts";
import { detectSourceViewerKind } from "../src/lib/sourceViewer.ts";

function makeDocHit(overrides = {}) {
  return {
    hit_id: "doc-1",
    kind: "document",
    file_id: "f-doc",
    title: "ThongTu33.pdf",
    collection: "phap-ly",
    rel_path: "phap-ly/ThongTu33.pdf",
    score: 0.92,
    snippet: "Điều 5 quy định thuế suất áp dụng theo Thông tư 33/2026.",
    matched_terms: ["điều 5", "33/2026"],
    chunk_id: 101,
    page_start: 4,
    page_end: 4,
    section_path: "Chương II · Điều 5",
    line_start: null,
    line_end: null,
    page_image_url: "/api/vault/pages/f-doc/4",
    ...overrides,
  };
}

function makeTabularHit(overrides = {}) {
  return {
    hit_id: "tab-1",
    kind: "tabular",
    file_id: "f-tab",
    title: "BieuThue.xlsx",
    collection: "bang-bieu",
    rel_path: "bang-bieu/BieuThue.xlsx",
    score: 0.88,
    snippet: "Mã hàng: 83089010 | Thuế NK: 10%",
    matched_terms: ["83089010"],
    sheet_name: "BieuThue",
    row_index: 42,
    matched_columns: ["Mã hàng"],
    row_cells: [
      { header: "Mã hàng", value: "83089010", matched: true },
      { header: "Mô tả", value: "Khóa móc kim loại", matched: false },
      { header: "Thuế NK", value: "10%", matched: false },
    ],
    parent_context: "Chương 83 · Các loại khóa và phụ kiện",
    ...overrides,
  };
}

test("splitHighlightSegments highlights Vietnamese diacritics and đ/Đ safely without HTML", () => {
  const text = "Điều 5: Đường đi 33/2026 và <script>alert(1)</script>";
  const segments = splitHighlightSegments(text, ["dieu 5", "duong", "33/2026"]);
  assert.equal(
    segments.map((s) => s.text).join(""),
    text
  );
  const matched = segments.filter((s) => s.matched).map((s) => s.text);
  assert.deepEqual(matched, ["Điều 5", "Đường", "33/2026"]);
  assert.ok(segments.every((s) => typeof s.text === "string" && typeof s.matched === "boolean"));
});

test("splitHighlightSegments merges overlapping terms and handles regex special characters", () => {
  const text = "Mã (111-15-9) theo quy định.";
  const segments = splitHighlightSegments(text, ["(111-15-9)", "111-15-9", "quy dinh"]);
  assert.equal(segments.map((s) => s.text).join(""), text);
  assert.deepEqual(
    segments.filter((s) => s.matched).map((s) => s.text),
    ["(111-15-9)", "quy định"]
  );
});

test("searchHitToCitation maps document and tabular hits for Unified Source Workbench", () => {
  const docCit = searchHitToCitation(makeDocHit());
  assert.equal(docCit.source_type, "chunk");
  assert.equal(docCit.chunk_id, 101);
  assert.equal(docCit.page_start, 4);
  assert.equal(detectSourceViewerKind(docCit), "pdf");

  const tabCit = searchHitToCitation(makeTabularHit());
  assert.equal(tabCit.source_type, "tabular");
  assert.equal(tabCit.sheet_name, "BieuThue");
  assert.equal(tabCit.row_index, 42);
  assert.equal(detectSourceViewerKind(tabCit), "tabular");

  const previewEval = createLocalSearchPreviewEvaluation(tabCit);
  assert.equal(previewEval.allowTabularPreview, true);
  assert.equal(previewEval.isVaultVerified, true);
  assert.equal(previewEval.isLocalSearchPreview, true);

  assert.equal(
    formatEvidenceLocation({ kind: "document", page_start: 2, page_end: 5 }),
    "Trang 2–5"
  );
  assert.equal(
    formatEvidenceLocation({ kind: "document", line_start: 10, line_end: 12 }),
    "Dòng 10–12"
  );
  assert.equal(
    formatEvidenceLocation({ kind: "tabular", sheet_name: "Rates", row_index: 7 }),
    "Rates · Dòng 7"
  );
});

test("addPinnedEvidence deduplicates and enforces max 12 cap; payload strips UI metadata", () => {
  const items = [];
  for (let i = 1; i <= 15; i += 1) {
    items.push(
      searchHitToPinnedEvidence(
        makeDocHit({ hit_id: `h-${i}`, chunk_id: i, file_id: `f-${i}` })
      )
    );
  }
  const duplicate = searchHitToPinnedEvidence(
    makeDocHit({ hit_id: "h-dup", chunk_id: 1, file_id: "f-1" })
  );

  const first = addPinnedEvidence([], [items[0], duplicate, ...items.slice(1)]);
  assert.equal(first.items.length, MAX_PINNED_EVIDENCE);
  assert.equal(first.addedCount, 12);
  assert.equal(first.truncatedCount, 3);

  const key0 = getPinnedEvidenceKey(items[0].ref);
  const afterRemove = removePinnedEvidence(first.items, key0);
  assert.equal(afterRemove.length, 11);

  const payload = toPinnedEvidencePayload([
    searchHitToPinnedEvidence(makeDocHit()),
    searchHitToPinnedEvidence(makeTabularHit()),
  ]);
  assert.deepEqual(payload, [
    { kind: "document", file_id: "f-doc", chunk_id: 101 },
    { kind: "tabular", file_id: "f-tab", sheet_name: "BieuThue", row_index: 42 },
  ]);
});

test("citationToPinnedEvidence converts inspector citation cleanly", () => {
  const docCit = searchHitToCitation(makeDocHit());
  const pinnedDoc = citationToPinnedEvidence(docCit);
  assert.ok(pinnedDoc);
  assert.equal(pinnedDoc.ref.kind, "document");
  assert.equal(pinnedDoc.ref.chunk_id, 101);

  const tabCit = searchHitToCitation(makeTabularHit());
  const pinnedTab = citationToPinnedEvidence(tabCit);
  assert.ok(pinnedTab);
  assert.equal(pinnedTab.ref.kind, "tabular");
  assert.equal(pinnedTab.ref.sheet_name, "BieuThue");
  assert.equal(pinnedTab.ref.row_index, 42);
});

test("filterAndCountSessions separates chat (including legacy undefined) and search sessions", () => {
  const sessions = [
    { id: "s1", title: "Hỏi thuế nhập khẩu", collections: [], created_at: "", updated_at: "" },
    {
      id: "s2",
      title: "83089010",
      mode: "search",
      collections: [],
      created_at: "",
      updated_at: "",
    },
    {
      id: "s3",
      title: "Phân tích rủi ro hợp đồng",
      mode: "chat",
      collections: [],
      created_at: "",
      updated_at: "",
    },
  ];

  const allRes = filterAndCountSessions(sessions, "all", "");
  assert.deepEqual(allRes.counts, { all: 3, chat: 2, search: 1 });
  assert.equal(allRes.filtered.length, 3);

  const searchRes = filterAndCountSessions(sessions, "search", "");
  assert.deepEqual(searchRes.filtered.map((s) => s.id), ["s2"]);

  const chatRes = filterAndCountSessions(sessions, "chat", "thuế");
  assert.deepEqual(chatRes.counts, { all: 1, chat: 1, search: 0 });
  assert.deepEqual(chatRes.filtered.map((s) => s.id), ["s1"]);
});

test("formatFriendlySearchDuration never prints technical ms jargon", () => {
  assert.equal(formatFriendlySearchDuration(38), "tức thì");
  assert.equal(formatFriendlySearchDuration(420), "dưới 1 giây");
  assert.equal(formatFriendlySearchDuration(1800), "khoảng 2 giây");
  assert.ok(!formatFriendlySearchDuration(420).includes("ms"));
});

test("normalizeRecentSearches deduplicates case-insensitively and caps at 6", () => {
  const base = ["83089010", "Thông tư 33", "HS 0101", "Mục 4", "Phụ lục II", "Điều 12"];
  const next = normalizeRecentSearches(base, "thông tư 33");
  assert.equal(next.length, 6);
  assert.equal(next[0], "thông tư 33");
  assert.equal(next.filter((x) => x.toLowerCase() === "thông tư 33").length, 1);

  const overflow = normalizeRecentSearches(base, "Mã mới");
  assert.equal(overflow.length, 6);
  assert.equal(overflow[0], "Mã mới");
  assert.ok(!overflow.includes("Điều 12"));
});

test("extractSavedSearchTurns and extractPinnedBadgesFromMessage parse persisted metadata", () => {
  const messages = [
    {
      id: "m1",
      session_id: "s-search",
      role: "user",
      content: "83089010",
      citations: [],
      metadata: {
        entry_kind: "local_search",
        query: "83089010",
        matched_terms: ["83089010"],
        elapsed_ms: 45,
        engine: "local_fts_duckdb",
        source_kind: "tabular",
        counts: { all: 1, tabular: 1, document: 0 },
        results: [makeTabularHit()],
      },
      created_at: "2026-12-08T10:00:00Z",
    },
    {
      id: "m2",
      session_id: "s-chat",
      role: "user",
      content: "Tính thuế cho dòng này",
      citations: [],
      metadata: {
        pinned_evidence: [
          {
            kind: "tabular",
            file_id: "f-tab",
            title: "BieuThue.xlsx",
            sheet_name: "BieuThue",
            row_index: 42,
          },
          {
            kind: "document",
            file_id: "f-doc",
            title: "ThongTu33.pdf",
            page_start: 4,
          },
        ],
      },
      created_at: "2026-12-08T10:01:00Z",
    },
  ];

  const savedTurns = extractSavedSearchTurns(messages);
  assert.equal(savedTurns.length, 1);
  assert.equal(savedTurns[0].query, "83089010");
  assert.equal(savedTurns[0].sourceKind, "tabular");
  assert.equal(savedTurns[0].results.length, 1);

  const badges = extractPinnedBadgesFromMessage(messages[1]);
  assert.equal(badges.length, 2);
  assert.equal(badges[0].title, "BieuThue.xlsx");
  assert.equal(badges[0].locationLabel, "BieuThue · Dòng 42");
  assert.equal(badges[1].locationLabel, "Trang 4");

  const prompts = buildPinnedStarterPrompts([searchHitToPinnedEvidence(makeTabularHit())]);
  assert.equal(prompts.length, 3);
});

test("buildAvailableFileFormatOptions builds dynamic format pills from active vault files", () => {
  const sampleFiles = [
    {
      id: "f1",
      rel_path: "docs/a.pdf",
      title: "a.pdf",
      collection: "root",
      file_ext: ".pdf",
      file_size: 100,
      track: "track_b",
      status: "indexed",
      chunk_count: 10,
      lifecycle_status: "active",
    },
    {
      id: "f2",
      rel_path: "sheets/b.xlsx",
      title: "b.xlsx",
      collection: "root",
      file_ext: ".xlsx",
      file_size: 200,
      track: "track_a",
      status: "indexed",
      chunk_count: 1,
      lifecycle_status: "active",
    },
    {
      id: "f3",
      rel_path: "notes/c.md",
      title: "c.md",
      collection: "root",
      file_ext: ".md",
      file_size: 50,
      track: "track_c",
      status: "indexed",
      chunk_count: 2,
      lifecycle_status: "archived",
    },
  ];

  const opts = buildAvailableFileFormatOptions(sampleFiles);
  assert.deepEqual(
    opts.map((o) => o.label),
    ["Tất cả", "PDF", "Excel"]
  );

  const pdfParams = resolveSearchFormatQueryParams({
    formatId: "pdf",
    vaultFiles: sampleFiles,
    selectedFileIds: [],
  });
  assert.equal(pdfParams.sourceKind, "document");
  assert.deepEqual(pdfParams.fileIds, ["f1"]);

  const hitBadge = formatHitTypeBadge(
    makeTabularHit({ title: "BieuThue.xlsx", rel_path: "BieuThue.xlsx" })
  );
  assert.equal(hitBadge, "Excel");
});

test("deriveLocalFilteredSearchResult reuses complete or untruncated subset results locally", () => {
  const sampleFiles = [
    {
      id: "f-doc",
      rel_path: "phap-ly/ThongTu33.pdf",
      title: "ThongTu33.pdf",
      collection: "phap-ly",
      file_ext: ".pdf",
      file_size: 100,
      track: "track_b",
      status: "indexed",
      chunk_count: 10,
      lifecycle_status: "active",
    },
    {
      id: "f-tab",
      rel_path: "tariffs/BieuThue.xlsx",
      title: "BieuThue.xlsx",
      collection: "tariffs",
      file_ext: ".xlsx",
      file_size: 200,
      track: "track_a",
      status: "indexed",
      chunk_count: 1,
      lifecycle_status: "active",
    },
  ];

  // Case 1: Complete base result (all 3 hits included) -> instant local filter for both formats
  const completeBase = {
    query: "8308",
    session_id: "s1",
    matched_terms: ["8308"],
    elapsed_ms: 420,
    engine: "local_fts_duckdb",
    counts: { all: 3, tabular: 2, document: 1 },
    results: [
      makeDocHit({ hit_id: "d1" }),
      makeTabularHit({ hit_id: "t1", title: "BieuThue.xlsx", rel_path: "tariffs/BieuThue.xlsx" }),
      makeTabularHit({ hit_id: "t2", title: "BieuThue.xlsx", rel_path: "tariffs/BieuThue.xlsx", row_index: 43 }),
    ],
  };

  const pdfDerived = deriveLocalFilteredSearchResult({
    baseResult: completeBase,
    targetFormatId: "pdf",
    vaultFiles: sampleFiles,
    selectedFileIds: [],
  });
  assert.ok(pdfDerived);
  assert.equal(pdfDerived.elapsed_ms, 0);
  assert.equal(pdfDerived.counts.all, 1);
  assert.equal(pdfDerived.counts.document, 1);
  assert.equal(pdfDerived.counts.tabular, 0);
  assert.deepEqual(pdfDerived.results.map((r) => r.hit_id), ["d1"]);

  // Case 2: Truncated 40/346 base result where only 10 of 325 Excel hits fit in top 40 -> returns null
  const truncatedExcelHits = Array.from({ length: 10 }, (_, idx) =>
    makeTabularHit({
      hit_id: `t-${idx}`,
      title: "BieuThue.xlsx",
      rel_path: "tariffs/BieuThue.xlsx",
      row_index: idx + 1,
    })
  );
  const truncatedPdfHits = Array.from({ length: 21 }, (_, idx) =>
    makeDocHit({ hit_id: `d-${idx}`, chunk_id: idx + 1 })
  );
  const truncatedBase = {
    query: "dưa hấu",
    session_id: "s1",
    matched_terms: ["dưa hấu"],
    elapsed_ms: 2100,
    engine: "local_fts_duckdb",
    counts: { all: 346, tabular: 325, document: 21 },
    results: [...truncatedPdfHits, ...truncatedExcelHits].slice(0, 40),
  };

  // All 21 PDF hits are present in the top 40 -> PDF derives locally with 0 HTTP calls
  const pdfFromTruncated = deriveLocalFilteredSearchResult({
    baseResult: truncatedBase,
    targetFormatId: "pdf",
    vaultFiles: sampleFiles,
    selectedFileIds: [],
    pageLimit: 40,
  });
  assert.ok(pdfFromTruncated);
  assert.equal(pdfFromTruncated.results.length, 21);

  // Only 19 of 325 Excel hits fit in top 40 (< min(325, 40) = 40) -> returns null so backend cache serves all 40
  const excelFromTruncated = deriveLocalFilteredSearchResult({
    baseResult: truncatedBase,
    targetFormatId: "excel",
    vaultFiles: sampleFiles,
    selectedFileIds: [],
    pageLimit: 40,
  });
  assert.equal(excelFromTruncated, null);
});

test("search cache helpers normalize keys, cap entries, and invalidate by scope", () => {
  const k1 = buildLocalSearchCacheKey({
    query: "  dưa hấu  ",
    selectedFileIds: ["b", "a", "a"],
    formatId: "all",
    vaultStamp: "v1",
  });
  const k2 = buildLocalSearchCacheKey({
    query: "dưa hấu",
    selectedFileIds: ["a", "b"],
    formatId: "all",
    vaultStamp: "v1",
  });
  assert.equal(k1, k2);

  const kPdf = buildLocalSearchCacheKey({
    query: "dưa hấu",
    selectedFileIds: ["a", "b"],
    formatId: "pdf",
    vaultStamp: "v1",
  });
  const kOther = buildLocalSearchCacheKey({
    query: "xoài",
    selectedFileIds: ["a", "b"],
    formatId: "all",
    vaultStamp: "v1",
  });

  const dummyResp = {
    query: "dưa hấu",
    session_id: "s1",
    matched_terms: [],
    elapsed_ms: 10,
    engine: "local_fts_duckdb",
    counts: { all: 1, tabular: 0, document: 1 },
    results: [],
  };

  let cache = {};
  cache = putLocalSearchCacheEntry(cache, k1, dummyResp, 2);
  cache = putLocalSearchCacheEntry(cache, kPdf, dummyResp, 2);
  cache = putLocalSearchCacheEntry(cache, kOther, dummyResp, 2);
  assert.deepEqual(Object.keys(cache), [kPdf, kOther]);

  const cleaned = removeLocalSearchCacheEntriesForScope(cache, {
    query: "dưa hấu",
    selectedFileIds: ["a", "b"],
    vaultStamp: "v1",
  });
  assert.deepEqual(Object.keys(cleaned), [kOther]);
});
