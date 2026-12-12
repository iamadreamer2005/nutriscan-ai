"""Production hardening helpers.

Two responsibilities:

* ``validate_runtime_config`` fails fast when ``ENVIRONMENT=production`` and a
  security-critical setting is missing or unsafe.
* ``apply_security_headers`` adds a strict, app-compatible security header set
  (CSP, HSTS, clickjacking and MIME-sniffing protection) to every response.
"""
from __future__ import annotations

from flask import request

_INSECURE_SECRET_MARKERS = (
    "dev-only",
    "change-me",
    "changeme",
    "replace-with",
    "insecure",
    "test-secret",
)


def _bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def validate_runtime_config(cfg) -> list[str]:
    """Raise RuntimeError when a production configuration is unsafe.

    Returns a list of non-fatal warnings. Development and test configurations
    are returned unchanged so local setup stays frictionless.
    """
    if not _bool(cfg.get("IS_PRODUCTION", False)) or _bool(cfg.get("TESTING", False)):
        return []

    problems: list[str] = []
    warnings: list[str] = []

    secret = str(cfg.get("SECRET_KEY") or "")
    if len(secret) < 32 or any(marker in secret.lower() for marker in _INSECURE_SECRET_MARKERS):
        problems.append(
            "FLASK_SECRET_KEY must be a random value of at least 32 characters."
        )

    if _bool(cfg.get("DEBUG", False)):
        problems.append("FLASK_DEBUG must be false in production.")

    origins = cfg.get("CORS_ORIGINS") or []
    if not origins:
        problems.append("CORS_ORIGINS must list your exact HTTPS frontend origin(s).")
    if "*" in origins:
        problems.append("CORS_ORIGINS must not contain '*' in production.")
    for origin in origins:
        if not str(origin).startswith("https://"):
            problems.append(f"CORS origin '{origin}' must use https:// in production.")

    if _bool(cfg.get("ALLOW_DEMO_MODE", False)):
        problems.append("ALLOW_DEMO_MODE must be false in production.")

    supabase_url = str(cfg.get("SUPABASE_URL") or "")
    anon_key = str(cfg.get("SUPABASE_ANON_KEY") or "")
    service_key = str(cfg.get("SUPABASE_SERVICE_ROLE_KEY") or "")
    if not supabase_url:
        problems.append("SUPABASE_URL is required in production.")
    elif not supabase_url.startswith("https://"):
        problems.append("SUPABASE_URL must use https://.")
    if not anon_key:
        problems.append("SUPABASE_ANON_KEY is required in production.")
    if not service_key:
        problems.append("SUPABASE_SERVICE_ROLE_KEY is required in production.")

    database_url = str(cfg.get("DATABASE_URL") or "").strip()
    if not service_key and (not database_url or database_url.lower() in {"memory", ":memory:"}):
        problems.append(
            "Configure Supabase or a durable DATABASE_URL; the in-memory store "
            "is not allowed in production."
        )

    if not cfg.get("SUPABASE_JWT_SECRET") and not cfg.get("SUPABASE_JWKS_URL"):
        problems.append(
            "Set SUPABASE_JWT_SECRET (legacy HS256) or SUPABASE_JWKS_URL "
            "(asymmetric signing keys) so JWTs can be verified."
        )

    if not cfg.get("TRUSTED_HOSTS"):
        warnings.append(
            "TRUSTED_HOSTS is empty. Set it to your deployed hostname to reject "
            "Host-header attacks."
        )
    if not _bool(cfg.get("TRUST_PROXY_HEADERS", False)):
        warnings.append(
            "TRUST_PROXY_HEADERS is false. Enable it only when running behind a "
            "trusted reverse proxy such as Render."
        )

    if problems:
        raise RuntimeError(
            "Refusing to start with an unsafe production configuration:\n - "
            + "\n - ".join(problems)
        )
    return warnings


def _content_security_policy(production: bool) -> str:
    directives = [
        "default-src 'self'",
        # Inline scripts were extracted to /js/*.js so no 'unsafe-inline' is
        # needed for script execution.
        "script-src 'self' https://cdn.jsdelivr.net",
        # Inline style attributes are used throughout the design system.
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com",
        "img-src 'self' data: https:",
        "connect-src 'self' https://*.supabase.co wss://*.supabase.co",
        "manifest-src 'self'",
        "worker-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
    if production:
        directives.append("upgrade-insecure-requests")
    return "; ".join(directives) + ";"


def apply_security_headers(response, *, production: bool):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(self), microphone=(), geolocation=(), payment=(), usb=()",
    )
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")

    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"

    if response.mimetype == "text/html":
        response.headers.setdefault(
            "Content-Security-Policy", _content_security_policy(production)
        )

    if production:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response
