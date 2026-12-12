"""Nutrition analysis endpoints."""
from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request

from ..scoring.nutrition_score import calculate_nutrition_score
from ..services.repository import fresh_cached_product
from ..utils.decorators import require_auth
from ..utils.errors import ApiError, NotFoundError, StorageError
from ..utils.validation import clean_barcode, require_json
from .products import validate_manual_product

analysis_bp = Blueprint("analysis", __name__, url_prefix="/api")


def _resolve_product(payload: dict) -> tuple[dict, str]:
    services = current_app.extensions["nutriscan"]
    if payload.get("product"):
        product = validate_manual_product(payload["product"])
        return product, "manual"
    barcode = payload.get("barcode")
    if not barcode:
        raise ApiError("Provide 'barcode' or a 'product' object.", code="validation_error")
    barcode = clean_barcode(barcode)
    cached = fresh_cached_product(
        services["repo"], barcode, current_app.config["PRODUCT_CACHE_TTL"]
    )
    if cached:
        return cached, "cache"
    product = services["off"].lookup(barcode)
    if product is None:
        raise NotFoundError(
            "Product not found in Open Food Facts. Try manual entry instead.",
            code="product_not_found",
        )
    services["repo"].cache_product(barcode, product)
    return product, "open_food_facts"


@analysis_bp.post("/analyze")
@require_auth
def analyze():
    payload = require_json(request.get_json(silent=True))
    product, source = _resolve_product(payload)
    services = current_app.extensions["nutriscan"]
    repo = services["repo"]

    profile = repo.get_profile(g.user.id)
    if profile and not profile.get("health_data_consent"):
        profile["health_conditions"] = []

    result = services["analysis"].analyze(product, profile)

    scan_payload = services["analysis"].build_scan_record(result)
    if g.user.is_demo:
        scan_payload["is_sample_data"] = True
    try:
        saved = repo.create_scan(g.user.id, scan_payload)
        result["scan_id"] = saved.get("id")
        result["created_at"] = saved.get("created_at")
    except StorageError:
        # Analysis is still useful even if persistence fails.
        current_app.logger.exception("Failed to persist scan for user %s", g.user.id)
        result["scan_id"] = None
        result["persistence_warning"] = "This analysis could not be saved to your history."

    result["source"] = source
    result["is_sample_data"] = bool(g.user.is_demo)
    return jsonify(result)


@analysis_bp.post("/analyze/nutrition")
@require_auth
def analyze_nutrition():
    """Score-only analysis (no AI call, nothing persisted)."""
    payload = require_json(request.get_json(silent=True))
    product, source = _resolve_product(payload)
    nutrition = product.get("nutrition") or {}
    result = calculate_nutrition_score(nutrition, product.get("categories"))
    return jsonify(
        {
            "product": product,
            "score": result.to_dict(),
            "source": source,
            "method": "Simplified Nutri-Score-inspired model (not official Nutri-Score)",
        }
    )
