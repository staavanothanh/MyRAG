import test from "node:test";
import assert from "node:assert/strict";
import { ChatStreamInterruptedError, myragApi, streamChat } from "../src/lib/api.ts";
import {
  MANUAL_RETRY_COST_NOTICE,
  classifyStreamFailure,
  getInterruptedTurnCopy,
  hasReliableAttemptAnswerLink,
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
  for (const kind of [
    "aborted",
    "stream_error",
    "premature_end",
    "network_error",
    "unresolved_attempt",
    "unanswered_reload",
  ]) {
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

test("streamChat forwards SSE attempt event and listUnresolvedAttempts calls BE endpoint", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  let attemptIdSeen = "";

  try {
    globalThis.fetch = async (url) => {
      calls.push(String(url));
      if (String(url).includes("/unresolved-attempts")) {
        return new Response(
          JSON.stringify([
            {
              id: "att-1",
              session_id: "s1",
              query: "Question",
              status: "unresolved",
              created_at: "2026-11-30T06:00:00.100000+00:00",
              assistant_message_id: null,
            },
          ]),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return sseResponse([
        'event: attempt\ndata: {"attempt_id": "att-stream-1"}\n\n',
        'event: done\ndata: {"message_id": "m1", "abstained": false}\n\n',
      ]);
    };

    await streamChat(
      { session_id: "s1", query: "Q", collections: null },
      {
        onAttempt: ({ attempt_id }) => {
          attemptIdSeen = attempt_id;
        },
      }
    );
    assert.equal(attemptIdSeen, "att-stream-1");

    const rows = await myragApi.listUnresolvedAttempts("s1");
    assert.equal(rows.length, 1);
    assert.equal(rows[0].id, "att-1");
    assert.deepEqual(calls, ["/api/chat/stream", "/api/chat/sessions/s1/unresolved-attempts"]);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("unresolved-attempts drives reload state conservatively without claiming crash or provider receipt", () => {
  const attempt = {
    id: "att-1",
    session_id: "s1",
    query: "Hỏi khi mất kết nối",
    status: "unresolved",
    created_at: "2026-11-30T06:00:00.100000+00:00",
    assistant_message_id: null,
  };

  // Hidden while streaming or loading
  assert.equal(
    resolveInterruptedTurnForSession({
      sessionId: "s1",
      isStreaming: true,
      recordedTurn: null,
      unresolvedAttempts: [attempt],
      messages: [],
    }),
    null
  );
  assert.equal(
    resolveInterruptedTurnForSession({
      sessionId: "s1",
      isStreaming: false,
      recordedTurn: null,
      unresolvedAttempts: [attempt],
      isMessagesLoading: true,
      messages: [],
    }),
    null
  );

  // Uses unresolved-attempts even if user message was not persisted yet
  const fromAttempt = resolveInterruptedTurnForSession({
    sessionId: "s1",
    isStreaming: false,
    recordedTurn: null,
    unresolvedAttempts: [attempt],
    messages: [],
  });
  assert.equal(fromAttempt?.reasonKind, "unresolved_attempt");
  assert.equal(fromAttempt?.query, "Hỏi khi mất kết nối");
  assert.equal(fromAttempt?.attemptId, "att-1");
  assert.doesNotMatch(fromAttempt?.detail ?? "", /đã sập|crash/i);
  assert.match(fromAttempt?.detail ?? "", /Không thể chắc chắn/i);

  // Empty unresolved-attempts suppresses fallback warning after reload
  assert.equal(
    resolveInterruptedTurnForSession({
      sessionId: "s1",
      isStreaming: false,
      recordedTurn: null,
      unresolvedAttempts: [],
      messages: [{ id: "u1", role: "user", content: "Hỏi" }],
    }),
    null
  );

  // Dismissing attempt keeps it hidden
  assert.equal(
    resolveInterruptedTurnForSession({
      sessionId: "s1",
      isStreaming: false,
      recordedTurn: null,
      unresolvedAttempts: [attempt],
      messages: [],
      dismissedKeys: { "attempt:att-1": true },
    }),
    null
  );
});

test("never hides unresolved attempt A when later turn B has an assistant answer or on timestamp alone", () => {
  const attemptA = {
    id: "att-A",
    session_id: "s1",
    query: "Câu hỏi A chưa hoàn tất",
    status: "unresolved",
    created_at: "2026-11-30T06:00:00.100100+00:00",
    assistant_message_id: null,
  };

  // Turn B completed AFTER attempt A started, with an assistant message whose timestamp > attemptA.created_at
  const messagesWithTurnB = [
    {
      id: "uA",
      role: "user",
      content: "Câu hỏi A chưa hoàn tất",
      created_at: "2026-11-30T06:00:00.100200+00:00",
    },
    {
      id: "uB",
      role: "user",
      content: "Câu hỏi B",
      created_at: "2026-11-30T06:01:00.000000+00:00",
    },
    {
      id: "aB",
      role: "assistant",
      content: "Câu trả lời cho B",
      created_at: "2026-11-30T06:01:05.000000+00:00",
    },
  ];

  assert.equal(hasReliableAttemptAnswerLink(attemptA, messagesWithTurnB), false);
  const resolvedWithB = resolveInterruptedTurnForSession({
    sessionId: "s1",
    isStreaming: false,
    recordedTurn: null,
    unresolvedAttempts: [attemptA],
    messages: messagesWithTurnB,
  });
  assert.equal(resolvedWithB?.reasonKind, "unresolved_attempt");
  assert.equal(resolvedWithB?.attemptId, "att-A");
  assert.equal(resolvedWithB?.query, "Câu hỏi A chưa hoàn tất");

  // Crash after saving assistant message (assistant_message_id still null) -> conservative warning kept
  const savedAfterCrash = [
    {
      id: "u1",
      role: "user",
      content: "Câu hỏi A chưa hoàn tất",
      created_at: "2026-11-30T06:00:00.100200+00:00",
    },
    {
      id: "a1",
      role: "assistant",
      content: "Đáp án đã lưu trước khi crash",
      created_at: "2026-11-30T06:00:00.100500+00:00",
    },
  ];
  assert.equal(hasReliableAttemptAnswerLink(attemptA, savedAfterCrash), false);
  const resolvedCrashAfter = resolveInterruptedTurnForSession({
    sessionId: "s1",
    isStreaming: false,
    recordedTurn: null,
    unresolvedAttempts: [attemptA],
    messages: savedAfterCrash,
  });
  assert.equal(resolvedCrashAfter?.reasonKind, "unresolved_attempt");
  assert.equal(resolvedCrashAfter?.attemptId, "att-A");

  // Only a direct assistant_message_id pointing to a persisted assistant message hides the alert
  const linkedAttempt = { ...attemptA, id: "att-linked", assistant_message_id: "a1" };
  assert.equal(hasReliableAttemptAnswerLink(linkedAttempt, savedAfterCrash), true);
  assert.equal(
    resolveInterruptedTurnForSession({
      sessionId: "s1",
      isStreaming: false,
      recordedTurn: null,
      unresolvedAttempts: [linkedAttempt],
      messages: savedAfterCrash,
    }),
    null
  );

  // Dangling or non-assistant assistant_message_id does not suppress warning
  const danglingAttempt = { ...attemptA, id: "att-dangling", assistant_message_id: "u1" };
  assert.equal(hasReliableAttemptAnswerLink(danglingAttempt, savedAfterCrash), false);
});

test("multiple unresolved attempts, sequential dismiss, recordedTurn dismiss, and session switching", () => {
  const makeAttempt = (id, createdAt, sessionId = "s1", assistantMessageId = null) => ({
    id,
    session_id: sessionId,
    query: `Question ${id}`,
    status: "unresolved",
    created_at: createdAt,
    assistant_message_id: assistantMessageId,
  });

  const attA = makeAttempt("A", "2026-11-30T06:00:00.000000+00:00");
  const attB = makeAttempt("B", "2026-11-30T06:01:00.000000+00:00");
  const attC = makeAttempt("C", "2026-11-30T06:02:00.000000+00:00");
  const attS2 = makeAttempt("S2-1", "2026-11-30T06:00:30.000000+00:00", "s2");
  const messagesWithB = [
    { id: "uB", role: "user", content: "Question B" },
    { id: "answerB", role: "assistant", content: "Answer B" },
  ];

  // Unsorted array [A, B, C] still picks newest C first, then reveals B, then A, then null
  const first = resolveInterruptedTurnForSession({
    sessionId: "s1",
    isStreaming: false,
    recordedTurn: null,
    unresolvedAttempts: [attA, attC, attB],
    messages: messagesWithB,
  });
  assert.equal(first?.attemptId, "C");

  const afterDismissC = resolveInterruptedTurnForSession({
    sessionId: "s1",
    isStreaming: false,
    recordedTurn: null,
    unresolvedAttempts: [attA, attB, attC],
    messages: messagesWithB,
    dismissedKeys: { "attempt:C": true },
  });
  assert.equal(afterDismissC?.attemptId, "B");

  const afterDismissCB = resolveInterruptedTurnForSession({
    sessionId: "s1",
    isStreaming: false,
    recordedTurn: null,
    unresolvedAttempts: [attA, attB, attC],
    messages: messagesWithB,
    dismissedKeys: { "attempt:C": true, "attempt:B": true },
  });
  assert.equal(afterDismissCB?.attemptId, "A");

  const afterDismissAll = resolveInterruptedTurnForSession({
    sessionId: "s1",
    isStreaming: false,
    recordedTurn: null,
    unresolvedAttempts: [attA, attB, attC],
    messages: messagesWithB,
    dismissedKeys: { "attempt:C": true, "attempt:B": true, "attempt:A": true },
  });
  assert.equal(afterDismissAll, null);

  // Dismissing a locally recorded turn (with attemptId or without attemptId) still reveals unresolved A
  const recordedB = classifyStreamFailure({
    err: new ChatStreamInterruptedError("network_error", "Network down"),
    query: "Question B",
    sessionId: "s1",
    partialText: "",
    sequence: 1,
    attemptId: "B",
  });
  const revealAAfterRecordedB = resolveInterruptedTurnForSession({
    sessionId: "s1",
    isStreaming: false,
    recordedTurn: recordedB,
    unresolvedAttempts: [attA, attB],
    messages: messagesWithB,
    dismissedKeys: { [recordedB.dismissKey]: true, "attempt:B": true },
  });
  assert.equal(revealAAfterRecordedB?.attemptId, "A");

  const recordedPreAttempt = classifyStreamFailure({
    err: new ChatStreamInterruptedError("network_error", "Failed before SSE"),
    query: "Question X",
    sessionId: "s1",
    partialText: "",
    sequence: 2,
    attemptId: null,
  });
  const revealAAfterPreAttempt = resolveInterruptedTurnForSession({
    sessionId: "s1",
    isStreaming: false,
    recordedTurn: recordedPreAttempt,
    unresolvedAttempts: [attA],
    messages: messagesWithB,
    dismissedKeys: { [recordedPreAttempt.dismissKey]: true },
  });
  assert.equal(revealAAfterPreAttempt?.attemptId, "A");

  // Switching to session s2 ignores s1 recordedTurn and s1 attempts, showing s2's attempt
  const switchedToS2 = resolveInterruptedTurnForSession({
    sessionId: "s2",
    isStreaming: false,
    recordedTurn: recordedB,
    unresolvedAttempts: [attA, attS2],
    messages: [],
    dismissedKeys: { "attempt:B": true },
  });
  assert.equal(switchedToS2?.sessionId, "s2");
  assert.equal(switchedToS2?.attemptId, "S2-1");

  // Switching back to s1 still preserves un-dismissed A
  const switchedBackToS1 = resolveInterruptedTurnForSession({
    sessionId: "s1",
    isStreaming: false,
    recordedTurn: null,
    unresolvedAttempts: [attA, attS2],
    messages: messagesWithB,
    dismissedKeys: { "attempt:B": true, "attempt:S2-1": true },
  });
  assert.equal(switchedBackToS1?.sessionId, "s1");
  assert.equal(switchedBackToS1?.attemptId, "A");

  // Linked B does not shadow unlinked A
  const linkedB = makeAttempt("B", "2026-11-30T06:01:00.000000+00:00", "s1", "answerB");
  const unlinkedARevealed = resolveInterruptedTurnForSession({
    sessionId: "s1",
    isStreaming: false,
    recordedTurn: null,
    unresolvedAttempts: [attA, linkedB],
    messages: messagesWithB,
  });
  assert.equal(unlinkedARevealed?.attemptId, "A");
});
