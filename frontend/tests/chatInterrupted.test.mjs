import test from "node:test";
import assert from "node:assert/strict";
import { ChatStreamInterruptedError, streamChat } from "../src/lib/api.ts";
import {
  MANUAL_RETRY_COST_NOTICE,
  classifyStreamFailure,
  getInterruptedTurnCopy,
  resolveInterruptedTurnForSession,
} from "../src/lib/chatInterrupted.ts";

function sseResponse(chunks, status = 200) {
  const encoder = new TextEncoder();
  const stream = new ReadableStream({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk));
      }
      controller.close();
    },
  });
  return new Response(stream, {
    status,
    headers: { "Content-Type": "text/event-stream" },
  });
}

test("streamChat issues a single request and rejects with premature_end when stream closes without done", async () => {
  const originalFetch = globalThis.fetch;
  let fetchCalls = 0;
  let receivedTokens = "";

  try {
    globalThis.fetch = async () => {
      fetchCalls += 1;
      return sseResponse([
        'event: status\ndata: {"message": "Đang tạo câu trả lời"}\n\n',
        'event: token\ndata: {"text": "Phần mở đầu bị ngắt "}\n\n',
      ]);
    };

    await assert.rejects(
      () =>
        streamChat(
          { session_id: "s1", query: "Hỏi thử", collections: null },
          {
            onToken: (t) => {
              receivedTokens += t;
            },
          }
        ),
      (err) => err instanceof ChatStreamInterruptedError && err.kind === "premature_end"
    );
    assert.equal(fetchCalls, 1);
    assert.equal(receivedTokens, "Phần mở đầu bị ngắt ");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("streamChat rejects once with stream_error on SSE error event and never auto-retries", async () => {
  const originalFetch = globalThis.fetch;
  let fetchCalls = 0;
  let errorDetail = "";

  try {
    globalThis.fetch = async () => {
      fetchCalls += 1;
      return sseResponse([
        'event: token\ndata: {"text": "Một phần nội dung"}\n\n',
        'event: error\ndata: {"detail": "Model upstream timeout"}\n\n',
      ]);
    };

    await assert.rejects(
      () =>
        streamChat(
          { session_id: "s1", query: "Hỏi thử", collections: null },
          {
            onError: (d) => {
              errorDetail = d;
            },
          }
        ),
      (err) =>
        err instanceof ChatStreamInterruptedError &&
        err.kind === "stream_error" &&
        err.message === "Model upstream timeout"
    );
    assert.equal(fetchCalls, 1);
    assert.equal(errorDetail, "Model upstream timeout");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("streamChat completes cleanly when done event arrives", async () => {
  const originalFetch = globalThis.fetch;
  let fetchCalls = 0;
  let donePayload = null;

  try {
    globalThis.fetch = async () => {
      fetchCalls += 1;
      return sseResponse([
        'event: token\ndata: {"text": "Hoàn tất"}\n\n',
        'event: done\ndata: {"message_id": "m1", "abstained": false}\n\n',
      ]);
    };

    await streamChat(
      { session_id: "s1", query: "Hỏi thử", collections: null },
      {
        onDone: (p) => {
          donePayload = p;
        },
      }
    );
    assert.equal(fetchCalls, 1);
    assert.deepEqual(donePayload, { message_id: "m1", abstained: false });
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("classifyStreamFailure preserves partial text and separates abort, stream, premature end, and network errors", () => {
  const aborted = classifyStreamFailure({
    err: Object.assign(new Error("Aborted"), { name: "AbortError" }),
    query: "  Câu hỏi đang chạy  ",
    sessionId: "s1",
    partialText: "Đoạn chữ đã hiện",
    sequence: 1,
  });
  assert.equal(aborted.reasonKind, "aborted");
  assert.equal(aborted.query, "Câu hỏi đang chạy");
  assert.equal(aborted.partialText, "Đoạn chữ đã hiện");

  const premature = classifyStreamFailure({
    err: new ChatStreamInterruptedError("premature_end", "Mất kết nối"),
    query: "Câu hỏi",
    sessionId: "s1",
    partialText: "Nửa chừng",
    sequence: 2,
  });
  assert.equal(premature.reasonKind, "premature_end");
  assert.equal(premature.detail, "Mất kết nối");

  const network = classifyStreamFailure({
    err: new TypeError("Failed to fetch"),
    query: "Câu hỏi",
    sessionId: "s1",
    partialText: "",
    sequence: 3,
  });
  assert.equal(network.reasonKind, "network_error");
});

test("resolveInterruptedTurnForSession scopes to active session, detects unanswered reload, and honors dismiss", () => {
  const recorded = classifyStreamFailure({
    err: new ChatStreamInterruptedError("premature_end", "Ngắt giữa chừng"),
    query: "Câu hỏi bị ngắt",
    sessionId: "s1",
    partialText: "Chữ dở",
    sequence: 1,
  });

  // Hidden while streaming
  assert.equal(
    resolveInterruptedTurnForSession({
      sessionId: "s1",
      isStreaming: true,
      recordedTurn: recorded,
      messages: [],
    }),
    null
  );

  // Shown for matching session
  const active = resolveInterruptedTurnForSession({
    sessionId: "s1",
    isStreaming: false,
    recordedTurn: recorded,
    messages: [{ id: "u1", role: "user", content: "Câu hỏi bị ngắt" }],
  });
  assert.equal(active?.reasonKind, "premature_end");
  assert.equal(active?.partialText, "Chữ dở");

  // Dismiss hides recorded turn even if trailing user message remains
  const afterRecordedDismiss = resolveInterruptedTurnForSession({
    sessionId: "s1",
    isStreaming: false,
    recordedTurn: recorded,
    messages: [{ id: "u1", role: "user", content: "Câu hỏi bị ngắt" }],
    dismissedKeys: { [recorded.dismissKey]: true },
  });
  assert.equal(afterRecordedDismiss, null);

  // Different session with trailing user message after reload detects unanswered_reload
  const reloaded = resolveInterruptedTurnForSession({
    sessionId: "s2",
    isStreaming: false,
    recordedTurn: recorded,
    messages: [
      { id: "u0", role: "user", content: "Cũ" },
      { id: "a0", role: "assistant", content: "Xong" },
      { id: "u2", role: "user", content: "Câu hỏi chưa có trả lời" },
    ],
  });
  assert.equal(reloaded?.reasonKind, "unanswered_reload");
  assert.equal(reloaded?.query, "Câu hỏi chưa có trả lời");

  // Completed conversation returns null
  assert.equal(
    resolveInterruptedTurnForSession({
      sessionId: "s2",
      isStreaming: false,
      recordedTurn: null,
      messages: [
        { id: "u0", role: "user", content: "Hỏi" },
        { id: "a0", role: "assistant", content: "Đáp" },
      ],
    }),
    null
  );
});

test("getInterruptedTurnCopy always explains manual retry may create new request and cost", () => {
  for (const kind of ["aborted", "stream_error", "premature_end", "network_error", "unanswered_reload"]) {
    const copy = getInterruptedTurnCopy({
      sessionId: "s1",
      query: "Q",
      reasonKind: kind,
      detail: "Detail",
      partialText: "",
      dismissKey: `k-${kind}`,
    });
    assert.ok(copy.title.length > 0);
    assert.equal(copy.costNotice, MANUAL_RETRY_COST_NOTICE);
    assert.match(copy.costNotice, /không tự gửi lại/i);
    assert.match(copy.costNotice, /request mới/i);
    assert.match(copy.costNotice, /phí/i);
  }
});
