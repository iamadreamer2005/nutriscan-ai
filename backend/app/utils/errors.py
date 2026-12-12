"""Consistent error handling for JSON APIs and HTML pages."""
from __future__ import annotations

import os

from flask import Flask, current_app, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from .logging_utils import get_request_id


class ApiError(Exception):
    """An error that should be returned to the client as JSON."""

    def __init__(self, message: str, status_code: int = 400, code: str = "bad_request", details=None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details

    def to_dict(self) -> dict:
        payload = {"error": {"code": self.code, "message": self.message}}
        if self.details:
            payload["error"]["details"] = self.details
        return payload


class AuthError(ApiError):
    def __init__(self, message: str = "Authentication required."):
        super().__init__(message, status_code=401, code="unauthorized")


class ForbiddenError(ApiError):
    def __init__(self, message: str = "You do not have access to this resource."):
        super().__init__(message, status_code=403, code="forbidden")


class NotFoundError(ApiError):
    def __init__(self, message: str = "Resource not found.", code: str = "not_found"):
        super().__init__(message, status_code=404, code=code)


class UpstreamError(ApiError):
    def __init__(self, message: str = "Upstream service unavailable.", code: str = "upstream_error"):
        super().__init__(message, status_code=502, code=code)


class StorageError(ApiError):
    """Raised when the database/storage backend cannot serve the request."""

    def __init__(self, message: str = "Storage is temporarily unavailable."):
        super().__init__(message, status_code=503, code="storage_unavailable")


class RateLimitError(ApiError):
    def __init__(self, message: str = "Too many requests. Please slow down.", retry_after: int = 60):
        super().__init__(message, status_code=429, code="rate_limited")
        self.retry_after = retry_after


def _wants_json() -> bool:
    if request.path.startswith("/api/"):
        return True
    best = request.accept_mimetypes.best
    return bool(
        best == "application/json"
        and request.accept_mimetypes[best] >= request.accept_mimetypes["text/html"]
    )


def _json_error(message: str, status: int, code: str, headers: dict | None = None):
    payload = {"error": {"code": code, "message": message}}
    request_id = get_request_id()
    if request_id and request_id != "-":
        payload["error"]["request_id"] = request_id
    return jsonify(payload), status, headers or {}


def _html_error(status: int, message: str):
    web_dir = current_app.config.get("WEB_DIR")
    candidate = "404.html" if status == 404 else "500.html"
    if web_dir and os.path.isfile(os.path.join(web_dir, candidate)):
        return send_from_directory(web_dir, candidate), status
    return (
        f"<!doctype html><html><head><title>{status}</title></head>"
        f"<body><h1>{status}</h1><p>{message}</p></body></html>",
        status,
        {"Content-Type": "text/html; charset=utf-8"},
    )


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ApiError)
    def _api_error(err: ApiError):
        headers = {}
        if isinstance(err, RateLimitError):
            headers["Retry-After"] = str(err.retry_after)
        return _json_error(err.message, err.status_code, err.code, headers)

    @app.errorhandler(HTTPException)
    def _http_error(err: HTTPException):
        status = err.code or 500
        code = (err.name or "http_error").lower().replace(" ", "_")
        message = err.description or err.name
        headers = dict(err.get_headers()) if hasattr(err, "get_headers") else {}
        if _wants_json():
            return _json_error(message, status, code, headers)
        return _html_error(status, message)

    @app.errorhandler(Exception)
    def _unhandled(err: Exception):
        # Never leak stack traces, tokens or upstream payloads to clients.
        app.logger.exception("Unhandled error: %s", type(err).__name__)
        if _wants_json():
            return _json_error("An unexpected error occurred.", 500, "internal_error")
        return _html_error(500, "An unexpected error occurred.")
