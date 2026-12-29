"""Open Food Facts integration (barcode lookup + product name search).

Only public, read-only endpoints are used. Products are normalised into one
internal shape so the rest of the app never depends on OFF's field naming.
"""
from __future__ import annotations

import logging
from typing import Any

import requests

from ..utils.errors import UpstreamError
from ..utils.food_taxonomy import categories_indicate_beverage

logger = logging.getLogger(__name__)

# Every field read by normalize_product(). Requesting a shorter list would
# silently strip Nutri-Score, serving size, categories and ingredient fallbacks
# from search results even when Open Food Facts has them.
SEARCH_FIELDS = (
    "code,product_name,product_name_en,generic_name,brands,quantity,"
    "image_front_url,image_url,serving_size,categories,categories_tags,"
    "ingredients_text,ingredients_text_en,allergens_tags,additives_tags,"
    "nutriments,nova_group,nutriscore_grade"
)

# OFF sometimes reports values per serving only; those keys are ignored on
# purpose so per-100 g and per-serving data are never mixed.
def _per_100(nutriments: dict, key: str) -> float | None:
    candidate_keys = (f"{key}_100g", f"{key}_100ml")
    for candidate in candidate_keys:
        raw = nutriments.get(candidate)
        if raw in (None, ""):
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if value < 0:
            continue
        return value
    return None


def _derive_energy_kcal(nutriments: dict) -> tuple[float | None, str | None]:
    kcal = _per_100(nutriments, "energy-kcal")
    if kcal is not None:
        return kcal, "energy-kcal_100g"
    # Open Food Facts stores "energy_100g" in kilojoules by convention.
    kj = _per_100(nutriments, "energy")
    if kj is not None:
        return round(kj / 4.184, 2), "energy_100g (kJ converted)"
    return None, None


def normalize_product(raw: dict) -> dict:
    """Convert an Open Food Facts product object into NutriScan's shape."""
    if not isinstance(raw, dict):
        raise ValueError("product payload must be an object")

    nutriments = raw.get("nutriments") or {}
    if not isinstance(nutriments, dict):
        nutriments = {}

    nutrition: dict[str, Any] = {}
    energy_kcal, energy_source = _derive_energy_kcal(nutriments)
    if energy_kcal is not None:
        nutrition["energy_kcal"] = energy_kcal

    mapping = {
        "fat_g": ("fat", "g"),
        "saturated_fat_g": ("saturated-fat", "g"),
        "carbohydrates_g": ("carbohydrates", "g"),
        "sugars_g": ("sugars", "g"),
        "protein_g": ("proteins", "g"),
        "fiber_g": ("fiber", "g"),
    }
    for target, (source_key, _unit) in mapping.items():
        value = _per_100(nutriments, source_key)
        if value is not None:
            nutrition[target] = value

    sodium_g = _per_100(nutriments, "sodium")
    salt_g = _per_100(nutriments, "salt")
    if sodium_g is not None:
        nutrition["sodium_mg"] = round(sodium_g * 1000, 2)
    elif salt_g is not None:
        nutrition["sodium_mg"] = round(salt_g / 2.5 * 1000, 2)
        nutrition["_sodium_derived_from_salt"] = True
    if salt_g is not None:
        nutrition["salt_g"] = salt_g

    for estimate_key in (
        "fruits-vegetables-legumes-estimate-from-ingredients_100g",
        "fruits-vegetables-nuts-estimate-from-ingredients_100g",
    ):
        value = _per_100(nutriments, estimate_key)
        if value is not None:
            nutrition["fruits_veg_legumes_pct"] = min(100.0, value)
            break

    quantity = raw.get("quantity")
    categories = raw.get("categories_tags") or []
    if not isinstance(categories, list):
        categories = []
    category_names = raw.get("categories")
    if isinstance(category_names, str) and category_names:
        categories = categories + [part.strip() for part in category_names.split(",")]

    is_beverage = categories_indicate_beverage(categories)
    if is_beverage:
        nutrition["is_beverage"] = True

    allergens = raw.get("allergens_tags") or []
    additives = raw.get("additives_tags") or []
    if not isinstance(allergens, list):
        allergens = []
    if not isinstance(additives, list):
        additives = []

    name = (
        raw.get("product_name")
        or raw.get("product_name_en")
        or raw.get("generic_name")
        or "Unnamed product"
    )

    quality_issues: list[str] = []
    if not nutrition:
        quality_issues.append("No nutrition facts were returned by Open Food Facts.")
    if not raw.get("ingredients_text") and not raw.get("ingredients_text_en"):
        quality_issues.append("Ingredient list is unavailable.")
    if not raw.get("brands"):
        quality_issues.append("Brand information is unavailable.")

    return {
        "barcode": str(raw.get("code") or raw.get("_id") or ""),
        "name": str(name)[:200],
        "brand": (raw.get("brands") or None),
        "image_url": raw.get("image_front_url") or raw.get("image_url") or None,
        "quantity": quantity,
        "serving_size": raw.get("serving_size") or None,
        "categories": [str(c) for c in categories][:20],
        "ingredients_text": (raw.get("ingredients_text_en") or raw.get("ingredients_text") or None),
        "allergens": [str(a).replace("en:", "").replace("-", " ") for a in allergens][:20],
        "additives": [str(a).replace("en:", "").replace("-", " ") for a in additives][:30],
        "nutrition": nutrition,
        "nutrition_per": "100ml" if is_beverage else "100g",
        "nova_group": raw.get("nova_group"),
        "nutriscore_grade": raw.get("nutriscore_grade"),
        "data_quality_issues": quality_issues,
        "nutrition_source": "Open Food Facts",
        "energy_source": energy_source,
    }


