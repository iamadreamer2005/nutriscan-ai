"""NutriScan AI backend application package.

Creates the Flask app, wires services into ``app.extensions["nutriscan"]``,
applies production security middleware and registers all blueprints.
"""
from __future__ import annotations

import logging
import os
import re
import time
import uuid

from flask import Flask, g, jsonify, redirect, request, send_from_directory
from flask_compress import Compress
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix

from .agents.coordinator import AnalysisCoordinator
from .agents.prompts import REVIEWER_ROLES
from .config import Config
from .routes.account import account_bp
from .routes.analysis import analysis_bp
from .routes.auth_routes import auth_bp
from .routes.compare import compare_bp
from .routes.health import health_bp
from .routes.history import history_bp
from .routes.products import products_bp
from .routes.profile import profile_bp
from .services.analysis_service import AnalysisService
from .services.auth import AuthService
from .services.demo_seed import seed_demo_data
from .services.nvidia_client import NvidiaClient
from .services.openfoodfacts import OpenFoodFactsClient
from .services.usda_fdc import UsdaFdcClient
from .services.repository import MemoryRepository, SupabaseRepository
from .services.sql_repository import SqlRepository
from .utils.decorators import build_rate_limiter
from .utils.errors import ApiError, register_error_handlers
from .utils.logging_utils import (
    configure_logging,
    reset_request_id,
    set_request_id,
)
from .utils.production import apply_security_headers, validate_runtime_config

logger = logging.getLogger(__name__)

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_CACHEABLE_EXTENSIONS = {".css", ".js", ".svg", ".png", ".ico", ".jpg", ".jpeg", ".webp"}
_MONITORING_PATHS = {"/api/health", "/api/ready"}


def _build_repository(config) -> tuple[object, str]:
    """Select the storage backend from the effective app config.

    Priority:
    1. Supabase (production) when the URL and service-role key are present.
    2. Local SQLAlchemy database when DATABASE_URL is configured.
    3. Explicit in-memory store for tests and throwaway demos.
    """
    supabase_url = str(config.get("SUPABASE_URL") or "")
    service_key = str(config.get("SUPABASE_SERVICE_ROLE_KEY") or "")
    database_url = str(config.get("DATABASE_URL") or "").strip()
    if supabase_url and service_key:
        repo = SupabaseRepository(
            supabase_url, service_key, anon_key=str(config.get("SUPABASE_ANON_KEY") or "")
        )
        return repo, "supabase"
    if database_url and database_url.lower() not in {"memory", ":memory:"}:
        logger.info("Supabase not configured - using local SQLAlchemy database.")
        return SqlRepository(database_url), "sqlalchemy"
    if not config.get("ALLOW_MEMORY_DB", False):
        raise RuntimeError(
            "No database is configured. Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY, "
            "or set DATABASE_URL, or enable ALLOW_MEMORY_DB for local development."
        )
    logger.warning(
        "No database configured - using an IN-MEMORY store. "
        "This is for local development only; data is lost on restart."
    )
    return MemoryRepository(), "memory"


def _request_id() -> str:
    supplied = request.headers.get("X-Request-ID", "")
    if supplied and _REQUEST_ID_RE.match(supplied):
        return supplied
    return str(uuid.uuid4())


