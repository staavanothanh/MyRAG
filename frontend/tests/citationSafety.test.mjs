import test from "node:test";
import assert from "node:assert/strict";
import {
  ApiError,
  buildHistoricalCitationPreviewPath,
  isHistoricalCitationUnverifiedError,
  myragApi,
} from "../src/lib/api.ts";
import {
  buildCitationTargetKey,
  decideCitationPreviewPolicy,
  evaluateCitationPreview,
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
    excerpt: "Doan trich snapshot...",
    content: "Noi dung snapshot da luu.",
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

function assertBestEffortPreview(ev, citation, generation = null) {
  assert.equal(ev.allowChunkPreview, true);
  assert.equal(ev.allowTabularPreview, false);
  assert.equal(ev.allowPageImagePreview, Boolean(citation.page_image_url));
  assert.equal(ev.allowStoredContentPreview, true);
  assert.equal(ev.resolvedContent, citation.content || citation.excerpt || null);
  assert.equal(ev.resolvedPageImageUrl, citation.page_image_url ?? null);
  assert.equal(ev.resolvedTabularPreview, null);
  assert.equal(ev.verifiedGeneration, generation);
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

test("live and historical origins show best-effort preview despite unverified IDs", () => {
  // Live and historical citations use the same preview path, even when IDs may be reused after Vault mutation.
  const liveChunk = makeChunkCitation({ chunk_id: 42, file_id: "file-reused-id" });
  const liveTabular = makeTabularCitation({ file_id: "file-xlsx-reused", sheet_name: "Sheet1" });

  const livePolicy = decideCitationPreviewPolicy({
    origin: "live",
    messageId: "live-msg-1",
    citationIndex: 0,
  });
  assert.equal(livePolicy.mode, "verify_via_historical_endpoint");
  assert.equal(livePolicy.targetKey, "live-msg-1::0");

  const histPolicy = decideCitationPreviewPolicy({
    origin: "historical",
    messageId: "hist-msg-1",
    citationIndex: 1,
  });
  assert.equal(histPolicy.mode, "verify_via_historical_endpoint");
  assert.equal(histPolicy.targetKey, "hist-msg-1::1");

  // Reused IDs after out-of-session re-ingest with 409/404 keep preview available with a warning.
  for (const cit of [liveChunk, liveTabular]) {
    const ev = evaluateCitationPreview({
      citation: cit,
      policy: livePolicy,
      isLoading: false,
      responseTargetKey: livePolicy.targetKey,
      error: new ApiError(
        "Không thể xác minh phiên bản nguồn của trích dẫn này; bản xem trước không khả dụng.",
        409,
        "historical_citation_unverified"
      ),
    });
    assert.equal(ev.status, "unverified");
    assert.match(ev.bannerTitle, /tham khảo/i);
    assertBestEffortPreview(ev, cit);
  }

  // Missing messageId or invalid index skips the endpoint but still shows stored citation data.
  for (const bad of [
    { messageId: "", citationIndex: 0 },
    { messageId: "msg-1", citationIndex: -1 },
    { messageId: null, citationIndex: 0 },
  ]) {
    const blocked = decideCitationPreviewPolicy({ origin: "live", ...bad });
    assert.equal(blocked.mode, "blocked");
    const ev = evaluateCitationPreview({
      citation: liveChunk,
      policy: blocked,
      isLoading: false,
    });
    assert.equal(ev.status, "unverified");
    assertBestEffortPreview(ev, liveChunk);
  }
});

test("HTTP 200 uses available content while preserving unverified status", () => {
  const chunkCit = makeChunkCitation();
  const tabCit = makeTabularCitation();
  const policy = decideCitationPreviewPolicy({
    origin: "historical",
    messageId: "hist-msg-200",
    citationIndex: 0,
  });

  // 200 carrying only verified + generation + file_id
  const metadataOnly200 = evaluateCitationPreview({
    citation: chunkCit,
    policy,
    isLoading: false,
    responseTargetKey: policy.targetKey,
    data: {
      verified: true,
      generation: "gen-99",
      file_id: chunkCit.file_id,
    },
  });
  assert.equal(metadataOnly200.status, "unverified");
  assert.match(metadataOnly200.bannerTitle, /tham khảo/i);
  assertBestEffortPreview(metadataOnly200, chunkCit, "gen-99");

  // 200 carrying content/page_image_url/tabular_preview supplies the best available preview.
  const payloadWithMedia200 = evaluateCitationPreview({
    citation: tabCit,
    policy,
    isLoading: false,
    responseTargetKey: policy.targetKey,
    data: {
      verified: true,
      generation: "gen-99",
      file_id: tabCit.file_id,
      content: "UNPROVEN_CONTENT",
      page_image_url: "/api/vault/pages/file-alpha/3",
      tabular_preview: {
        file_id: tabCit.file_id,
        sheet_name: "Sheet1",
        table_name: "t1",
        highlight_row: 2,
        columns: ["row_index"],
        rows: [{ row_index: 2 }],
      },
    },
  });
  assert.equal(payloadWithMedia200.status, "unverified");
  assert.equal(payloadWithMedia200.allowChunkPreview, true);
  assert.equal(payloadWithMedia200.allowTabularPreview, true);
  assert.equal(payloadWithMedia200.allowPageImagePreview, true);
  assert.equal(payloadWithMedia200.allowStoredContentPreview, true);
  assert.equal(payloadWithMedia200.resolvedContent, "UNPROVEN_CONTENT");
  assert.deepEqual(payloadWithMedia200.resolvedTabularPreview?.rows, [{ row_index: 2 }]);
});

test("401, 404, 409, loading, and network error keep best-effort preview available", () => {
  const cit = makeChunkCitation();
  const policy = decideCitationPreviewPolicy({
    origin: "historical",
    messageId: "hist-msg-err",
    citationIndex: 0,
  });

  const loadingEval = evaluateCitationPreview({
    citation: cit,
    policy,
    isLoading: true,
  });
  assert.equal(loadingEval.status, "verifying");
  assertBestEffortPreview(loadingEval, cit);

  const authEval = evaluateCitationPreview({
    citation: cit,
    policy,
    isLoading: false,
    responseTargetKey: policy.targetKey,
    error: new ApiError("Unauthorized", 401),
  });
  assert.equal(authEval.status, "auth_required");
  assert.equal(authEval.bannerKind, "error");
  assertBestEffortPreview(authEval, cit);

  const notFoundEval = evaluateCitationPreview({
    citation: cit,
    policy,
    isLoading: false,
    responseTargetKey: policy.targetKey,
    error: new ApiError("Not Found", 404),
  });
  assert.equal(notFoundEval.status, "unverified");
  assert.equal(notFoundEval.bannerKind, "warning");
  assertBestEffortPreview(notFoundEval, cit);

  const conflictEval = evaluateCitationPreview({
    citation: cit,
    policy,
    isLoading: false,
    responseTargetKey: policy.targetKey,
    error: new ApiError(
      "Không thể xác minh phiên bản nguồn của trích dẫn này; bản xem trước không khả dụng.",
      409,
      "historical_citation_unverified"
    ),
  });
  assert.equal(conflictEval.status, "unverified");
  assert.match(conflictEval.bannerDetail, /Không thể xác minh/);
  assertBestEffortPreview(conflictEval, cit);

  const networkEval = evaluateCitationPreview({
    citation: cit,
    policy,
    isLoading: false,
    responseTargetKey: policy.targetKey,
    error: new TypeError("Failed to fetch"),
  });
  assert.equal(networkEval.status, "unverified");
  assertBestEffortPreview(networkEval, cit);
});

test("resolve paths preserve original indices and reject missing or out-of-range indices", () => {
  const c0 = makeChunkCitation({ chunk_id: 10, label: "A | Trang 1" });
  const c1 = makeTabularCitation({ chunk_id: -1, label: "B | Sheet1, Row 2" });
  const c2 = makeChunkCitation({ chunk_id: 12, label: "A | Trang 5" });
  const original = [c0, c1, c2];

  const mapped = mapResolvedIndicesForInspector(original, [0, 2], [c0, c2]);
  assert.deepEqual(mapped.sourceIndices, [0, 2]);
  assert.equal(
    resolveInspectorSourceIndex({ sourceIndices: mapped.sourceIndices, index: 1, citationsLength: 2 }),
    2
  );

  // If BE returns mismatched or invalid indices, FE never guesses 0/1 -> target becomes blocked
  const badMapped = mapResolvedIndicesForInspector(original, [99], [c0, c2]);
  assert.deepEqual(badMapped.sourceIndices, [-1, -1]);
  const idx = resolveInspectorSourceIndex({
    sourceIndices: badMapped.sourceIndices,
    index: 0,
    citationsLength: 2,
  });
  assert.equal(idx, null);
  assert.equal(
    decideCitationPreviewPolicy({ origin: "historical", messageId: "m1", citationIndex: idx }).mode,
    "blocked"
  );
});

test("switching citations quickly aborts stale in-flight requests and ignores stale target responses", async () => {
  const cit0 = makeChunkCitation({ chunk_id: 1, label: "A | Trang 1" });
  const cit1 = makeTabularCitation({ chunk_id: -1, label: "B | Sheet1, Row 2" });
  const policy0 = decideCitationPreviewPolicy({ messageId: "m1", citationIndex: 0 });
  const policy1 = decideCitationPreviewPolicy({ messageId: "m1", citationIndex: 1 });

  // Target key mismatch guard ignores stale response from citation 0 when viewing citation 1
  const staleDuringSwitch = evaluateCitationPreview({
    citation: cit1,
    policy: policy1,
    isLoading: false,
    responseTargetKey: buildCitationTargetKey("m1", 0),
    data: { verified: true, generation: "gen-old", file_id: cit0.file_id, content: "STALE" },
  });
  assert.equal(staleDuringSwitch.status, "verifying");
  assertBestEffortPreview(staleDuringSwitch, cit1);

  // Real async fetch AbortSignal race between slow citation 0 and fast citation 1
  const originalFetch = globalThis.fetch;
  const abortedUrls = [];
  try {
    globalThis.fetch = (url, init) =>
      new Promise((resolve, reject) => {
        const signal = init?.signal;
        if (String(url).endsWith("/0/preview")) {
          if (signal?.aborted) {
            abortedUrls.push(String(url));
            reject(Object.assign(new Error("Aborted"), { name: "AbortError" }));
            return;
          }
          signal?.addEventListener("abort", () => {
            abortedUrls.push(String(url));
            reject(Object.assign(new Error("Aborted"), { name: "AbortError" }));
          });
          // Never resolves unless aborted to simulate slow in-flight request
          return;
        }
        resolve(
          new Response(
            JSON.stringify({
              detail:
                "Không thể xác minh phiên bản nguồn của trích dẫn này; bản xem trước không khả dụng.",
              error_code: "historical_citation_unverified",
            }),
            { status: 409, headers: { "Content-Type": "application/json" } }
          )
        );
      });

    const ac0 = new AbortController();
    const ac1 = new AbortController();

    const p0 = myragApi.getHistoricalCitationPreview("m1", 0, { signal: ac0.signal });
    // User switches rapidly to citation 1 before citation 0 settles
    ac0.abort();
    const p1 = myragApi.getHistoricalCitationPreview("m1", 1, { signal: ac1.signal });

    await assert.rejects(p0, (err) => err?.name === "AbortError");
    await assert.rejects(
      p1,
      (err) =>
        err instanceof ApiError &&
        err.status === 409 &&
        isHistoricalCitationUnverifiedError(err)
    );
    assert.equal(abortedUrls.length, 1);
    assert.match(abortedUrls[0], /\/historical-citations\/m1\/0\/preview$/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("resolveCitation forwards AbortSignal and rejects cleanly when aborted on navigation", async () => {
  const originalFetch = globalThis.fetch;
  let sawAbort = false;
  try {
    globalThis.fetch = (_url, init) =>
      new Promise((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          sawAbort = true;
          reject(Object.assign(new Error("Aborted"), { name: "AbortError" }));
        });
      });

    const ac = new AbortController();
    const req = myragApi.resolveCitation("TaiLieuA.pdf | Trang 3", [makeChunkCitation()], {
      signal: ac.signal,
    });
    ac.abort();
    await assert.rejects(req, (err) => err?.name === "AbortError");
    assert.equal(sawAbort, true);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
