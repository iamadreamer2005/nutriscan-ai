"""Product lookup, search and manual nutrition entry."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from ..services.repository import fresh_cached_product
from ..services.usda_fdc import merge_products, needs_enrichment
from ..utils.decorators import require_auth
from ..utils.errors import ApiError, NotFoundError
from ..utils.validation import (
    clean_barcode,
    clean_boolean,
    clean_number,
    clean_string_list,
    clean_text,
    reject_unknown_keys,
    require_json,
)

products_bp = Blueprint("products", __name__, url_prefix="/api/products")

MANUAL_FIELDS = {
    "name",
    "brand",
    "barcode",
    "ingredients_text",
    "allergens",
    "serving_size",
    "nutrition",
    "is_beverage",
}

NUTRITION_FIELDS = {
    "energy_kcal": (0, 1000),
    "fat_g": (0, 100),
    "saturated_fat_g": (0, 100),
    "carbohydrates_g": (0, 100),
    "sugars_g": (0, 100),
    "protein_g": (0, 100),
    "fiber_g": (0, 100),
    "sodium_mg": (0, 20000),
    "salt_g": (0, 50),
    "fruits_veg_legumes_pct": (0, 100),
}


def validate_manual_product(payload: dict) -> dict:
    """Validate and normalise a user-entered product. Never invent values."""
    data = require_json(payload)
    reject_unknown_keys(data, MANUAL_FIELDS)

    name = clean_text(data.get("name"), field="name", max_length=200, required=True)
    brand = clean_text(data.get("brand"), field="brand", max_length=100)
    barcode = clean_text(data.get("barcode"), field="barcode", max_length=20)
    if barcode:
        barcode = clean_barcode(barcode)
    ingredients = clean_text(
        data.get("ingredients_text"), field="ingredients_text", max_length=3000
    )
    allergens = clean_string_list(data.get("allergens"), field="allergens", max_items=20)
    serving_size = clean_text(data.get("serving_size"), field="serving_size", max_length=50)

    raw_nutrition = data.get("nutrition")
    if raw_nutrition is None:
        raw_nutrition = {}
    if not isinstance(raw_nutrition, dict):
        raise ApiError("'nutrition' must be an object of per-100 g/ml values.", code="validation_error")
    unknown = set(raw_nutrition) - set(NUTRITION_FIELDS)
    if unknown:
        raise ApiError(
            "Unsupported nutrition field(s): " + ", ".join(sorted(unknown)),
            code="validation_error",
        )
    nutrition: dict = {}
    for field, (minimum, maximum) in NUTRITION_FIELDS.items():
        if field in raw_nutrition:
            value = clean_number(
                raw_nutrition[field], field=f"nutrition.{field}", minimum=minimum, maximum=maximum
            )
            if value is not None:
                nutrition[field] = value

    if not nutrition:
        raise ApiError(
            "Enter at least one nutrition value (per 100 g or 100 ml).", code="validation_error"
        )

    is_beverage = clean_boolean(data.get("is_beverage", False))
    if is_beverage:
        nutrition["is_beverage"] = True

    return {
        "barcode": barcode or "",
        "name": name,
        "brand": brand,
        "image_url": None,
        "quantity": None,
        "serving_size": serving_size,
        "categories": ["manual-entry"],
        "ingredients_text": ingredients,
        "allergens": allergens,
        "additives": [],
        "nutrition": nutrition,
        "nutrition_per": "100ml" if is_beverage else "100g",
        "nova_group": None,
        "nutriscore_grade": None,
        "data_quality_issues": [
            "Nutrition values were entered manually by the user and are not verified against the label."
        ],
        "nutrition_source": "Manual entry (user provided)",
        "energy_source": None,
    }


def _supplement_barcode(services: dict, product: dict | None, barcode: str) -> tuple[dict | None, str]:
    """Use verified USDA FoodData Central data to fill OFF gaps or replace a miss."""
    usda = services.get("usda")
    if not usda or not usda.enabled:
        return product, "open_food_facts"
    if product is not None and not needs_enrichment(product):
        return product, "open_food_facts"
    if not barcode.isdigit():
        return product, "open_food_facts"

    usda_product = usda.lookup_barcode(barcode)
    if usda_product is None:
        return product, "open_food_facts"
    if product is None:
        return usda_product, "usda_fdc"
    return merge_products(product, usda_product), "open_food_facts+usda_fdc"


@products_bp.get("/lookup")
@require_auth
def lookup():
    barcode = clean_barcode(request.args.get("barcode", ""))
    services = current_app.extensions["nutriscan"]
    repo = services["repo"]

    cached = fresh_cached_product(
        repo, barcode, current_app.config["PRODUCT_CACHE_TTL"]
    )
    if cached:
        return jsonify({"product": cached, "source": "cache", "cached": True})

    product = services["off"].lookup(barcode)
    product, source = _supplement_barcode(services, product, barcode)
    if product is None:
        raise NotFoundError(
            "No product was found for this barcode in our product databases. You can add nutrition values manually.",
            code="product_not_found",
        )
    repo.cache_product(barcode, product)
    return jsonify({"product": product, "source": source, "cached": False})


@products_bp.get("/search")
@require_auth
def search():
    query = clean_text(request.args.get("q", ""), field="q", max_length=80)
    if not query or len(query) < 2:
        raise ApiError("Enter at least 2 characters to search.", code="validation_error")
    try:
        limit = int(request.args.get("limit", 10))
    except (TypeError, ValueError):
        raise ApiError("'limit' must be a number.", code="validation_error")
    limit = max(1, min(limit, 25))

    services = current_app.extensions["nutriscan"]
    results = services["off"].search(query, limit=limit)
    usda = services.get("usda")
    if usda and usda.enabled:
        if not results:
            results = usda.search(query, limit=limit)
        else:
            # Enrich up to three sparse results to stay within the free API quota.
            enriched = []
            supplemented = 0
            for item in results:
                code = str(item.get("barcode") or "")
                if (
                    needs_enrichment(item)
                    and code.isdigit()
                    and supplemented < 3
                ):
                    usda_product = usda.lookup_barcode(code)
                    if usda_product is not None:
                        item = merge_products(item, usda_product)
                        supplemented += 1
                enriched.append(item)
            results = enriched
    return jsonify({"query": query, "count": len(results), "results": results})


@products_bp.post("/manual")
@require_auth
def manual_product():
    product = validate_manual_product(request.get_json(silent=True))
    return jsonify(
        {
            "product": product,
            "source": "manual",
            "notice": "Manual entries are not verified. Confirm values against the physical label.",
        }
    ), 201
