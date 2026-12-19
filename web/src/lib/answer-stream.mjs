/**
 * Parse Server-Sent Event frames from an async iterable of UTF-8 text chunks.
 * Supports arbitrary chunk boundaries and CRLF or LF line endings.
 */
export async function* parseSseEvents(chunks) {
  let buffer = "";
  for await (const chunk of chunks) {
    buffer += chunk.replace(/\r\n/g, "\n");
    let boundary;
    while ((boundary = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const parsed = parseFrame(frame);
      if (parsed) {
        yield parsed;
      }
    }
  }
  if (buffer.trim()) {
    const parsed = parseFrame(buffer);
    if (parsed) {
      yield parsed;
    }
  }
}

function parseFrame(frame) {
  let eventName = "";
  const dataLines = [];
  for (const line of frame.split("\n")) {
    if (!line || line.startsWith(":")) {
      continue;
    }
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) {
      value = value.slice(1);
    }
    if (field === "event") {
      eventName = value;
    } else if (field === "data") {
      dataLines.push(value);
    }
  }
  if (!eventName || dataLines.length === 0) {
    return null;
  }
  const payload = JSON.parse(dataLines.join("\n"));
  if (eventName !== "progress" && eventName !== "final" && eventName !== "error") {
    throw new Error(`Unexpected SSE event type: ${eventName}`);
  }
  return { event: eventName, ...payload };
}

async function* decodeBody(body) {
  const decoder = new TextDecoder();
  const reader = body.getReader();
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        const tail = decoder.decode();
        if (tail) {
          yield tail;
        }
        break;
      }
      yield decoder.decode(value, { stream: true });
    }
  } finally {
    reader.releaseLock();
  }
}

/**
 * Call POST /v1/answers with Accept: text/event-stream and yield typed events.
 * @param {{ baseUrl: string, token?: string, request: unknown, signal?: AbortSignal, fetchImpl?: typeof fetch }} options
 */
export async function* streamAnswerRequest({ baseUrl, token, request, signal, fetchImpl = fetch }) {
  const headers = {
    "Content-Type": "application/json",
    Accept: "text/event-stream",
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  const response = await fetchImpl(`${baseUrl.replace(/\/$/, "")}/v1/answers`, {
    method: "POST",
    headers,
    body: JSON.stringify(request),
    signal,
  });
  if (!response.ok) {
    let errorBody = null;
    try {
      errorBody = await response.json();
    } catch {
      errorBody = null;
    }
    const err = new Error(errorBody?.message || `HTTP ${response.status}`);
    err.status = response.status;
    err.code = errorBody?.code || "request_failed";
    err.requestId = errorBody?.requestId || "";
    throw err;
  }
  if (!response.body) {
    throw new Error("Missing response body for SSE stream");
  }
  for await (const event of parseSseEvents(decodeBody(response.body))) {
    yield event;
  }
}
