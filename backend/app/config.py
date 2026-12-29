"""Application configuration.

All secrets are read from environment variables (see backend/.env.example).
Nothing sensitive is ever hard-coded here.
"""
import os
from datetime import timedelta

from dotenv import load_dotenv

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Load backend/.env if present. Variables already in the real environment win.
load_dotenv(os.path.join(BACKEND_DIR, ".env"))


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: str = "") -> list[str]:
    raw = os.getenv(name, default) or ""
    return [item.strip() for item in raw.split(",") if item.strip()]


class Config:
    """Default configuration.

    Set ``ENVIRONMENT=production`` to enable fail-fast validation of the
    security-critical settings (see ``app.utils.production``).
    """

    # --- Runtime ---------------------------------------------------------
    ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()
    IS_PRODUCTION = ENVIRONMENT == "production"
    APP_VERSION = os.getenv("APP_VERSION", "1.0.0")

    # --- Flask -----------------------------------------------------------
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "dev-only-insecure-secret-change-me")
    JSON_SORT_KEYS = False
    MAX_CONTENT_LENGTH = 1 * 1024 * 1024  # 1 MB request cap
    # Flask 3.1+ rejects requests whose Host header is not in this list.
    TRUSTED_HOSTS = _env_list("TRUSTED_HOSTS", "")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = IS_PRODUCTION
    PREFERRED_URL_SCHEME = "https" if IS_PRODUCTION else "http"

    # --- Server ----------------------------------------------------------
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = int(os.getenv("PORT", "5000"))
    DEBUG = _env_bool("FLASK_DEBUG", False)
    # Render/Heroku-style platforms terminate TLS and forward the real scheme
    # and client IP in proxy headers. Only enable behind a trusted proxy.
    TRUST_PROXY_HEADERS = _env_bool("TRUST_PROXY_HEADERS", IS_PRODUCTION)
    FORCE_HTTPS = _env_bool("FORCE_HTTPS", IS_PRODUCTION)
    # Seconds to cache CSS/JS/icon assets in the browser.
    STATIC_CACHE_SECONDS = int(os.getenv("STATIC_CACHE_SECONDS", "3600"))

    # --- CORS ------------------------------------------------------------
    # Comma separated list of allowed browser origins. "*" is only acceptable
    # during local development.
    CORS_ORIGINS = _env_list("CORS_ORIGINS", "http://localhost:5000,http://127.0.0.1:5000")

    # --- Supabase --------------------------------------------------------
    SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
    SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")
    SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    # Legacy symmetric JWT secret from Supabase project settings.
    SUPABASE_JWT_SECRET = os.getenv("SUPABASE_JWT_SECRET", "")
    # Asymmetric signing keys (RS256/ES256) are verified through the project's
    # JWKS endpoint. Derived from SUPABASE_URL when not set explicitly.
    SUPABASE_JWKS_URL = os.getenv("SUPABASE_JWKS_URL", "") or (
        f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json" if SUPABASE_URL else ""
    )
    SUPABASE_JWT_AUDIENCE = os.getenv("SUPABASE_JWT_AUDIENCE", "authenticated")
    SUPABASE_JWT_ISSUER = os.getenv("SUPABASE_JWT_ISSUER", "")
    JWT_LEEWAY_SECONDS = int(os.getenv("JWT_LEEWAY_SECONDS", "30"))
    # Only used to sign tokens for the explicitly enabled demo mode. Production
    # validation rejects ALLOW_DEMO_MODE=True, so this never protects real data.
    DEMO_JWT_SECRET = os.getenv(
        "DEMO_JWT_SECRET", "nutriscan-local-demo-secret-change-me"
    )

    # --- NVIDIA NIM ------------------------------------------------------
    # One shared client/configuration is used for every AI feature. The base
    # URL and reasoning effort are part of that shared contract.
    NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "")
    NVIDIA_BASE_URL = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1").rstrip("/")
    # Optional explicit override for the full chat-completions URL.
    NVIDIA_API_URL = os.getenv("NVIDIA_API_URL", "") or (
        f"{NVIDIA_BASE_URL}/chat/completions"
    )
    NVIDIA_MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
    NVIDIA_REASONING_EFFORT = os.getenv("NVIDIA_REASONING_EFFORT", "medium")
    NVIDIA_TIMEOUT_SECONDS = float(os.getenv("NVIDIA_TIMEOUT_SECONDS", "45"))
    NVIDIA_MAX_TOKENS = int(os.getenv("NVIDIA_MAX_TOKENS", "4096"))
    NVIDIA_TEMPERATURE = float(os.getenv("NVIDIA_TEMPERATURE", "0.2"))

    # --- Open Food Facts ------------------------------------------------
    OFF_BASE_URL = os.getenv("OFF_BASE_URL", "https://world.openfoodfacts.org")
    OFF_TIMEOUT_SECONDS = float(os.getenv("OFF_TIMEOUT_SECONDS", "10"))
    # Open Food Facts asks every client to identify itself.
    OFF_USER_AGENT = os.getenv(
        "OFF_USER_AGENT", "NutriScanAI/1.0 (VTU academic project; contact: student@example.com)"
    )

    # --- USDA FoodData Central (optional verified-nutrition fallback) ------
    USDA_FDC_API_KEY = os.getenv("USDA_FDC_API_KEY", "").strip()
    USDA_FDC_BASE_URL = os.getenv("USDA_FDC_BASE_URL", "https://api.nal.usda.gov/fdc/v1").rstrip("/")
    USDA_FDC_TIMEOUT_SECONDS = float(os.getenv("USDA_FDC_TIMEOUT_SECONDS", "10"))

    # --- Behaviour flags -------------------------------------------------
    # Demo mode allows a clearly-labelled sample account so the project can be
    # demonstrated without Supabase credentials. It defaults to ON for a
    # credential-free local first run; validate_runtime_config() refuses to
    # start with it enabled when ENVIRONMENT=production.
    ALLOW_DEMO_MODE = _env_bool("ALLOW_DEMO_MODE", True)
    # When Supabase is not configured, a local SQLAlchemy/SQLite database keeps
    # history across restarts. Set DATABASE_URL to override the default path.
    # An in-memory store is used only when DATABASE_URL is explicitly
    # "memory" or ALLOW_MEMORY_DB is true and no DATABASE_URL is set.
    DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
    ALLOW_MEMORY_DB = _env_bool("ALLOW_MEMORY_DB", True)
    RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "60"))
    # Gunicorn runs several worker processes. A file-backed SQLite counter keeps
    # the limit consistent across those workers (and across restarts). Use
    # "memory" only for tests or a deliberately single-process run.
    RATE_LIMIT_STORE = os.getenv("RATE_LIMIT_STORE", "file").strip().lower()
    RATE_LIMIT_DB_PATH = os.getenv(
        "RATE_LIMIT_DB_PATH", os.path.join(BACKEND_DIR, ".rate_limit.sqlite3")
    )
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

    # --- Web frontend ----------------------------------------------------
    # Directory served by Flask so one Render web service hosts both the API
    # and the frontend.
    WEB_DIR = os.path.abspath(
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "web")
    )

    # Frontend bootstrap values exposed through /api/config (public values only)
    # are read directly from SUPABASE_URL / SUPABASE_ANON_KEY.

    # Seconds a cached Open Food Facts product stays fresh.
    PRODUCT_CACHE_TTL_HOURS = float(os.getenv("PRODUCT_CACHE_TTL_HOURS", "24"))
    PRODUCT_CACHE_TTL = timedelta(hours=PRODUCT_CACHE_TTL_HOURS)


