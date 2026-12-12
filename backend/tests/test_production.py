"""Production-hardening tests: config validation, headers, auth, probes."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

import app.services.auth as auth_module
from app import create_app
from app.config import Config, TestConfig
from app.services.auth import AuthService
from app.utils.errors import AuthError
from app.utils.production import validate_runtime_config
from tests.conftest import make_token


def _good_production_config() -> dict:
    return {
        "IS_PRODUCTION": True,
        "TESTING": False,
        "SECRET_KEY": "x" * 48,
        "DEBUG": False,
        "CORS_ORIGINS": ["https://nutriscan.example.com"],
        "ALLOW_DEMO_MODE": False,
        "SUPABASE_URL": "https://project.supabase.co",
        "SUPABASE_ANON_KEY": "anon-key",
        "SUPABASE_SERVICE_ROLE_KEY": "service-key",
        "SUPABASE_JWT_SECRET": "j" * 40,
        "SUPABASE_JWKS_URL": "",
        "DATABASE_URL": "",
        "TRUSTED_HOSTS": ["nutriscan.example.com"],
        "TRUST_PROXY_HEADERS": True,
    }


def test_production_config_validation_accepts_safe_config():
    assert validate_runtime_config(_good_production_config()) == []


@pytest.mark.parametrize(
    "mutation, expected",
    [
        ({"SECRET_KEY": "dev-only-insecure-secret-change-me"}, "FLASK_SECRET_KEY"),
        ({"ALLOW_DEMO_MODE": True}, "ALLOW_DEMO_MODE"),
        ({"DEBUG": True}, "FLASK_DEBUG"),
        ({"CORS_ORIGINS": ["*"]}, "CORS_ORIGINS"),
        ({"CORS_ORIGINS": ["http://example.com"]}, "https"),
        ({"SUPABASE_SERVICE_ROLE_KEY": ""}, "SUPABASE_SERVICE_ROLE_KEY"),
        ({"SUPABASE_JWT_SECRET": "", "SUPABASE_JWKS_URL": ""}, "SUPABASE_JWT_SECRET"),
        ({"SUPABASE_URL": ""}, "SUPABASE_URL"),
        ({"CORS_ORIGINS": []}, "CORS_ORIGINS"),
    ],
)
def test_production_config_validation_rejects_unsafe_values(mutation, expected):
    config = {**_good_production_config(), **mutation}
    with pytest.raises(RuntimeError) as excinfo:
        validate_runtime_config(config)
    assert expected in str(excinfo.value)


def test_test_and_development_configs_are_not_blocked():
    assert validate_runtime_config({"IS_PRODUCTION": False}) == []
    assert validate_runtime_config({"IS_PRODUCTION": True, "TESTING": True}) == []


def test_security_headers_and_request_id(client):
    response = client.get("/dashboard.html", headers={"X-Request-ID": "test-req-1"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "test-req-1"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    script_src = [
        part for part in response.headers["Content-Security-Policy"].split(";")
        if part.strip().startswith("script-src")
    ][0]
    assert "unsafe-inline" not in script_src


def test_api_responses_are_not_cached(client):
    response = client.get("/api/config")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Request-ID"]


def test_service_worker_is_never_cached(client):
    response = client.get("/service-worker.js")
    assert response.status_code == 200
    assert "no-store" in response.headers["Cache-Control"]


def test_api_errors_are_json_and_include_request_id(client):
    response = client.get(
        "/api/does-not-exist", headers={"X-Request-ID": "err-req-1"}
    )
    assert response.status_code == 404
    assert response.is_json
    assert response.get_json()["error"]["request_id"] == "err-req-1"


def test_html_errors_render_the_404_page(client):
    response = client.get("/this-page-does-not-exist")
    assert response.status_code == 404
    assert response.mimetype == "text/html"
    assert b"Page not found" in response.data


def test_readiness_probe_reports_storage(client):
    response = client.get("/api/ready")
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "ready"
    assert body["checks"]["storage"] == "ok"


def test_readiness_probe_fails_when_storage_is_down(client, app):
    app.extensions["nutriscan"]["repo"].healthy = lambda: False
    response = client.get("/api/ready")
    assert response.status_code == 503
    assert response.get_json()["status"] == "unavailable"


class _LimitedConfig(TestConfig):
    RATE_LIMIT_PER_MINUTE = 2


def test_rate_limit_returns_429_and_retry_after():
    application = create_app(_LimitedConfig)
    test_client = application.test_client()
    headers = {"Authorization": f"Bearer {make_token()}"}
    assert test_client.get("/api/profile", headers=headers).status_code == 200
    assert test_client.get("/api/profile", headers=headers).status_code == 200
    limited = test_client.get("/api/profile", headers=headers)
    assert limited.status_code == 429
    assert limited.headers["Retry-After"].isdigit()
    assert limited.get_json()["error"]["code"] == "rate_limited"


def test_unsupported_jwt_algorithm_is_rejected():
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "user-1",
            "aud": "authenticated",
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        "s" * 40,
        algorithm="HS512",
    )
    service = AuthService("s" * 40)
    with pytest.raises(AuthError):
        service.verify(token)


def test_asymmetric_token_is_verified_through_jwks(monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "user-rsa",
            "aud": "authenticated",
            "role": "authenticated",
            "exp": int((now + timedelta(hours=1)).timestamp()),
            "user_metadata": {"full_name": "RSA User"},
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )

    class FakeKey:
        def __init__(self, key):
            self.key = key

    class FakeJWKClient:
        def __init__(self, *args, **kwargs):
            pass

        def get_signing_key_from_jwt(self, _token):
            return FakeKey(public_key)

    monkeypatch.setattr(auth_module.jwt, "PyJWKClient", FakeJWKClient)
    service = AuthService(
        "", jwks_url="https://project.supabase.co/auth/v1/.well-known/jwks.json"
    )
    user = service.verify(token)
    assert user.id == "user-rsa"
    assert user.name == "RSA User"


def test_asymmetric_token_without_jwks_is_rejected():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "user-rsa",
            "aud": "authenticated",
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        private_key,
        algorithm="RS256",
    )
    with pytest.raises(AuthError):
        AuthService("").verify(token)


class _ProductionHeadersConfig(Config):
    TESTING = False
    ENVIRONMENT = "production"
    IS_PRODUCTION = True
    SECRET_KEY = "p" * 48
    DEBUG = False
    ALLOW_DEMO_MODE = False
    CORS_ORIGINS = ["https://nutriscan.example.com"]
    SUPABASE_URL = "https://project.supabase.co"
    SUPABASE_ANON_KEY = "anon"
    SUPABASE_SERVICE_ROLE_KEY = "service"
    SUPABASE_JWT_SECRET = "j" * 40
    SUPABASE_JWKS_URL = ""
    DATABASE_URL = ""
    ALLOW_MEMORY_DB = False
    NVIDIA_API_KEY = ""
    FORCE_HTTPS = False
    TRUST_PROXY_HEADERS = False
    TRUSTED_HOSTS = []


def test_production_adds_hsts():
    application = create_app(_ProductionHeadersConfig)
    response = application.test_client().get("/api/config")
    assert response.status_code == 200
    assert "max-age=31536000" in response.headers["Strict-Transport-Security"]


def test_compression_avoids_streaming_and_risky_algorithms(app):
    """Static files are streamed by Flask; compressing the stream truncated bodies.

    Regression guard for the brotli/zstd streamed-response bug that made the
    browser hang on partially downloaded pages when it advertised ``br``/``zstd``.
    """
    assert app.config["COMPRESS_STREAMS"] is False
    assert app.config["COMPRESS_ALGORITHM_STREAMING"] == []
    assert set(app.config["COMPRESS_ALGORITHM"]) <= {"gzip", "deflate"}


def test_static_asset_is_complete_when_client_advertises_many_encodings(client, app):
    path = os.path.join(app.config["WEB_DIR"], "index.html")
    with open(path, "rb") as handle:
        expected = handle.read()

    response = client.get(
        "/index.html",
        headers={"Accept-Encoding": "deflate, gzip, br, zstd"},
    )

    assert response.status_code == 200
    assert response.headers.get("Content-Encoding", "") not in {"br", "zstd"}
    assert response.get_data() == expected
