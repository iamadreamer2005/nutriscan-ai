"""Logging helpers that keep secrets out of logs and correlate requests."""
from __future__ import annotations

import contextvars
import logging
import re

_request_id: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-"
)

_SENSITIVE_PATTERNS = [
    re.compile(r"(?i)(authorization|api[_-]?key|token|secret|password)\s*[:=]\s*\S+"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+"),
    re.compile(r"nvapi-[A-Za-z0-9_\-]+"),
    re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
]


def set_request_id(value: str):
    return _request_id.set(value)


def reset_request_id(token) -> None:
    if token is None:
        return
    try:
        _request_id.reset(token)
    except (ValueError, LookupError):  # pragma: no cover - defensive
        _request_id.set("-")
    except RuntimeError:  # pragma: no cover - defensive
        # Flask tears the request context down twice for streamed responses
        # (once when the view returns, once when the generator is closed), so
        # the same ContextVar token can be reset twice. The first reset already
        # restored the previous value; the second is a harmless no-op.
        pass


def get_request_id() -> str:
    return _request_id.get()


def scrub(text: str) -> str:
    """Remove credential-looking substrings from a log message."""
    if not text:
        return text
    for pattern in _SENSITIVE_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003 - stdlib signature
        record.request_id = _request_id.get()
        return True


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003 - stdlib signature
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - defensive
            return True
        record.msg = scrub(message)
        record.args = ()
        return True


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s"
        )
    )
    handler.addFilter(RequestIdFilter())
    handler.addFilter(RedactingFilter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
