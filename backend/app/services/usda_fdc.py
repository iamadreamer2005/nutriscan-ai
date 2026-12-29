"""USDA FoodData Central integration (verified nutrition fallback).

Open Food Facts is community-maintained and many packaged products have an
incomplete nutrition panel. FoodData Central supplies authoritative, verified
nutrient values for branded foods (keyed by GTIN/UPC) and for whole foods.

Only public read-only endpoints are used. Results are normalised into the same
internal product shape as Open Food Facts so the rest of the app is unchanged.
Missing fields are never invented (e.g. USDA provides no allergens or Nutri-Score).
"""
from __future__ import annotations

import logging
from typing import Any

import requests

from ..utils.food_taxonomy import categories_indicate_beverage

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.nal.usda.gov/fdc/v1"

# Nutrient fields NutriScan scores on. Used to decide when enrichment helps.
CORE_NUTRIENTS = (
    "energy_kcal",
    "fat_g",
    "saturated_fat_g",
    "carbohydrates_g",
    "sugars_g",
    "protein_g",
    "fiber_g",
    "sodium_mg",
)

# Map USDA nutrient numbers (and fallback names) to NutriScan's nutrition keys.
_NUTRIENT_BY_NUMBER = {
    "208": ("energy_kcal", "KCAL", 1.0),
    "204": ("fat_g", "G", 1.0),
    "606": ("saturated_fat_g", "G", 1.0),
    "205": ("carbohydrates_g", "G", 1.0),
    "269": ("sugars_g", "G", 1.0),
    "200": ("sugars_g", "G", 1.0),
    "203": ("protein_g", "G", 1.0),
    "291": ("fiber_g", "G", 1.0),
    "307": ("sodium_mg", "MG", 1.0),
    "307g": ("sodium_mg", "G", 1000.0),
}


def _same_barcode(left: str | None, right: str | None) -> bool:
    """Compare GTIN/UPC digits ignoring leading zeros and separators.

    FDC stores a mix of 12-digit UPC-A and 13/14-digit GTIN forms, so
    '094395000172' and '94395000172' refer to the same product.
    """
    a = "".join(ch for ch in str(left or "") if ch.isdigit()).lstrip("0")
    b = "".join(ch for ch in str(right or "") if ch.isdigit()).lstrip("0")
    return bool(a) and a == b


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number < 0:
        return None
    return number


def _nutrition_from_food_nutrients(food_nutrients: Any) -> tuple[dict, str | None]:
    nutrition: dict[str, Any] = {}
    energy_source = None
    if not isinstance(food_nutrients, list):
        return nutrition, energy_source

    for item in food_nutrients:
        if not isinstance(item, dict):
            continue
        number = str(item.get("nutrientNumber") or "").strip()
        name = str(item.get("nutrientName") or "").strip().lower()
        unit = str(item.get("unitName") or "").strip().upper()

        target = None
        scale = 1.0
        if number == "307" and unit == "G":
            target, scale = "sodium_mg", 1000.0
        elif number in _NUTRIENT_BY_NUMBER:
            target, expected_unit, scale = _NUTRIENT_BY_NUMBER[number]
            if expected_unit != unit:
                # Energy may be reported in kJ instead of kcal.
                if target == "energy_kcal" and unit == "KJ":
                    scale = 1.0 / 4.184
                else:
                    continue
        elif name in ("energy", "energy (atwater general factors)", "energy (atwater specific factors)"):
            target = "energy_kcal"
            if unit == "KJ":
                scale = 1.0 / 4.184
            elif unit != "KCAL":
                continue
        elif "sodium" in name and unit == "MG":
            target = "sodium_mg"

        if target is None or target in nutrition:
            continue
        value = _number(item.get("value"))
        if value is None:
            continue
        nutrition[target] = round(value * scale, 2)
        if target == "energy_kcal" and energy_source is None:
            energy_source = f"USDA nutrient {number or name} ({unit or 'KCAL'})"

    if "energy_kcal" not in nutrition and "fat_g" in nutrition and "carbohydrates_g" in nutrition and "protein_g" in nutrition:
        nutrition["energy_kcal"] = round(
            nutrition["fat_g"] * 9 + nutrition["carbohydrates_g"] * 4 + nutrition["protein_g"] * 4,
            2,
        )
        energy_source = "Atwater estimate from USDA fat/carbohydrate/protein"

    return nutrition, energy_source


