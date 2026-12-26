"""Tests for owner-scoped conversations, idempotent turns, lease conflicts, and bounded follow-ups."""
import json
import os
from time import time
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
import httpx
import jwt
import psycopg
import pytest

from mushroom_api import create_app, inference
from mushroom_api.conversations import PostgresConversationStore, StaleLeaseError, request_hash


STANDALONE_QUESTION = inference.standalone_question
ISSUER = "http://127.0.0.1:54321/auth/v1"
VALID = {"status": "answered", "passageId": "analects.01.16", "quote": "患不知人也",
         "explanation": "Focus on understanding others."}
SUPPORTED = {"sourceSpeaker": "子", "answerSpeaker": "", "requiredTopic": "advice",
             "passageTopic": "knowing others", "relevant": True, "claimsSupported": True,
             "attributionCorrect": True}


def make_jwt_setup(monkeypatch, users="user-a,user-b", retrieve=None):
    priv = ec.generate_private_key(ec.SECP256R1())
    pub_jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(priv.public_key()))
    pub_jwk.update({"kid": "kid-conv", "alg": "ES256", "use": "sig"})

    monkeypatch.delenv("MUSHROOM_ZI_API_TOKEN", raising=False)
    monkeypatch.setenv("MUSHROOM_ZI_SUPABASE_ISSUER", ISSUER)
    monkeypatch.setenv("MUSHROOM_ZI_BETA_USERS", users)
    app = create_app(retrieve=retrieve, fetch_jwks=lambda _url: {"keys": [pub_jwk]})
    app.state.generate = lambda *_: VALID
    app.state.review = lambda *_: SUPPORTED

    def headers_for(sub: str):
        now = int(time())
        token = jwt.encode(
            {"iss": ISSUER, "aud": "authenticated", "sub": sub, "iat": now - 5, "exp": now + 300},
            priv,
            algorithm="ES256",
            headers={"kid": "kid-conv"},
        )
        return {"Authorization": f"Bearer {token}"}

    return app, headers_for


def test_conversation_lifecycle_and_thread_isolation(monkeypatch):
    app, headers_for = make_jwt_setup(monkeypatch)
    with TestClient(app) as client:
        h_a = headers_for("user-a")
        h_b = headers_for("user-b")

        created = client.post("/v1/conversations", headers=h_a)
        assert created.status_code == 201
        cid = created.json()["id"]

        assert [c["id"] for c in client.get("/v1/conversations", headers=h_a).json()["conversations"]] == [cid]
        assert client.get("/v1/conversations", headers=h_b).json()["conversations"] == []

        # Second user cannot read, post turns to, or delete user-a's thread.
        assert client.get(f"/v1/conversations/{cid}", headers=h_b).status_code == 404
        assert client.delete(f"/v1/conversations/{cid}", headers=h_b).status_code == 404
        turn_body = {"turnId": str(uuid4()), "question": "Hi", "locale": "en", "activePassageId": "analects.01.16"}
        assert client.post(f"/v1/conversations/{cid}/turns", json=turn_body, headers=h_b).status_code == 404

        # Owner deletes thread; reads immediately return 404.
        assert client.delete(f"/v1/conversations/{cid}", headers=h_a).status_code == 204
        assert client.get(f"/v1/conversations/{cid}", headers=h_a).status_code == 404
        assert client.get("/v1/conversations", headers=h_a).json()["conversations"] == []


def test_turn_idempotency_conflict_and_recovery(monkeypatch):
    app, headers_for = make_jwt_setup(monkeypatch)
    gen_calls = 0

    def counted_generate(*args):
        nonlocal gen_calls
        gen_calls += 1
        return VALID

    app.state.generate = counted_generate

    with TestClient(app) as client:
        h_a = headers_for("user-a")
        cid = client.post("/v1/conversations", headers=h_a).json()["id"]
        tid = str(uuid4())
        payload = {"turnId": tid, "question": "What does 1.16 advise?", "locale": "en",
                   "activePassageId": "analects.01.16"}

        first = client.post(f"/v1/conversations/{cid}/turns", json=payload, headers=h_a)
        assert first.status_code == 200
        assert first.json()["turnId"] == tid and first.json()["status"] == "answered"
        assert gen_calls == 1

        # Exact retry returns persisted response without re-running the model.
        retry = client.post(f"/v1/conversations/{cid}/turns", json=payload, headers=h_a)
        assert retry.status_code == 200 and retry.json() == first.json()
        assert gen_calls == 1

        # Reusing the same turnId with a different question returns 409 conflict.
        conflict = client.post(
            f"/v1/conversations/{cid}/turns",
            json=payload | {"question": "Different question?"},
            headers=h_a,
        )
        assert conflict.status_code == 409 and conflict.json()["code"] == "turn_conflict"

        # Turn recovery endpoint returns the committed result and transcript has 2 messages.
        recovered = client.get(f"/v1/conversations/{cid}/turns/{tid}", headers=h_a)
        assert recovered.status_code == 200 and recovered.json() == first.json()
        detail = client.get(f"/v1/conversations/{cid}", headers=h_a).json()
        assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
        assert [m["sequence"] for m in detail["messages"]] == [1, 2]


