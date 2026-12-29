"""USDA FoodData Central normalisation and enrichment tests (no network)."""
from __future__ import annotations

from app.services.usda_fdc import (
    UsdaFdcClient,
    _same_barcode,
    merge_products,
    needs_enrichment,
    normalize_usda_food,
)


SAMPLE_USDA_FOOD = {
    "fdcId": 2057648,
    "description": "CHEDDAR CHEESE",
    "dataType": "Branded",
    "brandOwner": "Grafton Village Cheese Co, LLC",
    "gtinUpc": "094395000172",
    "ingredients": "Cultured milk, salt, enzymes",
    "servingSize": 28.0,
    "servingSizeUnit": "g",
    "foodCategory": {"description": "Cheese"},
    "foodNutrients": [
        {"nutrientNumber": "208", "nutrientName": "Energy", "value": 393, "unitName": "KCAL"},
        {"nutrientNumber": "204", "nutrientName": "Total lipid (fat)", "value": 28.6, "unitName": "G"},
        {"nutrientNumber": "606", "nutrientName": "Fatty acids, total saturated", "value": 21.4, "unitName": "G"},
        {"nutrientNumber": "205", "nutrientName": "Carbohydrate, by difference", "value": 3.57, "unitName": "G"},
        {"nutrientNumber": "269", "nutrientName": "Total Sugars", "value": 0.0, "unitName": "G"},
        {"nutrientNumber": "203", "nutrientName": "Protein", "value": 21.4, "unitName": "G"},
        {"nutrientNumber": "291", "nutrientName": "Fiber, total dietary", "value": 0.0, "unitName": "G"},
        {"nutrientNumber": "307", "nutrientName": "Sodium, Na", "value": 679, "unitName": "MG"},
    ],
}


def test_normalize_usda_food_maps_all_core_nutrients():
    product = normalize_usda_food(SAMPLE_USDA_FOOD)
    assert product["name"] == "CHEDDAR CHEESE"
    assert product["brand"] == "Grafton Village Cheese Co, LLC"
    assert product["barcode"] == "094395000172"
    assert product["serving_size"] == "28.0 g"
    assert product["ingredients_text"] == "Cultured milk, salt, enzymes"
    assert product["nutrition_source"] == "USDA FoodData Central"
    assert product["nutrition"] == {
        "energy_kcal": 393.0,
        "fat_g": 28.6,
        "saturated_fat_g": 21.4,
        "carbohydrates_g": 3.57,
        "sugars_g": 0.0,
        "protein_g": 21.4,
        "fiber_g": 0.0,
        "sodium_mg": 679.0,
    }
    assert needs_enrichment(product) is False


def test_normalize_usda_food_never_invents_allergens_or_nutriscore():
    product = normalize_usda_food(SAMPLE_USDA_FOOD)
    assert product["allergens"] == []
    assert product["additives"] == []
    assert product["nutriscore_grade"] is None
    assert product["nova_group"] is None
    assert any("Allergens" in issue for issue in product["data_quality_issues"])


def test_normalize_converts_kilojoules_and_sodium_in_grams():
    raw = {
        "description": "Test",
        "foodNutrients": [
            {"nutrientNumber": "208", "value": 418.4, "unitName": "KJ"},
            {"nutrientNumber": "307", "value": 0.48, "unitName": "G"},
        ],
    }
    product = normalize_usda_food(raw)
    assert product["nutrition"]["energy_kcal"] == 100.0
    assert product["nutrition"]["sodium_mg"] == 480.0


def test_barcode_comparison_ignores_leading_zeros():
    assert _same_barcode("094395000172", "94395000172") is True
    assert _same_barcode("094395000172", "94395000173") is False
    assert _same_barcode("", "94395000172") is False


def test_merge_fills_only_missing_fields_and_preserves_identity():
    primary = {
        "name": "OFF name",
        "brand": "OFF brand",
        "nutrition": {"energy_kcal": 390, "sugars_g": 0.5},
        "allergens": ["milk"],
        "nutriscore_grade": "d",
        "nutrition_source": "Open Food Facts",
        "data_quality_issues": [],
    }
    merged = merge_products(primary, normalize_usda_food(SAMPLE_USDA_FOOD))
    assert merged["name"] == "OFF name"
    assert merged["allergens"] == ["milk"]
    assert merged["nutriscore_grade"] == "d"
    assert merged["nutrition"]["energy_kcal"] == 390  # primary wins
    assert merged["nutrition"]["protein_g"] == 21.4  # supplemented
    assert "USDA FoodData Central" in merged["nutrition_source"]
    assert any("supplemented" in issue for issue in merged["data_quality_issues"])


def test_lookup_barcode_rejects_fuzzy_mismatch():
    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "foods": [
                    {**SAMPLE_USDA_FOOD, "gtinUpc": "0000000000000"}
                ]
            }

    class FakeSession:
        headers = {}

        def get(self, url, params=None, timeout=None):
            return FakeResponse()

    client = UsdaFdcClient(api_key="test-key", session=FakeSession())
    assert client.lookup_barcode("94395000172") is None
