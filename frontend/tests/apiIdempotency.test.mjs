import test from "node:test";
import assert from "node:assert/strict";
import {
  ApiError,
  IDEMPOTENCY_KEY_HEADER,
  MAX_IDEMPOTENCY_KEY_LENGTH,
  createIdempotencyKey,
  createVaultSyncIdempotencyController,
  isSyncOutcomeUnknownError,
  myragApi,
  normalizeIdempotencyKey,
  streamChat,
} from "../src/lib/api.ts";

function isValidBackendIdempotencyKey(value) {
  if (typeof value !== "string") return false;
  const trimmed = value.trim();
  if (!trimmed || trimmed !== value || trimmed.length > MAX_IDEMPOTENCY_KEY_LENGTH) {
    return false;
  }
  for (let i = 0; i < trimmed.length; i += 1) {
    const code = trimmed.charCodeAt(i);
    if (code < 0x20 || code === 0x7f || code > 0xff) {
      return false;
    }
  }
  return true;
}

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function getHeaderCaseInsensitive(headers, name) {
  if (!headers) return undefined;
  if (headers instanceof Headers) {
    return headers.get(name) ?? undefined;
  }
  const target = name.toLowerCase();
  if (Array.isArray(headers)) {
    const pair = headers.find(([k]) => k.toLowerCase() === target);
    return pair?.[1];
  }
  for (const [k, v] of Object.entries(headers)) {
    if (k.toLowerCase() === target) return v;
  }
  return undefined;
}

test("syncVault and startVaultSync send valid Idempotency-Key and new operations generate fresh keys", async (t) => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), init });
    if (String(url).endsWith("/api/vault/sync/start")) {
      return jsonResponse(
        {
          job_id: `job-${calls.length}`,
          status: "running",
          phase: "scanning",
          current_file: "",
          processed_files: 0,
          total_files: 0,
          detail: "",
          result: null,
          error: "",
          started_at: "2026-11-30T04:00:00Z",
          updated_at: "2026-11-30T04:00:00Z",
        },
        202
      );
    }
    return jsonResponse({
      added: 0,
      updated: 0,
      deleted: 0,
      unchanged: 1,
      skipped: 0,
      errors: [],
      duration_ms: 10,
    });
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  await myragApi.syncVault();
  await myragApi.syncVault();
  await myragApi.startVaultSync();
  await myragApi.startVaultSync();

  assert.equal(calls.length, 4);
  assert.equal(calls[0].url, "/api/vault/sync");
  assert.equal(calls[1].url, "/api/vault/sync");
  assert.equal(calls[2].url, "/api/vault/sync/start");
  assert.equal(calls[3].url, "/api/vault/sync/start");

  const keys = calls.map((c) => getHeaderCaseInsensitive(c.init?.headers, IDEMPOTENCY_KEY_HEADER));
  for (const key of keys) {
    assert.equal(isValidBackendIdempotencyKey(key), true, `Invalid key: ${String(key)}`);
  }
  assert.notEqual(keys[0], keys[1], "Separate syncVault operations must use distinct keys");
  assert.notEqual(keys[2], keys[3], "Separate startVaultSync operations must use distinct keys");
});

