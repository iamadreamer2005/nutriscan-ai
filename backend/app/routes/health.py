"""Liveness and readiness endpoints."""
from __future__ import annotations

import time

from flask import Blueprint, current_app, jsonify

health_bp = Blueprint("health", __name__, url_prefix="/api")

_STARTED_AT = time.time()


@health_bp.get("/health")
def health():
    """Liveness probe: the process is up and serving requests."""
    services = current_app.extensions["nutriscan"]
    return jsonify(
        {
            "status": "ok",
            "service": "NutriScan AI",
            "version": current_app.config.get("APP_VERSION", "1.0.0"),
            "uptime_seconds": round(time.time() - _STARTED_AT, 1),
            "dependencies": {
                "storage": services["repo_backend"],
                "ai": "nvidia_nim" if services["nvidia"].enabled else "rule_based_only",
                "product_database": "open_food_facts",
            },
        }
    )


@health_bp.get("/ready")
def ready():
    """Readiness probe: dependencies needed to serve traffic are healthy."""
    services = current_app.extensions["nutriscan"]
    try:
        storage_ok = bool(services["repo"].healthy())
    except Exception:  # noqa: BLE001 - probe must never raise
        storage_ok = False

    payload = {
        "status": "ready" if storage_ok else "unavailable",
        "version": current_app.config.get("APP_VERSION", "1.0.0"),
        "checks": {
            "storage": "ok" if storage_ok else "unavailable",
            "storage_backend": services["repo_backend"],
        },
    }
    return jsonify(payload), (200 if storage_ok else 503)
