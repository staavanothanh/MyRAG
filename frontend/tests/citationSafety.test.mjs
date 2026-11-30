import test from "node:test";
import assert from "node:assert/strict";
import {
  ApiError,
  buildHistoricalCitationPreviewPath,
  isHistoricalCitationUnverifiedError,
  myragApi,
} from "../src/lib/api.ts";
import {
  decideCitationPreviewPolicy,
  evaluateHistoricalPreview,
  evaluateLivePreview,
  isLiveTurnMessageEligible,
  mapResolvedIndicesForInspector,
  resolveInspectorSourceIndex,
} from "../src/lib/citationSafety.ts";

function makeChunkCitation(overrides = {}) {
  return {
    source_type: "chunk",
    chunk_id: 42,
    file_id: "file-alpha",
    title: "TaiLieuA.pdf",
    rel_path: "docs/TaiLieuA.pdf",
    collection: "docs",
    label: "TaiLieuA.pdf | Trang 3",
    page_start: 3,
    page_end: 3,
    line_start: null,
    line_end: null,
    section_path: "Muc 1",
    page_image_url: "/api/vault/pages/file-alpha/3",
    sheet_name: null,
    row_index: null,
    excerpt: "Doan trich snapshot cu...",
    content: "Noi dung snapshot da luu trong chat_messages.",
    s1_rel: 0.91,
    s1_evid: 0.88,
    s1_contra: 0.02,
    is_conflict: false,
    ...overrides,
  };
}

function makeTabularCitation(overrides = {}) {
  return {
    source_type: "tabular",
    chunk_id: -1,
    file_id: "file-xlsx",
    title: "BangGia.xlsx",
    rel_path: "sheets/BangGia.xlsx",
    collection: "sheets",
    label: "BangGia.xlsx | Sheet1, Row 2",
    page_start: null,
    page_end: null,
    line_start: 2,
    line_end: 2,
    section_path: "Sheet Sheet1",
    page_image_url: null,
    sheet_name: "Sheet1",
    row_index: 2,
    excerpt: "Hang A | 100",
    content: "Hang A | 100",
    s1_rel: 1,
    s1_evid: 1,
    s1_contra: 0,
    is_conflict: false,
    ...overrides,
  };
}

test("buildHistoricalCitationPreviewPath validates messageId and non-negative integer index", () => {
  assert.equal(
    buildHistoricalCitationPreviewPath("msg-123", 0),
    "/api/vault/historical-citations/msg-123/0/preview"
  );
  assert.equal(
    buildHistoricalCitationPreviewPath("msg/with spaces", 2),
    "/api/vault/historical-citations/msg%2Fwith%20spaces/2/preview"
  );
  assert.equal(buildHistoricalCitationPreviewPath("", 0), null);
  assert.equal(buildHistoricalCitationPreviewPath("   ", 0), null);
  assert.equal(buildHistoricalCitationPreviewPath("msg-123", -1), null);
  assert.equal(buildHistoricalCitationPreviewPath("msg-123", 1.5), null);
});

