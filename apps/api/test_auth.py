"""Tests for Supabase JWKS JWT authentication, key rotation, and beta allowlist."""
import json
from time import time

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
import httpx
import jwt
import pytest

from mushroom_api import create_app


ISSUER = "http://127.0.0.1:54321/auth/v1"
QUESTION = {"question": "What does the teacher advise?", "locale": "en", "activePassageId": "analects.01.16"}
VALID = {"status": "answered", "passageId": "analects.01.16", "quote": "患不知人也",
         "explanation": "Focus on understanding others."}
SUPPORTED = {"sourceSpeaker": "子", "answerSpeaker": "", "requiredTopic": "advice",
             "passageTopic": "knowing others", "relevant": True, "claimsSupported": True,
             "attributionCorrect": True}


def make_ec_keypair(kid: str):
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = kid
    public_jwk["alg"] = "ES256"
    public_jwk["use"] = "sig"
    return private_key, public_jwk


def mint_jwt(private_key, kid: str, **overrides):
    now = int(time())
    claims = {
        "iss": ISSUER,
        "aud": "authenticated",
        "sub": "user-beta-1",
        "iat": now - 5,
        "exp": now + 300,
    } | overrides
    return jwt.encode(claims, private_key, algorithm="ES256", headers={"kid": kid})


def build_beta_client(monkeypatch, jwks_fn, beta_users="user-beta-1", operator_token=""):
    if operator_token:
        monkeypatch.setenv("MUSHROOM_ZI_API_TOKEN", operator_token)
    else:
        monkeypatch.delenv("MUSHROOM_ZI_API_TOKEN", raising=False)
    monkeypatch.setenv("MUSHROOM_ZI_SUPABASE_ISSUER", ISSUER)
    monkeypatch.setenv("MUSHROOM_ZI_BETA_USERS", beta_users)
    app = create_app(fetch_jwks=jwks_fn)
    app.state.generate = lambda *_: VALID
    app.state.review = lambda *_: SUPPORTED
    return TestClient(app)


def test_allowlisted_beta_jwt_succeeds_and_non_beta_is_forbidden(monkeypatch):
    priv, pub_jwk = make_ec_keypair("kid-1")
    with build_beta_client(monkeypatch, lambda _url: {"keys": [pub_jwk]}) as client:
        beta_token = mint_jwt(priv, "kid-1", sub="user-beta-1")
        resp = client.post("/v1/answers", json=QUESTION, headers={"Authorization": f"Bearer {beta_token}"})
        assert resp.status_code == 200 and resp.json()["status"] == "answered"

        other_token = mint_jwt(priv, "kid-1", sub="user-not-invited")
        denied = client.post("/v1/answers", json=QUESTION, headers={"Authorization": f"Bearer {other_token}"})
        assert denied.status_code == 403 and denied.json()["code"] == "forbidden"


