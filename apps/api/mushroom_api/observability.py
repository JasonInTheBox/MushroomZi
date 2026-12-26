"""Redacted stage tracing, correlation IDs, aggregate metrics, and opt-in LangSmith guard."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import json
import logging
import os
import re
from threading import Lock
from time import perf_counter
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders


TRACE_LOGGER = logging.getLogger("mushroom_api.trace")

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

# Only bounded, typed metadata crosses the logging boundary.
VALUES = {
    "route": {"/v1/answers", "/v1/conversations", "/v1/conversations/{conversation_id}",
              "/v1/conversations/{conversation_id}/turns", "/v1/conversations/{conversation_id}/turns/{turn_id}",
              "/metrics", "/healthz", "/readyz", "unmatched"},
    "locale": {"en", "zh"},
    "callerKind": {"operator", "beta_user", "anonymous"},
    "retrievalMode": {"selected", "hybrid"},
    "outcome": {"answered", "insufficient_evidence", "replayed", "unauthorized", "forbidden",
                "not_found", "turn_conflict", "invalid_input", "busy", "model_unavailable",
                "request_failed", "cancelled"},
    "validationReason": {"no_candidates", "no_answer", "invalid_draft", "invalid_quote",
                         "invalid_review", "irrelevant", "unsupported", "attribution", "speaker", "invented_detail"},
}
STAGES = {"rewriteMs", "retrieveMs", "generateMs", "reviewMs", "speakerMs", "detailMs", "commitMs", "totalMs"}
_current: ContextVar[dict | None] = ContextVar("request_trace", default=None)


def resolve_request_id(header_value: str | None) -> str:
    candidate = (header_value or "").strip()
    return candidate if REQUEST_ID_RE.fullmatch(candidate) else str(uuid4())


def redact_trace(record: dict) -> dict:
    clean = {}
    for key, value in record.items():
        if key in VALUES:
            if isinstance(value, str) and value in VALUES[key]:
                clean[key] = value
        elif key == "requestId" and isinstance(value, str) and REQUEST_ID_RE.fullmatch(value):
            clean[key] = value
        elif key in {"corpusRevision", "modelRevision"} and isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value):
            clean[key] = value
        elif key == "model" and isinstance(value, str) and re.fullmatch(r"[a-z0-9._-]+:[a-z0-9._-]+", value):
            clean[key] = value
        elif key in {"candidateCount", "statusCode", "inputTokens", "outputTokens"} and type(value) is int and value >= 0:
            clean[key] = value
        elif key == "stageTimingsMs" and isinstance(value, dict):
            clean[key] = {k: round(v, 2) for k, v in value.items()
                          if k in STAGES and type(v) in (int, float) and 0 <= v < float("inf")}
    return clean


def record(**fields):
    trace = _current.get()
    if trace is not None:
        trace.update(fields)


def count_tokens(metadata):
    trace = _current.get()
    if trace is not None:
        for key, field_name in (("prompt_eval_count", "inputTokens"), ("eval_count", "outputTokens")):
            value = metadata.get(key)
            if type(value) is int and value >= 0:
                trace[field_name] = trace.get(field_name, 0) + value


@contextmanager
def stage(name):
    start = perf_counter()
    try:
        yield
    finally:
        trace = _current.get()
        if trace is not None:
            trace["stageTimingsMs"][name] = (perf_counter() - start) * 1000


class TraceMiddleware:
    """Wait for the terminal ASGI event, including streamed results after HTTP headers."""

    def __init__(self, app, revision, model):
        self.app = app
        self.revision = revision
        self.model = model

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        rid = resolve_request_id(Headers(scope=scope).get("x-request-id"))
        state = scope.setdefault("state", {})
        state["request_id"] = rid
        trace = {"requestId": rid, "corpusRevision": self.revision, "model": self.model,
                 "stageTimingsMs": {}, "statusCode": 500}
        token = _current.set(trace)

        async def correlated(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Request-Id"] = rid
                trace["statusCode"] = message["status"]
            await send(message)

        try:
            with stage("totalMs"):
                await self.app(scope, receive, correlated)
        finally:
            _current.reset(token)
            route = getattr(scope.get("route"), "path", "unmatched")
            if trace["statusCode"] >= 400 or "retrievalMode" in trace:
                trace.setdefault("outcome", "request_failed" if trace["statusCode"] >= 400 else "cancelled")
                trace["route"] = route
                trace["callerKind"] = getattr(state.get("caller"), "kind", "anonymous")
                app_state = scope["app"].state
                if "retrievalMode" in trace and app_state.model_revision:
                    trace["modelRevision"] = app_state.model_revision
                emit_trace(trace, metrics=app_state.metrics, sink=app_state.on_trace)


def langsmith_tracing_enabled(*, synthetic: bool = False) -> bool:
    """Hosted LangSmith tracing is off by default and strictly limited to opt-in synthetic runs."""
    if not synthetic:
        return False
    return (
        os.getenv("MUSHROOM_ZI_LANGSMITH_OPT_IN", "").strip() == "1"
        and bool(os.getenv("LANGSMITH_API_KEY", "").strip())
    )


@dataclass
class MetricsCounter:
    """Thread-safe aggregate counters for monitoring 429, 503, and answer outcomes."""

    _lock: Lock = field(default_factory=Lock, repr=False)
    requestsTotal: int = 0
    answeredTotal: int = 0
    insufficientEvidenceTotal: int = 0
    busy429Total: int = 0
    unavailable503Total: int = 0
    authRejectedTotal: int = 0

    def record(self, status_code: int, outcome: str) -> None:
        with self._lock:
            self.requestsTotal += 1
            if outcome == "answered":
                self.answeredTotal += 1
            elif outcome == "insufficient_evidence":
                self.insufficientEvidenceTotal += 1
            if status_code == 429:
                self.busy429Total += 1
            elif status_code == 503 or outcome == "model_unavailable":
                self.unavailable503Total += 1
            elif status_code in (401, 403):
                self.authRejectedTotal += 1

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return {
                "requestsTotal": self.requestsTotal,
                "answeredTotal": self.answeredTotal,
                "insufficientEvidenceTotal": self.insufficientEvidenceTotal,
                "busy429Total": self.busy429Total,
                "unavailable503Total": self.unavailable503Total,
                "authRejectedTotal": self.authRejectedTotal,
            }


def emit_trace(record: dict, metrics: MetricsCounter | None = None, sink=None) -> dict:
    """Redact, update aggregate counters, log JSON line, and notify optional test sink."""
    safe = redact_trace(record)
    if metrics is not None:
        metrics.record(int(safe.get("statusCode", 200)), str(safe.get("outcome", "")))
    TRACE_LOGGER.info(json.dumps(safe, ensure_ascii=False, sort_keys=True))
    if sink is not None:
        sink(safe)
    return safe
