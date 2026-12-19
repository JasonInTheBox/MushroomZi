import assert from "node:assert/strict";
import test from "node:test";
import { parseSseEvents, streamAnswerRequest } from "./answer-stream.mjs";

function makeStream(chunks) {
  const encoder = new TextEncoder();
  let index = 0;
  return new ReadableStream({
    pull(controller) {
      if (index < chunks.length) {
        controller.enqueue(encoder.encode(chunks[index++]));
      } else {
        controller.close();
      }
    },
  });
}

test("parseSseEvents handles split chunks and CRLF boundaries", async () => {
  const chunks = [
    "event: progress\r\ndata: {\"stage\":\"ret",
    "rieving\"}\r\n\r\nevent: final\ndata: {\"response\":{\"status\":\"insufficient_evidence\",",
    "\"corpusRevision\":\"abc\",\"sections\":[],\"citations\":[]}}\n\n",
  ];
  const events = [];
  for await (const ev of parseSseEvents(chunks)) {
    events.push(ev);
  }
  assert.equal(events.length, 2);
  assert.deepEqual(events[0], { event: "progress", stage: "retrieving" });
  assert.equal(events[1].event, "final");
  assert.equal(events[1].response.status, "insufficient_evidence");
});

test("streamAnswerRequest yields progress and final events with bearer auth", async () => {
  let captured;
  const fetchImpl = async (url, init) => {
    captured = { url, init };
    return new Response(
      makeStream([
        "event: progress\ndata: {\"stage\":\"generating\"}\n\n",
        "event: final\ndata: {\"response\":{\"status\":\"answered\",\"corpusRevision\":\"r1\",\"sections\":[],\"citations\":[]}}\n\n",
      ]),
      { status: 200, headers: { "Content-Type": "text/event-stream" } },
    );
  };

  const events = [];
  for await (const ev of streamAnswerRequest({
    baseUrl: "http://127.0.0.1:18000/",
    token: "secret-token",
    request: { question: "What is ren?", locale: "en", activePassageId: "analects.01.16" },
    fetchImpl,
  })) {
    events.push(ev);
  }

  assert.equal(captured.url, "http://127.0.0.1:18000/v1/answers");
  assert.equal(captured.init.headers.Authorization, "Bearer secret-token");
  assert.equal(captured.init.headers.Accept, "text/event-stream");
  assert.equal(events.length, 2);
  assert.equal(events[1].response.status, "answered");
});

test("streamAnswerRequest surfaces structured HTTP error responses", async () => {
  const fetchImpl = async () =>
    new Response(JSON.stringify({ code: "busy", message: "busy", requestId: "req-1" }), {
      status: 429,
      headers: { "Content-Type": "application/json" },
    });

  await assert.rejects(
    async () => {
      for await (const ev of streamAnswerRequest({
        baseUrl: "http://127.0.0.1:18000",
        request: { question: "Hi", locale: "en" },
        fetchImpl,
      })) {
        assert.fail(`Unexpected event: ${JSON.stringify(ev)}`);
      }
    },
    (err) => err.status === 429 && err.code === "busy" && err.requestId === "req-1",
  );
});

test("streamAnswerRequest forwards AbortSignal for cancellation", async () => {
  const controller = new AbortController();
  const fetchImpl = async (_url, init) => {
    assert.equal(init.signal, controller.signal);
    controller.abort();
    const err = new Error("Aborted");
    err.name = "AbortError";
    throw err;
  };

  await assert.rejects(
    async () => {
      for await (const ev of streamAnswerRequest({
        baseUrl: "http://127.0.0.1:18000",
        request: { question: "Hi", locale: "en" },
        signal: controller.signal,
        fetchImpl,
      })) {
        assert.fail(`Unexpected event: ${JSON.stringify(ev)}`);
      }
    },
    (err) => err.name === "AbortError",
  );
});