def test_empty_beta_allowlist_fails_closed(monkeypatch):
    priv, pub_jwk = make_ec_keypair("kid-1")
    with build_beta_client(monkeypatch, lambda _url: {"keys": [pub_jwk]}, beta_users="") as client:
        token = mint_jwt(priv, "kid-1", sub="user-beta-1")
        resp = client.post("/v1/answers", json=QUESTION, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 403 and resp.json()["code"] == "forbidden"


@pytest.mark.parametrize("bad_claims", [
    {"exp": int(time()) - 60},
    {"iss": "https://evil.example/auth/v1"},
    {"aud": "other-app"},
    {"sub": ""},
])
def test_invalid_jwt_claims_return_401(monkeypatch, bad_claims):
    priv, pub_jwk = make_ec_keypair("kid-1")
    with build_beta_client(monkeypatch, lambda _url: {"keys": [pub_jwk]}) as client:
        token = mint_jwt(priv, "kid-1", **bad_claims)
        resp = client.post("/v1/answers", json=QUESTION, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 401 and resp.json()["code"] == "unauthorized"


def test_rejects_hs256_algorithm_confusion(monkeypatch):
    _priv, pub_jwk = make_ec_keypair("kid-1")
    forged = jwt.encode(
        {"iss": ISSUER, "aud": "authenticated", "sub": "user-beta-1", "exp": int(time()) + 300},
        "shared-secret-with-at-least-32-bytes",
        algorithm="HS256",
        headers={"kid": "kid-1"},
    )
    with build_beta_client(monkeypatch, lambda _url: {"keys": [pub_jwk]}) as client:
        resp = client.post("/v1/answers", json=QUESTION, headers={"Authorization": f"Bearer {forged}"})
        assert resp.status_code == 401


def test_jwks_rotation_refreshes_once_for_new_kid(monkeypatch):
    priv1, pub1 = make_ec_keypair("kid-1")
    priv2, pub2 = make_ec_keypair("kid-2")
    calls = 0

    def fetch(_url):
        nonlocal calls
        calls += 1
        return {"keys": [pub1]} if calls == 1 else {"keys": [pub1, pub2]}

    with build_beta_client(monkeypatch, fetch) as client:
        t1 = mint_jwt(priv1, "kid-1")
        assert client.post("/v1/answers", json=QUESTION, headers={"Authorization": f"Bearer {t1}"}).status_code == 200
        assert calls == 1
        # Cached hit does not refetch JWKS.
        assert client.post("/v1/answers", json=QUESTION, headers={"Authorization": f"Bearer {t1}"}).status_code == 200
        assert calls == 1
        # Rotated kid triggers one refresh and succeeds.
        t2 = mint_jwt(priv2, "kid-2")
        assert client.post("/v1/answers", json=QUESTION, headers={"Authorization": f"Bearer {t2}"}).status_code == 200
        assert calls == 2
        # Unknown kid fails closed after refresh.
        t3 = mint_jwt(priv2, "kid-unknown")
        assert client.post("/v1/answers", json=QUESTION, headers={"Authorization": f"Bearer {t3}"}).status_code == 401


def test_jwks_outage_fails_closed_without_leaking_details(monkeypatch):
    priv, _pub = make_ec_keypair("kid-1")

    def broken(_url):
        raise httpx.ConnectError("internal-jwks-host-down")

    with build_beta_client(monkeypatch, broken) as client:
        token = mint_jwt(priv, "kid-1")
        resp = client.post("/v1/answers", json=QUESTION, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 503 and "internal-jwks-host-down" not in resp.text


def test_operator_token_and_beta_jwt_can_coexist(monkeypatch):
    priv, pub_jwk = make_ec_keypair("kid-1")
    op_token = "z" * 48
    with build_beta_client(monkeypatch, lambda _url: {"keys": [pub_jwk]}, operator_token=op_token) as client:
        assert client.post("/v1/answers", json=QUESTION, headers={"Authorization": f"Bearer {op_token}"}).status_code == 200
        beta_jwt = mint_jwt(priv, "kid-1")
        assert client.post("/v1/answers", json=QUESTION, headers={"Authorization": f"Bearer {beta_jwt}"}).status_code == 200


def test_cors_is_denied_by_default_and_limited_to_configured_origins(monkeypatch):
    _priv, pub_jwk = make_ec_keypair("kid-1")
    monkeypatch.delenv("MUSHROOM_ZI_CORS_ORIGINS", raising=False)
    with build_beta_client(monkeypatch, lambda _url: {"keys": [pub_jwk]}) as client:
        resp = client.options(
            "/v1/answers",
            headers={"Origin": "http://127.0.0.1:3000", "Access-Control-Request-Method": "POST"},
        )
        assert "access-control-allow-origin" not in resp.headers

    monkeypatch.setenv("MUSHROOM_ZI_CORS_ORIGINS", "http://127.0.0.1:3000")
    with build_beta_client(monkeypatch, lambda _url: {"keys": [pub_jwk]}) as client:
        allowed = client.options(
            "/v1/answers",
            headers={"Origin": "http://127.0.0.1:3000", "Access-Control-Request-Method": "POST"},
        )
        assert allowed.headers.get("access-control-allow-origin") == "http://127.0.0.1:3000"
        blocked = client.options(
            "/v1/answers",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
        )
        assert "access-control-allow-origin" not in blocked.headers
