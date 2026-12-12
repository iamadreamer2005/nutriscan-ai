"""Supabase JWT verification.

Identity comes only from a cryptographically verified JWT. Both Supabase
signing modes are supported:

* legacy symmetric ``HS256`` using ``SUPABASE_JWT_SECRET``;
* asymmetric ``RS256``/``ES256``/``EdDSA`` keys fetched from the project JWKS
  endpoint (``SUPABASE_JWKS_URL``, derived from ``SUPABASE_URL`` by default).

The admin/service-role key is never used to verify user tokens.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import jwt

from ..utils.errors import AuthError

logger = logging.getLogger(__name__)

DEMO_AUDIENCE = "nutriscan-demo"
DEMO_USER_ID = "00000000-0000-0000-0000-0000000000d0"
# Supabase issues anon/service_role tokens too. Only a real user token may act
# as a NutriScan user; accepting the others would bypass row ownership.
REQUIRED_ROLE = "authenticated"

ASYMMETRIC_ALGORITHMS = frozenset(
    {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "EdDSA"}
)
SUPPORTED_ALGORITHMS = ASYMMETRIC_ALGORITHMS | {"HS256"}


@dataclass
class CurrentUser:
    id: str
    email: str | None = None
    name: str | None = None
    avatar_url: str | None = None
    is_demo: bool = False
    claims: dict = field(default_factory=dict)


class AuthService:
    def __init__(
        self,
        jwt_secret: str,
        audience: str = "authenticated",
        issuer: str = "",
        demo_secret: str = "",
        allow_demo: bool = False,
        jwks_url: str = "",
        leeway_seconds: int = 30,
    ):
        self.jwt_secret = jwt_secret
        self.jwks_url = jwks_url
        self.audience = audience
        self.issuer = issuer or None
        self.demo_secret = demo_secret
        self.allow_demo = allow_demo
        self.leeway = leeway_seconds
        self._jwks_client = None

    def verify(self, token: str) -> CurrentUser:
        if not token:
            raise AuthError("Missing bearer token.")
        if not (self.jwt_secret or self.jwks_url) and not (
            self.allow_demo and self.demo_secret
        ):
            raise AuthError("Authentication is not configured on the server.")

        try:
            header = jwt.get_unverified_header(token)
            unverified = self._unverified_claims(token)
        except jwt.InvalidTokenError:
            raise AuthError("Invalid authentication token.")

        if unverified.get("aud") == DEMO_AUDIENCE:
            if not self.allow_demo:
                raise AuthError("Demo mode is disabled.")
            return self._verify_demo(token)

        return self._verify_supabase(token, header)

    def _verify_supabase(self, token: str, header: dict) -> CurrentUser:
        algorithm = header.get("alg")
        if algorithm not in SUPPORTED_ALGORITHMS:
            raise AuthError("Invalid authentication token.")

        if algorithm == "HS256":
            if not self.jwt_secret:
                raise AuthError("Authentication is not configured on the server.")
            key = self.jwt_secret
        else:
            if not self.jwks_url:
                raise AuthError(
                    "This project uses asymmetric signing keys but no JWKS URL is configured."
                )
            key = self._jwks_key(token)

        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=[algorithm],
                audience=self.audience,
                issuer=self.issuer,
                leeway=self.leeway,
                options={"require": ["exp", "sub"]},
            )
        except jwt.ExpiredSignatureError:
            raise AuthError("Your session has expired. Please sign in again.")
        except jwt.InvalidTokenError:
            raise AuthError("Invalid authentication token.")

        user_id = claims.get("sub")
        if not user_id or not isinstance(user_id, str):
            raise AuthError("Token does not identify a user.")
        if claims.get("role") != REQUIRED_ROLE or claims.get("is_anonymous") is True:
            raise AuthError("This token does not belong to an authenticated user.")

        metadata = claims.get("user_metadata") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        return CurrentUser(
            id=user_id,
            email=claims.get("email"),
            name=metadata.get("full_name") or metadata.get("name"),
            avatar_url=metadata.get("avatar_url"),
            is_demo=False,
            claims=claims,
        )

    def _jwks_key(self, token: str):
        try:
            if self._jwks_client is None:
                self._jwks_client = jwt.PyJWKClient(
                    self.jwks_url, cache_keys=True, lifespan=300
                )
            return self._jwks_client.get_signing_key_from_jwt(token).key
        except Exception as exc:  # network, parse or key-id failures
            # Never log the token itself.
            logger.warning("JWKS key lookup failed: %s", type(exc).__name__)
            raise AuthError("Invalid authentication token.")

    def _verify_demo(self, token: str) -> CurrentUser:
        try:
            claims = jwt.decode(
                token,
                self.demo_secret,
                algorithms=["HS256"],
                audience=DEMO_AUDIENCE,
                options={"require": ["exp", "sub"]},
            )
        except jwt.ExpiredSignatureError:
            raise AuthError("Your demo session has expired. Please reload the demo.")
        except jwt.InvalidTokenError:
            raise AuthError("Invalid demo token.")
        if claims.get("sub") != DEMO_USER_ID or claims.get("role") != REQUIRED_ROLE:
            raise AuthError("Invalid demo token.")
        return CurrentUser(
            id=DEMO_USER_ID,
            email="demo@nutriscan.local",
            name="Demo User (sample data)",
            is_demo=True,
            claims=claims,
        )

    @staticmethod
    def _unverified_claims(token: str) -> dict:
        try:
            claims = jwt.decode(token, options={"verify_signature": False})
        except jwt.InvalidTokenError:
            raise AuthError("Invalid authentication token.")
        return claims if isinstance(claims, dict) else {}


def create_demo_token(secret: str, ttl_hours: int = 12) -> str:
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    claims = {
        "sub": DEMO_USER_ID,
        "aud": DEMO_AUDIENCE,
        "email": "demo@nutriscan.local",
        "role": "authenticated",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=ttl_hours)).timestamp()),
    }
    return jwt.encode(claims, secret, algorithm="HS256")
