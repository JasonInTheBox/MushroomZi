"""Operator token and Supabase JWKS JWT authentication with beta allowlist."""
from dataclasses import dataclass
import os
import secrets
from threading import Lock
from time import monotonic
from typing import Callable, Literal

import httpx
import jwt
from jwt import InvalidTokenError
from starlette.exceptions import HTTPException


ALLOWED_ALGORITHMS = ("ES256", "RS256")
JWKS_CACHE_TTL_SECONDS = 300.0


@dataclass(frozen=True)
class Caller:
    kind: Literal["operator", "beta_user"]
    subject: str


class JwksVerifier:
    """Verify Supabase access JWTs against cached public JWKS with single rotation refresh."""

    def __init__(
        self,
        issuer: str,
        jwks_url: str,
        audience: str = "authenticated",
        beta_users: frozenset[str] = frozenset(),
        fetch_jwks: Callable[[str], dict] | None = None,
        ttl_seconds: float = JWKS_CACHE_TTL_SECONDS,
    ):
        self.issuer = issuer.rstrip("/")
        self.jwks_url = jwks_url
        self.audience = audience
        self.beta_users = beta_users
        self._fetch_jwks = fetch_jwks or self._http_fetch_jwks
        self._ttl_seconds = ttl_seconds
        self._lock = Lock()
        self._keys: dict[str, object] = {}
        self._expires_at = 0.0

    @staticmethod
    def _http_fetch_jwks(url: str) -> dict:
        with httpx.Client(trust_env=False, timeout=5) as client:
            response = client.get(url)
            response.raise_for_status()
            return response.json()

    def _load_keys(self, force: bool = False) -> dict[str, object]:
        now = monotonic()
        with self._lock:
            if not force and self._keys and now < self._expires_at:
                return self._keys
            raw = self._fetch_jwks(self.jwks_url)
            keys = {}
            for item in raw.get("keys", []):
                kid = item.get("kid")
                if not kid:
                    continue
                keys[kid] = jwt.PyJWK.from_dict(item).key
            self._keys = keys
            self._expires_at = now + self._ttl_seconds
            return self._keys

    def _resolve_key(self, kid: str):
        keys = self._load_keys(force=False)
        if kid in keys:
            return keys[kid]
        # Key rotation: refresh once on unknown kid before rejecting.
        keys = self._load_keys(force=True)
        return keys.get(kid)

    def verify(self, token: str) -> Caller:
        try:
            header = jwt.get_unverified_header(token)
        except InvalidTokenError:
            raise HTTPException(401, "unauthorized") from None

        alg = header.get("alg")
        kid = header.get("kid")
        if alg not in ALLOWED_ALGORITHMS or not kid:
            raise HTTPException(401, "unauthorized")

        try:
            key = self._resolve_key(kid)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, jwt.PyJWKError):
            raise HTTPException(503, "auth_unavailable") from None
        if key is None:
            raise HTTPException(401, "unauthorized")

        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=[alg],
                issuer=self.issuer,
                audience=self.audience,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except InvalidTokenError:
            raise HTTPException(401, "unauthorized") from None

        subject = str(claims.get("sub", "")).strip()
        if not subject:
            raise HTTPException(401, "unauthorized")
        if subject not in self.beta_users:
            raise HTTPException(403, "forbidden")
        return Caller(kind="beta_user", subject=subject)


def build_authenticator(fetch_jwks: Callable[[str], dict] | None = None):
    raw_token = os.getenv("MUSHROOM_ZI_API_TOKEN", "")
    operator_token = None
    if raw_token:
        if len(raw_token) < 32 or not raw_token.isascii() or any(c.isspace() for c in raw_token):
            raise RuntimeError("Set a private MUSHROOM_ZI_API_TOKEN of at least 32 ASCII characters")
        operator_token = raw_token

    issuer = os.getenv("MUSHROOM_ZI_SUPABASE_ISSUER", "").strip()
    verifier = None
    if issuer:
        jwks_url = os.getenv("MUSHROOM_ZI_SUPABASE_JWKS_URL", "").strip() or (
            f"{issuer.rstrip('/')}/.well-known/jwks.json"
        )
        audience = os.getenv("MUSHROOM_ZI_SUPABASE_AUDIENCE", "authenticated").strip() or "authenticated"
        beta_users = frozenset(
            item.strip()
            for item in os.getenv("MUSHROOM_ZI_BETA_USERS", "").split(",")
            if item.strip()
        )
        verifier = JwksVerifier(
            issuer=issuer,
            jwks_url=jwks_url,
            audience=audience,
            beta_users=beta_users,
            fetch_jwks=fetch_jwks,
        )

    if operator_token is None and verifier is None:
        raise RuntimeError(
            "Configure MUSHROOM_ZI_API_TOKEN (>=32 ASCII chars) or MUSHROOM_ZI_SUPABASE_ISSUER"
        )

    def authenticate(authorization: str) -> Caller:
        if not authorization.startswith("Bearer "):
            raise HTTPException(401, "unauthorized")
        credential = authorization.removeprefix("Bearer ")
        if operator_token and secrets.compare_digest(credential.encode(), operator_token.encode()):
            return Caller(kind="operator", subject="operator")
        if verifier is not None:
            return verifier.verify(credential)
        raise HTTPException(401, "unauthorized")

    return authenticate
