"""Tests for redacted stage tracing, correlation IDs, aggregate metrics, and opt-in LangSmith guard."""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from langsmith import tracing_context

from mushroom_api import inference

from fastapi.testclient import TestClient

from mushroom_api import create_app
from mushroom_api.observability import langsmith_tracing_enabled, redact_trace


TOKEN = "c" * 48
SECRET_QUESTION = "My private secret dilemma about my boss Alice"
VALID = {"status": "answered", "passageId": "analects.01.16", "quote": "患不知人也",
         "explanation": "Private generated advice about Alice."}
SUPPORTED = {"sourceSpeaker": "子", "answerSpeaker": "", "requiredTopic": "advice",
             "passageTopic": "knowing others", "relevant": True, "claimsSupported": True,
             "attributionCorrect": True}


def test_redact_trace_drops_content_and_credentials():
    dirty = {
        "requestId": "req-123",
        "route": "/v1/answers",
        "locale": "en",
        "callerKind": "beta_user",
        "outcome": "answered",
        "statusCode": 200,
        "stageTimingsMs": {"generateMs": 12.3456, "bad": "drop"},
        "question": SECRET_QUESTION,
        "answer": VALID["explanation"],
        "quote": VALID["quote"],
        "authorization": f"Bearer {TOKEN}",
        "user_id": "11111111-1111-4111-8111-111111111111",
        "email": "alice@example.com",
    }
    safe = redact_trace(dirty)
    serialized = json.dumps(safe)
    assert safe["requestId"] == "req-123"
    assert safe["stageTimingsMs"] == {"generateMs": 12.35}
    for leaked in (SECRET_QUESTION, VALID["explanation"], VALID["quote"], TOKEN, "alice@example.com", "11111111"):
        assert leaked not in serialized


def test_langsmith_opt_in_requires_flag_key_and_synthetic_marker(monkeypatch):
    monkeypatch.delenv("MUSHROOM_ZI_LANGSMITH_OPT_IN", raising=False)
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    assert langsmith_tracing_enabled(synthetic=False) is False
    assert langsmith_tracing_enabled(synthetic=True) is False

    monkeypatch.setenv("MUSHROOM_ZI_LANGSMITH_OPT_IN", "1")
    monkeypatch.setenv("LANGSMITH_API_KEY", "ls-test-key")
    # Never enabled for live user requests, even when env vars are set.
    assert langsmith_tracing_enabled(synthetic=False) is False
    assert langsmith_tracing_enabled(synthetic=True) is True


def test_request_id_correlation_redacted_traces_and_metrics(monkeypatch):
    monkeypatch.setenv("MUSHROOM_ZI_API_TOKEN", TOKEN)
    app = create_app()
    app.state.generate = lambda *_: VALID
    app.state.review = lambda *_: SUPPORTED
    traces = []
    app.state.on_trace = traces.append

    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        # Incoming safe X-Request-Id is echoed in response header and trace.
        resp = client.post(
            "/v1/answers",
            json={"question": SECRET_QUESTION, "locale": "en", "activePassageId": "analects.01.16"},
            headers={"X-Request-Id": "trace-abc-01"},
        )
        assert resp.status_code == 200
        assert resp.headers["x-request-id"] == "trace-abc-01"
        assert len(traces) == 1
        trace = traces[0]
        assert trace["requestId"] == "trace-abc-01"
        assert trace["retrievalMode"] == "selected"
        assert trace["candidateCount"] == 1
        assert trace["outcome"] == "answered"
        assert set(trace["stageTimingsMs"]) >= {"retrieveMs", "generateMs", "reviewMs", "totalMs"}
        dumped = json.dumps(trace)
        assert SECRET_QUESTION not in dumped and TOKEN not in dumped and "Alice" not in dumped

        # Unauthorized request correlates X-Request-Id with error body and increments authRejectedTotal.
        unauth = client.post(
            "/v1/answers",
            json={"question": SECRET_QUESTION, "locale": "en"},
            headers={"Authorization": "Bearer wrong", "X-Request-Id": "bad-auth-99"},
        )
        assert unauth.status_code == 401
        assert unauth.headers["x-request-id"] == "bad-auth-99"
        assert unauth.json()["requestId"] == "bad-auth-99"

        # Metrics endpoint requires auth and reports accurate aggregate counts.
        snap = client.get("/metrics").json()
        assert snap["answeredTotal"] == 1
        assert snap["authRejectedTotal"] == 1
        assert snap["requestsTotal"] == 2


ORIGIN = "http://127.0.0.1:3000"
QUERY = {"question": SECRET_QUESTION, "locale": "en", "activePassageId": "analects.01.16"}
SSE = {"Accept": "text/event-stream"}


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("MUSHROOM_ZI_API_TOKEN", TOKEN)
    monkeypatch.setenv("MUSHROOM_ZI_CORS_ORIGINS", ORIGIN)
    monkeypatch.delenv("MUSHROOM_ZI_DATABASE_URL", raising=False)
    app = create_app()
    app.state.generate = lambda *_: VALID
    app.state.review = lambda *_: SUPPORTED
    app.state.traces = []
    app.state.on_trace = app.state.traces.append
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        yield client


def test_private_paths_and_nested_values_never_reach_trace(api):
    api.get("/v1/conversations/private-name")
    api.get("/missing/private-name")
    routes = [row["route"] for row in api.app.state.traces]
    assert routes == ["/v1/conversations/{conversation_id}", "unmatched"]
    dirty = {"stageTimingsMs": {SECRET_QUESTION: 123}, "locale": SECRET_QUESTION,
             "route": "/private-name", "outcome": {"text": SECRET_QUESTION}}
    assert SECRET_QUESTION not in json.dumps(redact_trace(dirty))
    assert "private-name" not in json.dumps(redact_trace(dirty))