test("myragApi.getHistoricalCitationPreview fails closed on invalid input and propagates 409/401", async () => {
  const originalFetch = globalThis.fetch;
  let fetchCount = 0;

  try {
    globalThis.fetch = async (url) => {
      fetchCount += 1;
      if (String(url).includes("auth-msg")) {
        return new Response(JSON.stringify({ detail: "Unauthorized" }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(
        JSON.stringify({
          detail: "Không thể xác minh phiên bản nguồn của trích dẫn này; bản xem trước không khả dụng.",
          error_code: "historical_citation_unverified",
        }),
        { status: 409, headers: { "Content-Type": "application/json" } }
      );
    };

    await assert.rejects(
      () => myragApi.getHistoricalCitationPreview("", 0),
      (err) => err instanceof ApiError && err.errorCode === "historical_citation_unverified"
    );
    await assert.rejects(
      () => myragApi.getHistoricalCitationPreview("msg-1", -1),
      (err) => err instanceof ApiError && err.status === 400
    );
    assert.equal(fetchCount, 0);

    await assert.rejects(
      () => myragApi.getHistoricalCitationPreview("legacy", 0),
      (err) =>
        err instanceof ApiError &&
        err.status === 409 &&
        err.errorCode === "historical_citation_unverified" &&
        isHistoricalCitationUnverifiedError(err)
    );
    assert.equal(fetchCount, 1);

    await assert.rejects(
      () => myragApi.getHistoricalCitationPreview("auth-msg", 1),
      (err) => err instanceof ApiError && err.status === 401 && !isHistoricalCitationUnverifiedError(err)
    );
    assert.equal(fetchCount, 2);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("historical messages never take live preview path and missing ID/index blocks fail-closed", () => {
  const token = "gen-1|2026-11-30T11:00:00Z|job-1:1|0";
  const liveTokens = { "live-msg": token };

  assert.equal(
    isLiveTurnMessageEligible({
      messageId: "live-msg",
      liveTurnTokens: liveTokens,
      currentGenerationToken: token,
      hasPendingVaultChanges: false,
    }),
    true
  );
  // Vault sync/generation change invalidates live eligibility -> falls back to historical fail-closed
  assert.equal(
    isLiveTurnMessageEligible({
      messageId: "live-msg",
      liveTurnTokens: liveTokens,
      currentGenerationToken: "gen-2|2026-11-30T11:05:00Z|job-2:1|0",
      hasPendingVaultChanges: false,
    }),
    false
  );
  // Pending unindexed vault edits also invalidate live eligibility
  assert.equal(
    isLiveTurnMessageEligible({
      messageId: "live-msg",
      liveTurnTokens: liveTokens,
      currentGenerationToken: token,
      hasPendingVaultChanges: true,
    }),
    false
  );
  // Reloaded persisted historical message not in liveTurnTokens
  assert.equal(
    isLiveTurnMessageEligible({
      messageId: "old-db-msg",
      liveTurnTokens: liveTokens,
      currentGenerationToken: token,
      hasPendingVaultChanges: false,
    }),
    false
  );

  const histPolicy = decideCitationPreviewPolicy({
    origin: "historical",
    messageId: "old-db-msg",
    citationIndex: 2,
    isLiveEligible: false,
  });
  assert.equal(histPolicy.mode, "historical");
  assert.equal(histPolicy.historicalMessageId, "old-db-msg");
  assert.equal(histPolicy.historicalCitationIndex, 2);

  const missingMsgPolicy = decideCitationPreviewPolicy({
    origin: "historical",
    messageId: "",
    citationIndex: 0,
    isLiveEligible: false,
  });
  assert.equal(missingMsgPolicy.mode, "blocked");

  const invalidIdxPolicy = decideCitationPreviewPolicy({
    origin: "historical",
    messageId: "old-db-msg",
    citationIndex: -1,
    isLiveEligible: false,
  });
  assert.equal(invalidIdxPolicy.mode, "blocked");
});

test("ambiguous citation resolution preserves original citations array indices", () => {
  const c0 = makeChunkCitation({ chunk_id: 10, label: "A | Trang 1" });
  const c1 = makeChunkCitation({ chunk_id: 11, label: "B | Trang 2" });
  const c2 = makeChunkCitation({ chunk_id: 12, label: "A | Trang 5" });
  const original = [c0, c1, c2];

  const mapped = mapResolvedIndicesForInspector(original, [0, 2], [c0, c2]);
  assert.equal(mapped.citations.length, 2);
  assert.deepEqual(mapped.sourceIndices, [0, 2]);
  assert.equal(
    resolveInspectorSourceIndex({ sourceIndices: mapped.sourceIndices, index: 1, citationsLength: 2 }),
    2
  );

  // Malformed indices never guess position 0/1
  const badMapped = mapResolvedIndicesForInspector(original, [99], [c0, c2]);
  assert.deepEqual(badMapped.sourceIndices, [-1, -1]);
  assert.equal(
    resolveInspectorSourceIndex({
      sourceIndices: badMapped.sourceIndices,
      index: 0,
      citationsLength: 2,
    }),
    null
  );
});

test("evaluateHistoricalPreview blocks chunk, tabular, page image, and stored excerpt on 409, 404, 401, loading, and unverified 200", () => {
  const cit = makeChunkCitation();

  const loadingEval = evaluateHistoricalPreview({
    citation: cit,
    hasValidTarget: true,
    isLoading: true,
  });
  assert.equal(loadingEval.status, "historical_loading");
  assert.equal(loadingEval.allowChunkPreview, false);
  assert.equal(loadingEval.allowTabularPreview, false);
  assert.equal(loadingEval.allowPageImagePreview, false);
  assert.equal(loadingEval.allowStoredContentPreview, false);
  assert.equal(loadingEval.resolvedPageImageUrl, null);
  assert.equal(loadingEval.resolvedContent, null);

  const err409 = new ApiError(
    "Không thể xác minh phiên bản nguồn của trích dẫn này; bản xem trước không khả dụng.",
    409,
    "historical_citation_unverified"
  );
  const eval409 = evaluateHistoricalPreview({
    citation: cit,
    hasValidTarget: true,
    isLoading: false,
    error: err409,
  });
  assert.equal(eval409.status, "historical_unverified");
  assert.equal(eval409.allowChunkPreview, false);
  assert.equal(eval409.allowTabularPreview, false);
  assert.equal(eval409.allowPageImagePreview, false);
  assert.equal(eval409.allowStoredContentPreview, false);
  assert.equal(eval409.resolvedContent, null);
  assert.equal(eval409.resolvedPageImageUrl, null);
  assert.equal(eval409.resolvedTabularPreview, null);

  // 404 when server lacks historical route MUST NOT fall back to live or stored content
  const eval404 = evaluateHistoricalPreview({
    citation: cit,
    hasValidTarget: true,
    isLoading: false,
    error: new ApiError("Not Found", 404),
  });
  assert.equal(eval404.status, "historical_unverified");
  assert.equal(eval404.allowChunkPreview, false);
  assert.equal(eval404.allowPageImagePreview, false);
  assert.equal(eval404.allowStoredContentPreview, false);

  const eval401 = evaluateHistoricalPreview({
    citation: cit,
    hasValidTarget: true,
    isLoading: false,
    error: new ApiError("Unauthorized", 401),
  });
  assert.equal(eval401.status, "historical_auth_required");
  assert.equal(eval401.allowChunkPreview, false);
  assert.equal(eval401.allowPageImagePreview, false);
  assert.equal(eval401.allowStoredContentPreview, false);

  // Even a 200 payload missing explicit verified+generation or mismatched file_id stays fail-closed
  const evalFake200 = evaluateHistoricalPreview({
    citation: cit,
    hasValidTarget: true,
    isLoading: false,
    data: { verified: false, generation: "gen-1", content: "leaked" },
  });
  assert.equal(evalFake200.status, "historical_unverified");
  assert.equal(evalFake200.resolvedContent, null);

  const evalMismatch200 = evaluateHistoricalPreview({
    citation: cit,
    hasValidTarget: true,
    isLoading: false,
    data: { verified: true, generation: "gen-2", file_id: "other-file", content: "wrong file" },
  });
  assert.equal(evalMismatch200.status, "historical_unverified");
  assert.equal(evalMismatch200.resolvedContent, null);

  // Valid verified 200 contract unlocks only server-supplied verified fields
  const evalVerified200 = evaluateHistoricalPreview({
    citation: cit,
    hasValidTarget: true,
    isLoading: false,
    data: {
      verified: true,
      generation: "gen-42",
      file_id: "file-alpha",
      content: "Verified snapshot content",
      page_image_url: "/api/vault/pages/file-alpha/3?gen=gen-42",
    },
  });
  assert.equal(evalVerified200.status, "historical_verified");
  assert.equal(evalVerified200.verifiedGeneration, "gen-42");
  assert.equal(evalVerified200.allowChunkPreview, true);
  assert.equal(evalVerified200.allowPageImagePreview, true);
  assert.equal(evalVerified200.resolvedContent, "Verified snapshot content");
  assert.equal(evalVerified200.resolvedPageImageUrl, "/api/vault/pages/file-alpha/3?gen=gen-42");
});

test("evaluateLivePreview keeps compatible live behavior while blocking reused-ID mismatches and errors", () => {
  const chunkCit = makeChunkCitation();
  const okLive = evaluateLivePreview({
    citation: chunkCit,
    isChunkCitation: true,
    chunkDetail: {
      id: 42,
      file_id: "file-alpha",
      rel_path: "docs/TaiLieuA.pdf",
      title: "TaiLieuA.pdf",
      collection: "docs",
      chunk_index: 0,
      content: "Live chunk content",
      token_count: 10,
      page_start: 3,
      page_end: 3,
      section_path: "Muc 1",
      line_start: null,
      line_end: null,
      page_image_url: "/api/vault/pages/file-alpha/3",
    },
    chunkLoading: false,
    isTabularCitation: false,
    tabularLoading: false,
  });
  assert.equal(okLive.status, "live_unverified_identity");
  assert.equal(okLive.allowChunkPreview, true);
  assert.equal(okLive.allowPageImagePreview, true);
  assert.equal(okLive.resolvedContent, "Live chunk content");

  // Reused chunk_id pointing to a different file_id MUST fail closed
  const reusedChunk = evaluateLivePreview({
    citation: chunkCit,
    isChunkCitation: true,
    chunkDetail: {
      id: 42,
      file_id: "file-OTHER",
      rel_path: "docs/Other.pdf",
      title: "Other.pdf",
      collection: "docs",
      chunk_index: 0,
      content: "Wrong file content",
      token_count: 10,
      page_start: 1,
      page_end: 1,
      section_path: "",
      line_start: null,
      line_end: null,
      page_image_url: "/api/vault/pages/file-OTHER/1",
    },
    chunkLoading: false,
    isTabularCitation: false,
    tabularLoading: false,
  });
  assert.equal(reusedChunk.status, "live_mismatch_blocked");
  assert.equal(reusedChunk.allowChunkPreview, false);
  assert.equal(reusedChunk.allowPageImagePreview, false);
  assert.equal(reusedChunk.allowStoredContentPreview, false);
  assert.equal(reusedChunk.resolvedPageImageUrl, null);
  assert.equal(reusedChunk.resolvedContent, null);

  // Deleted or broken chunk lookup MUST NOT silently fall back to citation.page_image_url
  const brokenChunk = evaluateLivePreview({
    citation: chunkCit,
    isChunkCitation: true,
    chunkLoading: false,
    chunkError: new ApiError("Chunk 42 not found", 404),
    isTabularCitation: false,
    tabularLoading: false,
  });
  assert.equal(brokenChunk.status, "live_error");
  assert.equal(brokenChunk.allowPageImagePreview, false);
  assert.equal(brokenChunk.resolvedPageImageUrl, null);
  assert.equal(brokenChunk.resolvedContent, null);

  // Tabular mismatch on reused file_id/sheet_name blocks table rendering
  const tabCit = makeTabularCitation();
  const mismatchTab = evaluateLivePreview({
    citation: tabCit,
    isChunkCitation: false,
    chunkLoading: false,
    isTabularCitation: true,
    tabularPreview: {
      file_id: "file-xlsx",
      sheet_name: "WrongSheet",
      table_name: "t_wrong",
      highlight_row: 2,
      columns: ["row_index", "a"],
      rows: [{ row_index: 2, a: "tampered" }],
    },
    tabularLoading: false,
  });
  assert.equal(mismatchTab.status, "live_mismatch_blocked");
  assert.equal(mismatchTab.allowTabularPreview, false);
  assert.equal(mismatchTab.resolvedTabularPreview, null);
});
