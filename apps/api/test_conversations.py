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

from mushroom_api import create_app
from mushroom_api.conversations import PostgresConversationStore, StaleLeaseError, request_hash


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


def test_followup_retrieval_uses_bounded_recent_history(monkeypatch):
    seen_queries = []

    def fake_retrieve(query):
        seen_queries.append(query)
        return ["analects.01.16"]

    app, headers_for = make_jwt_setup(monkeypatch, retrieve=fake_retrieve)
    with TestClient(app) as client:
        h_a = headers_for("user-a")
        cid = client.post("/v1/conversations", headers=h_a).json()["id"]
        for i in range(5):
            resp = client.post(
                f"/v1/conversations/{cid}/turns",
                json={"turnId": str(uuid4()), "question": f"Q{i}", "locale": "en"},
                headers=h_a,
            )
            assert resp.status_code == 200

    assert seen_queries[0] == "Q0"
    assert seen_queries[1] == "Q0 | Q1"
    # Bounded to last 3 prior user turns plus current question (Q1, Q2, Q3, Q4).
    assert seen_queries[4] == "Q1 | Q2 | Q3 | Q4"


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

            # Soft delete hides conversation immediately.
            assert client.delete(f"/v1/conversations/{cid}", headers=h_a).status_code == 204
            assert client.get(f"/v1/conversations/{cid}", headers=h_a).status_code == 404
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM auth.users WHERE id IN (%s, %s)", (user_a, user_b))
