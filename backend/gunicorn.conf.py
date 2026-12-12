"""Gunicorn configuration for production.

Start with:

    gunicorn -c gunicorn.conf.py wsgi:app

Every value can be overridden with an environment variable so the same file
works on Render, Docker and a VM.
"""
from __future__ import annotations

import multiprocessing
import os


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


bind = f"0.0.0.0:{os.getenv('PORT', '8000')}"
worker_class = "gthread"
workers = _int("WEB_CONCURRENCY", min(4, (multiprocessing.cpu_count() or 1) * 2 + 1))
threads = _int("GUNICORN_THREADS", 4)
timeout = _int("GUNICORN_TIMEOUT", 120)
graceful_timeout = _int("GUNICORN_GRACEFUL_TIMEOUT", 30)
keepalive = _int("GUNICORN_KEEPALIVE", 5)

# Recycle workers periodically to bound memory growth (e.g. rate-limit state).
max_requests = _int("GUNICORN_MAX_REQUESTS", 1000)
max_requests_jitter = _int("GUNICORN_MAX_REQUESTS_JITTER", 100)

accesslog = "-"
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info").lower()
access_log_format = (
    '%(h)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s" %(L)s'
)

# Render terminates TLS in front of the service. ProxyFix in the Flask app
# performs the actual trusted-proxy header handling; this setting lets Gunicorn
# log the real client address.
forwarded_allow_ips = os.getenv("FORWARDED_ALLOW_IPS", "*")

# Do not preload: each worker gets its own SQLAlchemy connection pool.
preload_app = False