def create_app(config_object: type[Config] = Config) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config.from_object(config_object)
    # app.config is the single source of truth from here on. Tests and wrappers
    # can override a value after from_object() and services still see it.
    cfg = app.config
    configure_logging(cfg.get("LOG_LEVEL", "INFO"))

    # Fail fast on unsafe production settings before any service is built.
    for warning in validate_runtime_config(cfg):
        logger.warning(warning)

    if cfg.get("TRUST_PROXY_HEADERS"):
        # Render terminates TLS and proxies the real client IP/scheme. Only
        # then is X-Forwarded-For trusted for rate limiting.
        app.wsgi_app = ProxyFix(
            app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1
        )

    # Compression: gzip/deflate only (broadest client support) and no streaming
    # compression. Flask-Compress streams static files and, on Python 3.14 with
    # the zstd/brotli backends, can emit a truncated body while the browser waits
    # for the original Content-Length. Static assets are compressed by the host
    # (Render/nginx); API JSON below is small and non-streamed, so gzip applies.
    cfg.setdefault("COMPRESS_ALGORITHM", ["gzip", "deflate"])
    cfg.setdefault("COMPRESS_ALGORITHM_STREAMING", [])
    cfg.setdefault("COMPRESS_STREAMS", False)
    cfg.setdefault("COMPRESS_MIN_SIZE", 500)
    Compress(app)

    CORS(
        app,
        resources={r"/api/*": {"origins": cfg.get("CORS_ORIGINS") or []}},
        allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After"],
        methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        max_age=600,
    )

    repository, backend_name = _build_repository(cfg)

    nvidia = NvidiaClient(
        api_key=cfg.get("NVIDIA_API_KEY", ""),
        model=cfg.get("NVIDIA_MODEL"),
        api_url=cfg.get("NVIDIA_API_URL", ""),
        timeout=cfg.get("NVIDIA_TIMEOUT_SECONDS", 45.0),
        max_tokens=cfg.get("NVIDIA_MAX_TOKENS", 4096),
        temperature=cfg.get("NVIDIA_TEMPERATURE", 0.2),
        base_url=cfg.get("NVIDIA_BASE_URL"),
        reasoning_effort=cfg.get("NVIDIA_REASONING_EFFORT"),
    )
    if not nvidia.enabled:
        logger.warning("NVIDIA_API_KEY is not set - AI analyses will use the rule-based engine.")

    off_client = OpenFoodFactsClient(
        base_url=cfg.get("OFF_BASE_URL"),
        user_agent=cfg.get("OFF_USER_AGENT"),
        timeout=cfg.get("OFF_TIMEOUT_SECONDS", 10.0),
    )
    usda_client = UsdaFdcClient(
        api_key=cfg.get("USDA_FDC_API_KEY", ""),
        base_url=cfg.get("USDA_FDC_BASE_URL"),
        timeout=cfg.get("USDA_FDC_TIMEOUT_SECONDS", 10.0),
    )
    if not usda_client.enabled:
        logger.info("USDA_FDC_API_KEY is not set - using Open Food Facts only for product data.")

    auth_service = AuthService(
        jwt_secret=cfg.get("SUPABASE_JWT_SECRET", ""),
        audience=cfg.get("SUPABASE_JWT_AUDIENCE", "authenticated"),
        issuer=cfg.get("SUPABASE_JWT_ISSUER", ""),
        demo_secret=cfg.get("DEMO_JWT_SECRET", ""),
        allow_demo=bool(cfg.get("ALLOW_DEMO_MODE", False)),
        jwks_url=cfg.get("SUPABASE_JWKS_URL", ""),
        leeway_seconds=cfg.get("JWT_LEEWAY_SECONDS", 30),
    )

    coordinator = AnalysisCoordinator(nvidia)
    limiter = build_rate_limiter(cfg)
    app.extensions["nutriscan"] = {
        "repo": repository,
        "repo_backend": backend_name,
        "nvidia": nvidia,
        "off": off_client,
        "usda": usda_client,
        "auth": auth_service,
        "analysis": AnalysisService(coordinator),
        "limiter": limiter,
    }
    seed_demo_data(repository, enabled=bool(cfg.get("ALLOW_DEMO_MODE")), backend_name=backend_name)

    register_error_handlers(app)

    @app.before_request
    def _before_request():
        # Correlation id for logs and support, accepted from a trusted proxy
        # only when it matches a strict safe pattern.
        g.request_id = _request_id()
        g.request_started = time.perf_counter()
        g.request_id_token = set_request_id(g.request_id)

        if app.config.get("FORCE_HTTPS") and not request.is_secure:
            if request.path not in _MONITORING_PATHS:
                url = request.url.replace("http://", "https://", 1)
                return redirect(url, code=308)

        if (
            request.path.startswith("/api/")
            and request.path not in _MONITORING_PATHS
            and request.method != "OPTIONS"
        ):
            limiter.check(request.remote_addr or "unknown")

    @app.after_request
    def _after_request(response):
        apply_security_headers(
            response, production=bool(app.config.get("IS_PRODUCTION"))
        )
        response.headers["X-Request-ID"] = getattr(g, "request_id", "-")

        started = getattr(g, "request_started", None)
        if started is not None and request.path not in _MONITORING_PATHS:
            elapsed_ms = (time.perf_counter() - started) * 1000
            app.logger.info(
                "%s %s -> %s %.1fms", request.method, request.path, response.status_code, elapsed_ms
            )
        return response

    @app.teardown_request
    def _teardown_request(_exc):
        token = getattr(g, "request_id_token", None)
        if token is not None:
            reset_request_id(token)

    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(products_bp)
    app.register_blueprint(analysis_bp)
    app.register_blueprint(history_bp)
    app.register_blueprint(account_bp)
    app.register_blueprint(compare_bp)

    _register_web_routes(app)
    return app


def _register_web_routes(app: Flask) -> None:
    web_dir = app.config.get("WEB_DIR")

    def send_web_file(filename: str):
        response = send_from_directory(web_dir, filename)
        extension = os.path.splitext(filename)[1].lower()
        if filename == "service-worker.js":
            # Updates must be picked up immediately.
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        elif extension in _CACHEABLE_EXTENSIONS:
            seconds = int(app.config.get("STATIC_CACHE_SECONDS", 0))
            if seconds > 0:
                response.headers["Cache-Control"] = f"public, max-age={seconds}"
            else:
                response.headers["Cache-Control"] = "no-cache"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.route("/")
    def index():  # noqa: D401 - simple route
        return send_web_file("index.html")

    @app.route("/<path:filename>")
    def web_files(filename: str):
        if filename.startswith("api/"):
            raise ApiError("Endpoint not found.", status_code=404, code="not_found")
        full = os.path.abspath(os.path.join(web_dir, filename))
        root = os.path.abspath(web_dir)
        try:
            inside_web_dir = os.path.commonpath([root, full]) == root
        except ValueError:  # different drives on Windows
            inside_web_dir = False
        if not inside_web_dir:
            raise ApiError("Endpoint not found.", status_code=404, code="not_found")
        if os.path.isfile(full):
            return send_web_file(filename)
        # Allow clean URLs such as /dashboard (served from dashboard.html).
        html_candidate = f"{filename}.html"
        if os.path.isfile(os.path.join(web_dir, html_candidate)):
            return send_web_file(html_candidate)
        return send_web_file("404.html"), 404

    @app.get("/api/config")
    def public_config():
        """Public bootstrap values only. No secrets, ever."""
        return jsonify(
            {
                "supabase_url": app.config.get("SUPABASE_URL", ""),
                "supabase_anon_key": app.config.get("SUPABASE_ANON_KEY", ""),
                "demo_mode_available": bool(app.config.get("ALLOW_DEMO_MODE")),
                "ai_enabled": bool(app.extensions["nutriscan"]["nvidia"].enabled),
                "ai_model": app.config.get("NVIDIA_MODEL"),
                "ai_reasoning_effort": app.config.get("NVIDIA_REASONING_EFFORT", "medium"),
                "ai_reviewers": REVIEWER_ROLES,
                "storage_backend": app.extensions["nutriscan"]["repo_backend"],
                "app_version": app.config.get("APP_VERSION", "1.0.0"),
            }
        )