def test_followup_is_rewritten_once_for_search_draft_and_review(monkeypatch):
    queries, asked, seen = [], [], []

    def invoke(system, data, schema, *, examples=()):
        seen.append((data, examples))
        return {"question": "What does boldness turn into without propriety?"}

    app, headers = make_jwt_setup(monkeypatch, retrieve=lambda q: queries.append(q) or ["analects.01.16"])
    app.state.generate = lambda question, *_: asked.append(question.question) or VALID
    app.state.review = lambda question, *_: asked.append(question.question) or SUPPORTED
    monkeypatch.setattr(inference, "standalone_question", STANDALONE_QUESTION)
    monkeypatch.setattr(inference, "invoke", invoke)
    with TestClient(app, headers=headers("user-a")) as client:
        cid = client.post("/v1/conversations").json()["id"]
        for question in ("What does carefulness turn into?", "And boldness?"):
            assert client.post(f"/v1/conversations/{cid}/turns", json={
                "turnId": str(uuid4()), "question": question, "locale": "en"}).status_code == 200
        messages = client.get(f"/v1/conversations/{cid}").json()["messages"]
    first, rewritten = "What does carefulness turn into?", "What does boldness turn into without propriety?"
    assert queries == [first, rewritten] and asked == [first, first, rewritten, rewritten]
    # The first question needs no rewrite, and the reader's own words stay in the transcript.
    (data, examples), = seen
    assert first in data and VALID["explanation"] in data and "And boldness?" in data and examples
    assert messages[2]["text"] == "And boldness?"


@pytest.mark.parametrize("reply", [{}, {"question": "  "}, {"question": "x" * 501}, ValueError("not JSON")])
def test_failed_rewrite_keeps_the_readers_question(monkeypatch, reply):
    def invoke(*_, **__):
        if isinstance(reply, ValueError):
            raise json.JSONDecodeError("bad", "", 0)
        return reply

    monkeypatch.setattr(inference, "invoke", invoke)
    assert STANDALONE_QUESTION("And boldness?", "", [{"role": "user", "text": "Q"}]) == "And boldness?"


def test_followup_also_sees_the_passage_cited_last(monkeypatch):
    found, offered = ["analects.01.16", "analects.01.01", "analects.02.04"], []
    app, headers = make_jwt_setup(monkeypatch, retrieve=lambda _: list(found))
    app.state.generate = lambda question, texts, _: offered.append(list(texts)) or replies.pop(0)
    refused = {"status": "insufficient_evidence", "passageId": "", "quote": "", "explanation": ""}
    replies = [VALID, refused, VALID, VALID]
    with TestClient(app, headers=headers("user-a")) as client:
        cid = client.post("/v1/conversations").json()["id"]

        def ask(pid=None):
            assert client.post(f"/v1/conversations/{cid}/turns", json={"turnId": str(uuid4()), "question": "Why?",
                               "locale": "en", "activePassageId": pid}).status_code == 200

        ask()
        found[:] = ["analects.03.01", "analects.03.02", "analects.03.03"]
        ask()
        ask()  # A refusal in between does not lose the passage.
        ask("analects.01.16")  # An open passage stays the only source.
    assert offered == [["analects.01.16", "analects.01.01", "analects.02.04"],
                       *[["analects.01.16", "analects.03.01", "analects.03.02", "analects.03.03"]] * 2,
                       ["analects.01.16"]]


