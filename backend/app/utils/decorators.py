"""Authentication decorator and rate limiting."""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from collections import defaultdict, deque
from functools import wraps

from flask import current_app, g, request

from .errors import RateLimitError

_WINDOW_SECONDS = 60.0
_MAX_TRACKED_CLIENTS = 10_000


def _bearer_token() -> str:
    header = request.headers.get("Authorization", "")
    if not header:
        return ""
    parts = header.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return ""
    return parts[1].strip()


def require_auth(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        token = _bearer_token()
        auth_service = current_app.extensions["nutriscan"]["auth"]
        user = auth_service.verify(token)
        g.user = user
        return view(*args, **kwargs)

    return wrapper


def _retry_after(oldest_hit: float, now: float) -> int:
    return max(1, int(_WINDOW_SECONDS - (now - oldest_hit)) + 1)


class SlidingWindowRateLimiter:
    """Thread-safe in-process limiter. Used by tests and single-process runs."""

    def __init__(self, limit_per_minute: int):
        self.limit = limit_per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._last_sweep = time.monotonic()

    def _sweep(self, now: float) -> None:
        for key in list(self._hits):
            window = self._hits[key]
            while window and now - window[0] > _WINDOW_SECONDS:
                window.popleft()
            if not window:
                self._hits.pop(key, None)
        while len(self._hits) > _MAX_TRACKED_CLIENTS:
            self._hits.popitem(last=False)
        self._last_sweep = now

    def check(self, key: str) -> None:
        if self.limit <= 0:
            return
        now = time.monotonic()
        with self._lock:
            if now - self._last_sweep > _WINDOW_SECONDS or len(self._hits) > _MAX_TRACKED_CLIENTS:
                self._sweep(now)
            window = self._hits[key]
            while window and now - window[0] > _WINDOW_SECONDS:
                window.popleft()
            if len(window) >= self.limit:
                raise RateLimitError(retry_after=_retry_after(window[0], now))
            window.append(now)

    def remaining(self, key: str) -> int:
        if self.limit <= 0:
            return 0
        with self._lock:
            return max(0, self.limit - len(self._hits.get(key, ())))


class SqliteRateLimiter:
    """File-backed limiter shared by all Gunicorn worker processes.

    SQLite's ``BEGIN IMMEDIATE`` serialises reads/writes across processes, so
    the effective limit is correct on a single host. Hosts behind a load
    balancer still need an external shared store; this is documented.
    """

    def __init__(self, limit_per_minute: int, db_path: str):
        self.limit = limit_per_minute
        self.db_path = os.path.abspath(db_path or ".rate_limit.sqlite3")
        parent = os.path.dirname(self.db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS rate_limit_hits "
                "(client TEXT NOT NULL, hit_at REAL NOT NULL)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS rate_limit_client_hit_idx "
                "ON rate_limit_hits (client, hit_at)"
            )
            connection.commit()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=10.0)
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def check(self, key: str) -> None:
        if self.limit <= 0:
            return
        now = time.time()
        cutoff = now - _WINDOW_SECONDS
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute("DELETE FROM rate_limit_hits WHERE hit_at <= ?", (cutoff,))
                row = connection.execute(
                    "SELECT COUNT(*), MIN(hit_at) FROM rate_limit_hits WHERE client = ?",
                    (key,),
                ).fetchone()
                count, oldest = int(row[0]), row[1]
                if count >= self.limit:
                    connection.rollback()
                    raise RateLimitError(retry_after=_retry_after(float(oldest), now))
                connection.execute(
                    "INSERT INTO rate_limit_hits (client, hit_at) VALUES (?, ?)", (key, now)
                )
                connection.commit()
            finally:
                connection.close()

    def remaining(self, key: str) -> int:
        if self.limit <= 0:
            return 0
        cutoff = time.time() - _WINDOW_SECONDS
        with self._lock:
            connection = self._connect()
            try:
                row = connection.execute(
                    "SELECT COUNT(*) FROM rate_limit_hits WHERE client = ? AND hit_at > ?",
                    (key, cutoff),
                ).fetchone()
                return max(0, self.limit - int(row[0]))
            finally:
                connection.close()


def build_rate_limiter(config):
    """Choose a limiter from app.config (not from a class default)."""
    limit = int(config.get("RATE_LIMIT_PER_MINUTE", 60))
    store = str(config.get("RATE_LIMIT_STORE", "memory")).strip().lower()
    if store in {"file", "sqlite", "sqlite3"}:
        return SqliteRateLimiter(limit, str(config.get("RATE_LIMIT_DB_PATH", "")))
    return SlidingWindowRateLimiter(limit)