test("VaultSyncIdempotencyController reuses key across transient retries and allocates new key for next operation", async (t) => {
  const originalFetch = globalThis.fetch;
  const seenKeys = [];
  let attempt = 0;

  globalThis.fetch = async (_url, init) => {
    attempt += 1;
    seenKeys.push(getHeaderCaseInsensitive(init?.headers, IDEMPOTENCY_KEY_HEADER));
    if (attempt === 1) {
      throw new TypeError("NetworkError when attempting to fetch resource");
    }
    if (attempt === 2) {
      return jsonResponse({ detail: "Temporary upstream failure" }, 503);
    }
    return jsonResponse(
      {
        job_id: `job-${attempt}`,
        status: "running",
        phase: "scanning",
        current_file: "",
        processed_files: 0,
        total_files: 0,
        detail: "",
        result: null,
        error: "",
        started_at: "2026-11-30T04:00:00Z",
        updated_at: "2026-11-30T04:00:00Z",
      },
      202
    );
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const controller = createVaultSyncIdempotencyController();

  await assert.rejects(
    () => controller.execute((opts) => myragApi.startVaultSync(opts)),
    /NetworkError/
  );
  const keyAfterNetworkError = controller.peekKey();
  assert.equal(isValidBackendIdempotencyKey(keyAfterNetworkError), true);

  await assert.rejects(
    () => controller.execute((opts) => myragApi.startVaultSync(opts)),
    (err) => err instanceof ApiError && err.status === 503
  );
  assert.equal(controller.peekKey(), keyAfterNetworkError);

  const accepted = await controller.execute((opts) => myragApi.startVaultSync(opts));
  assert.equal(accepted.job_id, "job-3");
  assert.equal(controller.peekKey(), null, "Accepted operation clears pending retry key");

  await controller.execute((opts) => myragApi.startVaultSync(opts));

  assert.equal(seenKeys.length, 4);
  assert.equal(seenKeys[0], seenKeys[1]);
  assert.equal(seenKeys[1], seenKeys[2]);
  assert.notEqual(seenKeys[3], seenKeys[2], "Next operation after success must use a new key");
});

test("deterministic 409/400 rejections clear key and distinguish idempotency_key_reused from sync_outcome_unknown", async (t) => {
  const originalFetch = globalThis.fetch;
  const seenKeys = [];
  let mode = "reused";

  globalThis.fetch = async (_url, init) => {
    seenKeys.push(getHeaderCaseInsensitive(init?.headers, IDEMPOTENCY_KEY_HEADER));
    if (mode === "reused") {
      return jsonResponse(
        {
          detail: "Idempotency-Key đã được dùng với nội dung yêu cầu khác.",
          error_code: "idempotency_key_reused",
        },
        409
      );
    }
    if (mode === "unknown") {
      return jsonResponse(
        {
          detail: "Không thể xác định kết quả đồng bộ hiện tại; không tự chạy lại.",
          error_code: "sync_outcome_unknown",
        },
        409
      );
    }
    return jsonResponse({
      added: 1,
      updated: 0,
      deleted: 0,
      unchanged: 0,
      skipped: 0,
      errors: [],
      duration_ms: 5,
    });
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  const controller = createVaultSyncIdempotencyController();

  await assert.rejects(
    () => controller.execute((opts) => myragApi.syncVault(opts)),
    (err) => {
      assert.equal(err instanceof ApiError, true);
      assert.equal(err.status, 409);
      assert.equal(err.errorCode, "idempotency_key_reused");
      assert.equal(isSyncOutcomeUnknownError(err), false);
      return true;
    }
  );
  assert.equal(controller.peekKey(), null);

  mode = "unknown";
  await assert.rejects(
    () => controller.execute((opts) => myragApi.syncVault(opts)),
    (err) => {
      assert.equal(err instanceof ApiError, true);
      assert.equal(err.status, 409);
      assert.equal(err.errorCode, "sync_outcome_unknown");
      assert.equal(isSyncOutcomeUnknownError(err), true);
      return true;
    }
  );
  assert.equal(controller.peekKey(), null);

  mode = "ok";
  await controller.execute((opts) => myragApi.syncVault(opts));

  assert.equal(seenKeys.length, 3);
  assert.notEqual(seenKeys[0], seenKeys[1]);
  assert.notEqual(seenKeys[1], seenKeys[2]);
});

test("explicit retry option reuses provided key and validates backend printable 1-255 contract", async (t) => {
  const originalFetch = globalThis.fetch;
  const seenKeys = [];
  globalThis.fetch = async (_url, init) => {
    seenKeys.push(getHeaderCaseInsensitive(init?.headers, IDEMPOTENCY_KEY_HEADER));
    return jsonResponse({
      added: 0,
      updated: 0,
      deleted: 0,
      unchanged: 0,
      skipped: 0,
      errors: [],
      duration_ms: 1,
    });
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  await myragApi.syncVault({ idempotencyKey: "  op-retry-123  " });
  await myragApi.syncVault({ idempotencyKey: "op-retry-123" });
  assert.deepEqual(seenKeys, ["op-retry-123", "op-retry-123"]);

  assert.equal(normalizeIdempotencyKey("k"), "k");
  assert.equal(normalizeIdempotencyKey("a".repeat(255)), "a".repeat(255));
  assert.throws(() => normalizeIdempotencyKey(""));
  assert.throws(() => normalizeIdempotencyKey("   "));
  assert.throws(() => normalizeIdempotencyKey("a".repeat(256)));
  assert.throws(() => normalizeIdempotencyKey("bad\nkey"));
  assert.throws(() => normalizeIdempotencyKey("bad\x00key"));
  assert.throws(() => normalizeIdempotencyKey("bad\x7fkey"));
  assert.throws(() => normalizeIdempotencyKey("bad\u2603key"));

  await assert.rejects(
    () => myragApi.startVaultSync({ idempotencyKey: "invalid\nkey" }),
    /Idempotency-Key/
  );
  assert.equal(seenKeys.length, 2, "Invalid explicit key must reject before calling fetch");
});

test("createIdempotencyKey generates valid unique keys even without crypto.randomUUID", () => {
  const generated = new Set();
  for (let i = 0; i < 20; i += 1) {
    const key = createIdempotencyKey();
    assert.equal(isValidBackendIdempotencyKey(key), true);
    generated.add(key);
  }
  assert.equal(generated.size, 20);
});

test("unrelated endpoints never send Idempotency-Key header", async (t) => {
  const originalFetch = globalThis.fetch;
  const recorded = [];

  globalThis.fetch = async (url, init) => {
    recorded.push({ url: String(url), headers: init?.headers });
    if (String(url) === "/api/chat/stream") {
      return new Response('event: done\ndata: {"message_id":"m1","abstained":false}\n\n', {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      });
    }
    return jsonResponse({});
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
  });

  await myragApi.getVaultTree();
  await myragApi.getVaultInspection();
  await myragApi.inspectVault();
  await myragApi.getVaultSyncStatus();
  await myragApi.syncGDrive();
  await myragApi.scanDocsUpdate();
  await myragApi.listSessions();
  await myragApi.createSession([]);
  await myragApi.listMemories();
  await myragApi.createMemory("note");
  await streamChat({ session_id: "s1", query: "hi", collections: null }, {});

  assert.equal(recorded.length, 11);
  for (const call of recorded) {
    const header = getHeaderCaseInsensitive(call.headers, IDEMPOTENCY_KEY_HEADER);
    assert.equal(
      header,
      undefined,
      `Unrelated endpoint ${call.url} must not send Idempotency-Key`
    );
  }
});