def test_model_failure_releases_turn_lease_for_retry(monkeypatch):
    app, headers_for = make_jwt_setup(monkeypatch)

    def offline(*args):
        raise httpx.ConnectError("ollama down")

    app.state.generate = offline
    with TestClient(app) as client:
        h_a = headers_for("user-a")
        cid = client.post("/v1/conversations", headers=h_a).json()["id"]
        tid = str(uuid4())
        payload = {"turnId": tid, "question": "Retry me", "locale": "en", "activePassageId": "analects.01.16"}

        assert client.post(f"/v1/conversations/{cid}/turns", json=payload, headers=h_a).status_code == 503

        app.state.generate = lambda *_: VALID
        recovered = client.post(f"/v1/conversations/{cid}/turns", json=payload, headers=h_a)
        assert recovered.status_code == 200 and recovered.json()["status"] == "answered"


def test_langgraph_checkpoint_reconciles_after_wipe_and_purges_on_delete(monkeypatch):
    seen_queries = []

    def fake_retrieve(query):
        seen_queries.append(query)
        return ["analects.01.16"]

    app, headers_for = make_jwt_setup(monkeypatch, retrieve=fake_retrieve)
    with TestClient(app) as client:
        h_a = headers_for("user-a")
        cid = client.post("/v1/conversations", headers=h_a).json()["id"]

        r1 = client.post(
            f"/v1/conversations/{cid}/turns",
            json={"turnId": str(uuid4()), "question": "Q0", "locale": "en"},
            headers=h_a,
        )
        assert r1.status_code == 200
        cfg = {"configurable": {"thread_id": cid}}
        snap1 = app.state.conv_graph._graph.get_state(cfg)
        assert snap1.values["completed_sequence"] == 2

        # Simulate restart / lost checkpoint: next turn must rebuild from transcript.
        app.state.conv_graph.purge_thread(cid)
        r2 = client.post(
            f"/v1/conversations/{cid}/turns",
            json={"turnId": str(uuid4()), "question": "Q1", "locale": "en"},
            headers=h_a,
        )
        assert r2.status_code == 200
        snap2 = app.state.conv_graph._graph.get_state(cfg)
        assert snap2.values["rebuilt_from_transcript"] is True
        assert snap2.values["completed_sequence"] == 4
        assert seen_queries == ["Q0", "Q1"]

        graph = app.state.conv_graph._graph
        graph.update_state(cfg, {"completed_sequence": 999, "summary": "stale"}, as_node="generate_and_verify")
        r3 = client.post(
            f"/v1/conversations/{cid}/turns",
            json={"turnId": str(uuid4()), "question": "Q2", "locale": "en"},
            headers=h_a,
        )
        assert r3.status_code == 200
        restored = graph.get_state(cfg).values
        assert restored["rebuilt_from_transcript"] is True
        assert restored["completed_sequence"] == 6
        assert "stale" not in restored["summary"]
        assert seen_queries[-1] == "Q2"

        # Deleting the conversation purges its LangGraph checkpoint.
        assert client.delete(f"/v1/conversations/{cid}", headers=h_a).status_code == 204
        snap_after = app.state.conv_graph._graph.get_state(cfg)
        assert not snap_after.values


