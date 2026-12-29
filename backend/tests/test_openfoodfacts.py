"""Open Food Facts normalisation tests (no network)."""
from __future__ import annotations

from app.services.openfoodfacts import SEARCH_FIELDS, normalize_product


def test_normalisation_converts_sodium_grams_to_milligrams():
    product = normalize_product(
        {
            "code": "12345678",
            "product_name": "Test",
            "nutriments": {"sodium_100g": 0.48, "sugars_100g": 10},
        }
    )
    assert product["nutrition"]["sodium_mg"] == 480.0


def test_normalisation_derives_sodium_from_salt_when_needed():
    product = normalize_product(
        {"code": "12345678", "product_name": "Salty", "nutriments": {"salt_100g": 2.5}}
    )
    assert product["nutrition"]["sodium_mg"] == 1000.0
    assert product["nutrition"]["_sodium_derived_from_salt"] is True


def test_energy_is_converted_from_kilojoules():
    product = normalize_product(
        {"code": "12345678", "product_name": "Energy", "nutriments": {"energy_100g": 418.4}}
    )
    assert product["nutrition"]["energy_kcal"] == 100.0


def test_serving_only_values_are_ignored():
    product = normalize_product(
        {
            "code": "12345678",
            "product_name": "Serving only",
            "nutriments": {"sugars_serving": 12, "sugars_100g": None},
        }
    )
    assert "sugars_g" not in product["nutrition"]
    assert "No nutrition facts" in product["data_quality_issues"][0]


def test_beverage_flag_from_categories():
    product = normalize_product(
        {
            "code": "12345678",
            "product_name": "Cola",
            "categories_tags": ["en:beverages", "en:sodas"],
            "nutriments": {"sugars_100g": 10.6},
        }
    )
    assert product["nutrition_per"] == "100ml"
    assert product["nutrition"]["is_beverage"] is True


def test_missing_name_and_brand_are_reported_not_faked():
    product = normalize_product({"code": "12345678", "nutriments": {}})
    assert product["name"] == "Unnamed product"
    assert product["brand"] is None
    assert any("Brand" in issue for issue in product["data_quality_issues"])


def test_umbrella_category_does_not_mark_food_as_beverage():
    """Open Food Facts hierarchies include broad tags like
    'plant-based-foods-and-beverages'; noodles must stay a solid food."""
    product = normalize_product(
        {
            "code": "12345678",
            "product_name": "Rice Noodles",
            "categories_tags": [
                "en:plant-based-foods-and-beverages",
                "en:plant-based-foods",
                "en:cereals-and-potatoes",
                "en:noodles",
            ],
            "nutriments": {"energy-kcal_100g": 350},
        }
    )
    assert product["nutrition"].get("is_beverage") is None
    assert product["nutrition_per"] == "100g"


def test_search_requests_every_field_used_by_normalisation():
    """Search must not silently drop fields that barcode lookup returns."""
    fields = set(SEARCH_FIELDS.split(","))
    assert {
        "code", "product_name", "product_name_en", "generic_name", "brands",
        "image_front_url", "image_url", "serving_size", "categories",
        "categories_tags", "ingredients_text", "ingredients_text_en",
        "allergens_tags", "additives_tags", "nutriments", "nova_group",
        "nutriscore_grade",
    }.issubset(fields)