class OpenFoodFactsClient:
    """Small client with timeouts and friendly error semantics."""

    def __init__(self, base_url: str, user_agent: str, timeout: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept": "application/json"})

    def lookup(self, barcode: str) -> dict | None:
        url = f"{self.base_url}/api/v2/product/{barcode}.json"
        try:
            response = self.session.get(url, timeout=self.timeout)
        except requests.RequestException as exc:
            logger.warning("Open Food Facts lookup failed: %s", type(exc).__name__)
            raise UpstreamError(
                "The product database could not be reached. Please try again.",
                code="off_unavailable",
            )
        if response.status_code == 404:
            return None
        if response.status_code >= 500:
            raise UpstreamError(
                "The product database is temporarily unavailable.", code="off_unavailable"
            )
        if response.status_code != 200:
            logger.warning("Open Food Facts returned HTTP %s", response.status_code)
            return None
        try:
            payload = response.json()
        except ValueError:
            return None
        if payload.get("status") != 1 or not payload.get("product"):
            return None
        return normalize_product(payload["product"])

    def search(self, query: str, limit: int = 10) -> list[dict]:
        params = {
            "search_terms": query,
            "search_simple": 1,
            "action": "process",
            "json": 1,
            "page_size": max(1, min(limit, 25)),
            "fields": SEARCH_FIELDS,
        }
        try:
            response = self.session.get(
                f"{self.base_url}/cgi/search.pl", params=params, timeout=self.timeout
            )
        except requests.RequestException as exc:
            logger.warning("Open Food Facts search failed: %s", type(exc).__name__)
            raise UpstreamError(
                "Product search is temporarily unavailable. Please try again.",
                code="off_unavailable",
            )
        if response.status_code != 200:
            raise UpstreamError("Product search is temporarily unavailable.", code="off_unavailable")
        try:
            payload = response.json()
        except ValueError:
            return []
        products = payload.get("products") or []
        results = []
        for item in products[:limit]:
            try:
                results.append(normalize_product(item))
            except ValueError:
                continue
        return results