def test_browser_correlation(api):
    preflight = api.options("/v1/answers", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "POST",
                                                   "Access-Control-Request-Headers": "X-Request-Id"})
    assert preflight.status_code == 200
    result = api.post("/v1/answers", json=QUERY, headers={"Origin": ORIGIN, "X-Request-Id": "bad id"})
    assert "x-request-id" in result.headers["access-control-expose-headers"].lower()
    assert result.headers["x-request-id"] != "bad id"


def test_terminal_stream_events_count_once_and_correlate(api):
    def unavailable(*_):
        raise RuntimeError(SECRET_QUESTION)

    api.post("/v1/answers", json=QUERY, headers=SSE)
    api.app.state.generate = unavailable
    response = api.post("/v1/answers", json=QUERY, headers=SSE)
    assert response.headers["x-request-id"] in response.text
    traces = api.app.state.traces
    assert [t["outcome"] for t in traces] == ["answered", "model_unavailable"]
    assert traces[-1]["requestId"] == response.headers["x-request-id"]
    assert "generateMs" in traces[-1]["stageTimingsMs"]
    counts = api.get("/metrics").json()
    assert counts["requestsTotal"] == 2
    assert counts["answeredTotal"] == counts["unavailable503Total"] == 1


def test_turn_replays_and_private_graph(api, monkeypatch):
    cid = api.post("/v1/conversations").json()["id"]
    path = f"/v1/conversations/{cid}/turns"
    body = QUERY | {"turnId": str(uuid4())}
    sink = MagicMock()
    sink.tracing_queue = None
    sink.api_url = "http://127.0.0.1:1"
    monkeypatch.setattr("socket.socket.connect", lambda *_: pytest.fail("unexpected network call"))
    with tracing_context(enabled=True, client=sink):
        assert api.post(path, json=body).status_code == 200
    from langchain_core.tracers.langchain import wait_for_all_tracers
    wait_for_all_tracers()
    sink.create_run.assert_not_called()
    assert api.post(path, json=body).status_code == 200
    traces = api.app.state.traces
    assert [t["outcome"] for t in traces] == ["answered", "replayed"]
    assert {"retrieveMs", "generateMs", "reviewMs", "commitMs"} <= traces[0]["stageTimingsMs"].keys()
    assert cid not in json.dumps(traces) and SECRET_QUESTION not in json.dumps(traces)
    assert api.get("/metrics").json()["answeredTotal"] == 1


def test_model_metadata_and_rejection(api, monkeypatch):
    client = MagicMock()
    client.__enter__.return_value.get.return_value.json.return_value = {
        "models": [{"name": inference.MODEL, "digest": "a" * 64}]}
    monkeypatch.setattr(inference.httpx, "Client", lambda **_: client)
    assert api.get("/readyz").status_code == 200
    replies = iter([VALID, SUPPORTED | {"relevant": False}])
    def fake_model(**kwargs):
        return SimpleNamespace(invoke=lambda *_: SimpleNamespace(
            response_metadata={"done_reason": "stop", "prompt_eval_count": 12, "eval_count": 4},
            content=json.dumps(next(replies))))
    monkeypatch.setattr(inference, "ChatOllama", fake_model)
    api.app.state.generate = inference.generate
    api.app.state.review = inference.review
    api.post("/v1/answers", json=QUERY)
    trace = api.app.state.traces[-1]
    assert trace["validationReason"] == "irrelevant"
    assert trace["modelRevision"] == "a" * 64
    assert (trace["inputTokens"], trace["outputTokens"]) == (24, 8)


@pytest.mark.parametrize("generation,review,reason", [
    ({}, SUPPORTED, "invalid_draft"),
    (VALID | {"quote": "別的話"}, SUPPORTED, "invalid_quote"),
    (VALID, {}, "invalid_review"),
    (VALID, SUPPORTED | {"claimsSupported": False}, "unsupported"),
    (VALID, SUPPORTED | {"answerSpeaker": "曾子"}, "speaker"),
])
def test_refusal_diagnostics_never_include_content(api, generation, review, reason):
    api.app.state.generate = lambda *_: generation
    api.app.state.review = lambda *_: review
    assert api.post("/v1/answers", json=QUERY).json()["status"] == "insufficient_evidence"
    trace, = api.app.state.traces
    assert trace["validationReason"] == reason
    assert SECRET_QUESTION not in json.dumps(trace)
    assert api.get("/metrics").json()["insufficientEvidenceTotal"] == 1


def test_concurrent_busy_and_unavailable_are_counted_once(api):
    def fail_during_generation(*_):
        response = api.post("/v1/answers", json=QUERY)
        assert response.status_code == 429
        assert response.headers["x-request-id"] == response.json()["requestId"]
        raise RuntimeError("offline")

    api.app.state.generate = fail_during_generation
    cid = api.post("/v1/conversations").json()["id"]
    res = api.post(f"/v1/conversations/{cid}/turns", json=QUERY | {"turnId": str(uuid4())})
    assert res.status_code == 503
    assert [t["outcome"] for t in api.app.state.traces] == ["busy", "model_unavailable"]
    assert api.app.state.traces[-1]["requestId"] == res.headers["x-request-id"]
    assert "generateMs" in api.app.state.traces[-1]["stageTimingsMs"]
    counts = api.get("/metrics").json()
    assert counts["requestsTotal"] == 2
    assert counts["busy429Total"] == counts["unavailable503Total"] == 1