def test_postgres_conversation_store_end_to_end(monkeypatch):
    dsn = os.getenv("MUSHROOM_ZI_TEST_DATABASE_URL", "").strip()
    if not dsn:
        pytest.skip("Set MUSHROOM_ZI_TEST_DATABASE_URL to run PostgreSQL conversation store tests")

    user_a = str(uuid4())
    user_b = str(uuid4())
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO auth.users (id, email) VALUES (%s, %s), (%s, %s)",
            (user_a, f"{user_a}@example.test", user_b, f"{user_b}@example.test"),
        )
    try:
        monkeypatch.setenv("MUSHROOM_ZI_DATABASE_URL", dsn)
        operator = uuid4().hex
        monkeypatch.setenv("MUSHROOM_ZI_API_TOKEN", operator)
        with TestClient(create_app()) as client:
            assert client.post("/v1/conversations", headers={"Authorization": f"Bearer {operator}"}).status_code == 403

        app, headers_for = make_jwt_setup(monkeypatch, users=f"{user_a},{user_b}")
        with TestClient(app) as client:
            h_a = headers_for(user_a)
            h_b = headers_for(user_b)

            cid = client.post("/v1/conversations", headers=h_a).json()["id"]
            assert client.get(f"/v1/conversations/{cid}", headers=h_b).status_code == 404

            tid = str(uuid4())
            payload = {"turnId": tid, "question": "What does 1.16 advise?", "locale": "en",
                       "activePassageId": "analects.01.16"}
            first = client.post(f"/v1/conversations/{cid}/turns", json=payload, headers=h_a)
            assert first.status_code == 200 and first.json()["status"] == "answered"

            # Idempotent retry + 409 conflict + turn recovery against real Postgres.
            retry = client.post(f"/v1/conversations/{cid}/turns", json=payload, headers=h_a)
            assert retry.status_code == 200 and retry.json() == first.json()
            assert client.post(
                f"/v1/conversations/{cid}/turns",
                json=payload | {"question": "Different?"},
                headers=h_a,
            ).status_code == 409
            assert client.get(f"/v1/conversations/{cid}/turns/{tid}", headers=h_a).json() == first.json()

            # Lease fencing rejects stale lease_version commits.
            store = PostgresConversationStore(dsn)
            tid2 = str(uuid4())
            h2 = request_hash("Next?", "en", "analects.01.16")
            claim = store.claim_turn(cid, user_a, tid2, h2)
            with pytest.raises(StaleLeaseError):
                store.commit_turn(cid, user_a, tid2, claim.lease_version - 1, h2, "Next?", first.json())
            store.release_turn(cid, user_a, claim.lease_version)

            # Deletion removes the stored transcript, not just access to it.
            assert client.delete(f"/v1/conversations/{cid}", headers=h_a).status_code == 204
            assert client.get(f"/v1/conversations/{cid}", headers=h_a).status_code == 404
            with psycopg.connect(dsn) as conn:
                assert conn.execute("SELECT count(*) FROM public.conversations WHERE id = %s", (cid,)).fetchone() == (0,)
                assert conn.execute("SELECT count(*) FROM public.messages WHERE conversation_id = %s", (cid,)).fetchone() == (0,)
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM auth.users WHERE id IN (%s, %s)", (user_a, user_b))

def test_delete_during_generation_cannot_restore_checkpoint(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    app, headers = make_jwt_setup(monkeypatch)
    started, resume = Event(), Event()

    def paused(*args):
        started.set()
        assert resume.wait(10)
        return VALID

    app.state.generate = paused
    with TestClient(app, headers=headers("user-a")) as client, ThreadPoolExecutor(1) as pool:
        cid = client.post("/v1/conversations").json()["id"]
        url = f"/v1/conversations/{cid}"
        payload = dict(turnId=str(uuid4()), locale="en", activePassageId="analects.01.16", question="Why?")
        pending = pool.submit(client.post, url + "/turns", json=payload)
        try:
            assert started.wait(5)
            assert client.delete(url).status_code == 204
        finally:
            resume.set()
        assert pending.result().status_code == 404
        assert client.get(url).status_code == 404
        assert not app.state.conv_graph._graph.get_state({"configurable": {"thread_id": cid}}).values


def test_repeated_text_keeps_distinct_turns(monkeypatch):
    queries = []
    app, headers = make_jwt_setup(monkeypatch, retrieve=lambda q: queries.append(q) or ["analects.01.16"])
    with TestClient(app, headers=headers("user-a")) as client:
        cid = client.post("/v1/conversations").json()["id"]
        for text in ("first", "second", "repeat", "repeat", "last"):
            response = client.post(f"/v1/conversations/{cid}/turns", json={
                "question": text, "locale": "en", "turnId": str(uuid4())})
            assert response.status_code == 200
        assert queries == ["first", "second", "repeat", "repeat", "last"]


def test_pinned_followup_history_is_bounded_after_checkpoint_loss(monkeypatch):
    calls = []
    app, headers = make_jwt_setup(monkeypatch)
    monkeypatch.setattr(inference, "standalone_question", lambda *args: calls.append(args) or "Standalone?")
    with TestClient(app, headers=headers("user-a")) as client:
        cid = client.post("/v1/conversations").json()["id"]
        url = f"/v1/conversations/{cid}/turns"
        for question in ["x" * 500, "A", "B", "C", "Explain that"]:
            if question == "Explain that":
                app.state.conv_graph.purge_thread(cid)
            result = client.post(url, json=dict(turnId=str(uuid4()), question=question,
                                 locale="en", activePassageId="analects.01.16"))
            assert result.json()["status"] == "answered"
    question, summary, recent = calls[-1]
    assert question == "Explain that" and summary == "x" * 400
    assert [m["text"] for m in recent[::2]] == ["A", "B", "C"]
    assert recent[-1] == {"role": "assistant", "text": VALID["explanation"]}