def normalize_usda_food(raw: dict) -> dict:
    """Convert a FoodData Central food object into NutriScan's product shape."""
    if not isinstance(raw, dict):
        raise ValueError("USDA food payload must be an object")

    brand = raw.get("brandName") or raw.get("brandOwner") or None
    food_category = raw.get("foodCategory")
    category_label = None
    if isinstance(food_category, dict):
        category_label = food_category.get("description")
    elif isinstance(food_category, str):
        category_label = food_category
    categories = [str(category_label)] if category_label else []

    serving_size = None
    if raw.get("servingSize") is not None:
        size = str(raw.get("servingSize")).strip()
        unit = str(raw.get("servingSizeUnit") or "").strip()
        serving_size = (size + (" " + unit if unit else "")).strip() or None

    nutrition, energy_source = _nutrition_from_food_nutrients(raw.get("foodNutrients"))
    is_beverage = categories_indicate_beverage(categories)
    if is_beverage:
        nutrition["is_beverage"] = True

    quality_issues: list[str] = []
    if not nutrition:
        quality_issues.append("No nutrition facts were returned by USDA FoodData Central.")
    if not raw.get("ingredients"):
        quality_issues.append("Ingredient list is unavailable.")
    quality_issues.append("Allergens, additives and Nutri-Score are not provided by USDA FoodData Central.")

    return {
        "barcode": str(raw.get("gtinUpc") or ""),
        "name": str(raw.get("description") or "Unnamed product")[:200],
        "brand": str(brand)[:100] if brand else None,
        "image_url": None,
        "quantity": None,
        "serving_size": serving_size,
        "categories": categories[:20],
        "ingredients_text": (raw.get("ingredients") or None),
        "allergens": [],
        "additives": [],
        "nutrition": nutrition,
        "nutrition_per": "100ml" if is_beverage else "100g",
        "nova_group": None,
        "nutriscore_grade": None,
        "data_quality_issues": quality_issues,
        "nutrition_source": "USDA FoodData Central",
        "energy_source": energy_source,
    }


def needs_enrichment(product: dict | None) -> bool:
    """True when a product is missing any core nutrient NutriScan scores on."""
    if not product:
        return True
    nutrition = product.get("nutrition") or {}
    return any(key not in nutrition for key in CORE_NUTRIENTS)


def merge_products(primary: dict, supplement: dict) -> dict:
    """Fill gaps in `primary` using verified values from `supplement`.

    Primary identity, allergens, additives, Nutri-Score and NOVA always win;
    only absent nutrition/ingredient/brand/serving fields are supplemented.
    """
    merged = dict(primary)
    primary_nutrition = dict(primary.get("nutrition") or {})
    extra_nutrition = {
        key: value
        for key, value in (supplement.get("nutrition") or {}).items()
        if key not in primary_nutrition
    }
    if extra_nutrition:
        merged["nutrition"] = {**primary_nutrition, **extra_nutrition}
        merged["nutrition_source"] = (
            f"{primary.get('nutrition_source') or 'Open Food Facts'} + "
            f"{supplement.get('nutrition_source') or 'USDA FoodData Central'}"
        )
        if primary.get("energy_source") is None and extra_nutrition.get("energy_kcal") is not None:
            merged["energy_source"] = supplement.get("energy_source")
        if not primary_nutrition:
            merged["data_quality_issues"] = [
                issue for issue in (primary.get("data_quality_issues") or [])
                if "No nutrition facts" not in issue
            ]

    for field in ("ingredients_text", "brand", "serving_size", "image_url", "quantity"):
        if not merged.get(field) and supplement.get(field):
            merged[field] = supplement[field]

    merged["data_quality_issues"] = list(merged.get("data_quality_issues") or [])
    note = "Missing nutrition values were supplemented from USDA FoodData Central."
    if extra_nutrition and note not in merged["data_quality_issues"]:
        merged["data_quality_issues"].append(note)
    return merged


class UsdaFdcClient:
    """Small, failure-tolerant client for the FoodData Central API."""

    def __init__(
        self,
        api_key: str,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 10.0,
        session: requests.Session | None = None,
    ):
        self.api_key = (api_key or "").strip()
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.update({"Accept": "application/json"})
        if self.api_key:
            # api.data.gov accepts X-Api-Key so the key never appears in URLs/logs.
            self.session.headers.update({"X-Api-Key": self.api_key})

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def _search(self, query: str, data_types: list[str], page_size: int) -> list[dict]:
        if not self.enabled or not query:
            return []
        params = {
            "query": query,
            "dataType": data_types,
            "pageSize": max(1, min(page_size, 25)),
        }
        try:
            response = self.session.get(
                f"{self.base_url}/foods/search", params=params, timeout=self.timeout
            )
        except requests.RequestException as exc:
            logger.warning("USDA FoodData Central search failed: %s", type(exc).__name__)
            return []
        if response.status_code != 200:
            logger.warning("USDA FoodData Central returned HTTP %s", response.status_code)
            return []
        try:
            payload = response.json()
        except ValueError:
            return []
        foods = payload.get("foods") or []
        return foods if isinstance(foods, list) else []

    def lookup_barcode(self, barcode: str) -> dict | None:
        """Find the exact Branded record for a GTIN/UPC, never a fuzzy guess."""
        for food in self._search(barcode, ["Branded"], 10):
            if _same_barcode(food.get("gtinUpc"), barcode):
                try:
                    return normalize_usda_food(food)
                except ValueError:
                    return None
        return None

    def search(self, query: str, limit: int = 10) -> list[dict]:
        """Search branded and analysed foods by name."""
        foods = self._search(query, ["Branded", "Foundation", "SR Legacy"], limit)
        results = []
        for food in foods[:limit]:
            try:
                results.append(normalize_usda_food(food))
            except ValueError:
                continue
        return results