class TestConfig(Config):
    TESTING = True
    ENVIRONMENT = "testing"
    IS_PRODUCTION = False
    FORCE_HTTPS = False
    TRUST_PROXY_HEADERS = False
    TRUSTED_HOSTS = []
    STATIC_CACHE_SECONDS = 0
    CORS_ORIGINS = ["http://localhost"]
    ALLOW_DEMO_MODE = True
    JWT_LEEWAY_SECONDS = 0
    ALLOW_MEMORY_DB = True
    DATABASE_URL = ""
    NVIDIA_API_KEY = ""
    NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
    NVIDIA_API_URL = ""
    NVIDIA_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
    NVIDIA_REASONING_EFFORT = "medium"
    SUPABASE_URL = ""
    SUPABASE_SERVICE_ROLE_KEY = ""
    SUPABASE_JWT_SECRET = "test-supabase-secret-at-least-32-bytes"
    SECRET_KEY = "test-secret"
    DEMO_JWT_SECRET = "test-demo-secret-at-least-32-bytes-ok"
    RATE_LIMIT_PER_MINUTE = 10000
    RATE_LIMIT_STORE = "memory"
    PRODUCT_CACHE_TTL = timedelta(hours=24)
    PRODUCT_CACHE_TTL_HOURS = 24.0
    USDA_FDC_API_KEY = ""
    USDA_FDC_BASE_URL = "https://api.nal.usda.gov/fdc/v1"
    USDA_FDC_TIMEOUT_SECONDS = 5.0
