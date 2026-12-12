"""Unit tests for the nutrition scoring engine."""
from __future__ import annotations

import pytest

from app.scoring.nutrition_score import calculate_nutrition_score, category_for_score

GOOD = {
    "energy_kcal": 120,
    "sugars_g": 2,
    "saturated_fat_g": 0.5,
    "sodium_mg": 60,
    "fiber_g": 6,
    "protein_g": 10,
    "fruits_veg_legumes_pct": 90,
}

BAD = {
    "energy_kcal": 560,
    "sugars_g": 45,
    "saturated_fat_g": 12,
    "sodium_mg": 1200,
    "fiber_g": 0.5,
    "protein_g": 2,
    "fruits_veg_legumes_pct": 0,
}


def test_healthy_product_scores_excellent():
    result = calculate_nutrition_score(GOOD)
    assert result.score >= 75, result
    assert result.category == "Excellent"
    assert result.completeness_pct == 100.0
    assert result.confidence == "high"
    assert result.missing_fields == []


def test_unhealthy_product_scores_poor_and_lower_than_healthy():
    healthy = calculate_nutrition_score(GOOD)
    unhealthy = calculate_nutrition_score(BAD)
    assert unhealthy.score < healthy.score
    assert unhealthy.category in {"Poor", "Moderate"}
    assert unhealthy.negative_points > healthy.negative_points


def test_score_is_bounded_and_int():
    for nutrition in (GOOD, BAD, {"energy_kcal": 0}):
        result = calculate_nutrition_score(nutrition)
        assert isinstance(result.score, int)
        assert 0 <= result.score <= 100


def test_extreme_values_are_clamped_to_0_100():
    extreme = {
        "energy_kcal": 9999,
        "sugars_g": 999,
        "saturated_fat_g": 999,
        "sodium_mg": 99999,
        "fiber_g": 0,
        "protein_g": 0,
    }
    result = calculate_nutrition_score(extreme)
    assert result.score == 0
    assert 0 <= result.score <= 100
    assert result.category == "Poor"


def test_zero_nutrients_score_100():
    result = calculate_nutrition_score(
        {"energy_kcal": 0, "sugars_g": 0, "saturated_fat_g": 0, "sodium_mg": 0}
    )
    assert result.score == 100
    assert result.category == "Excellent"
    assert result.scored is True


def test_empty_input_is_unscored_and_zero_completeness():
    result = calculate_nutrition_score({})
    assert result.scored is False
    assert result.score == 0
    assert result.completeness_pct == 0.0
    assert result.category == "Insufficient data"
    assert len(result.missing_fields) == 7


def test_numeric_strings_and_booleans_are_not_accepted_as_measurements():
    result = calculate_nutrition_score(
        {
            "energy_kcal": "250",
            "sugars_g": True,
            "saturated_fat_g": 1,
            "sodium_mg": 10,
        }
    )
    assert "energy_kcal" in result.missing_fields
    assert "sugars_g" in result.missing_fields
    assert result.scored is False  # only 2 of 4 negative nutrients remain


def test_missing_fields_are_not_treated_as_zero():
    partial = {"energy_kcal": 500, "sugars_g": 40}
    result = calculate_nutrition_score(partial)
    assert set(result.missing_fields) == {
        "saturated_fat_g",
        "sodium_mg",
        "fiber_g",
        "protein_g",
        "fruits_veg_legumes_pct",
    }
    assert result.completeness_pct == pytest.approx(2 / 7 * 100, abs=0.1)
    assert result.confidence == "low"
    assert result.breakdown["negative"]["sugars_g"]["value"] == 40
    # Missing sodium must not contribute 0 points silently.
    assert "sodium_mg" not in result.breakdown["negative"]


def test_completeness_percentage_reflects_available_data():
    result = calculate_nutrition_score({**GOOD, "fiber_g": None})
    assert result.completeness_pct == pytest.approx(6 / 7 * 100, abs=0.1)
    assert "fiber_g" in result.missing_fields


def test_negative_and_non_numeric_values_rejected():
    result = calculate_nutrition_score({"sugars_g": -5, "protein_g": "unknown", "energy_kcal": 100})
    assert result.missing_fields.count("sugars_g") == 1
    assert "protein_g" in result.missing_fields
    assert result.completeness_pct == pytest.approx(1 / 7 * 100, abs=0.1)


def test_beverage_uses_beverage_tables():
    beverage = {
        "energy_kcal": 20,
        "sugars_g": 1,
        "saturated_fat_g": 0,
        "sodium_mg": 10,
        "is_beverage": True,
    }
    result = calculate_nutrition_score(beverage)
    assert result.product_type == "beverage"
    # 1 g sugar gets 1 point on the beverage table (solid table would give 0).
    assert result.breakdown["negative"]["sugars_g"]["points"] == 1
    # Fibre/protein are not scored for beverages.
    assert "fiber_g" not in result.breakdown["positive"]


def test_beverage_detected_from_categories():
    result = calculate_nutrition_score({"sugars_g": 9}, categories=["en:beverages", "en:sodas"])
    assert result.product_type == "beverage"


def test_sugar_sweetened_beverage_scores_lower_than_water():
    water = calculate_nutrition_score(
        {"energy_kcal": 0, "sugars_g": 0, "saturated_fat_g": 0, "sodium_mg": 0, "is_beverage": True}
    )
    cola = calculate_nutrition_score(
        {"energy_kcal": 42, "sugars_g": 10.6, "saturated_fat_g": 0, "sodium_mg": 4, "is_beverage": True}
    )
    assert water.score == 100
    assert cola.score < water.score


def test_high_negative_products_ignore_protein_points_without_fruit_content():
    nutrition = {
        "energy_kcal": 600,
        "sugars_g": 50,
        "saturated_fat_g": 15,
        "sodium_mg": 1500,
        "fiber_g": 1,
        "protein_g": 25,
        "fruits_veg_legumes_pct": 0,
    }
    result = calculate_nutrition_score(nutrition)
    assert "protein_g" not in result.breakdown["positive"]
    assert any("Protein points" in note for note in result.notes)


def test_category_boundaries():
    assert category_for_score(100)[0] == "Excellent"
    assert category_for_score(95)[0] == "Excellent"
    assert category_for_score(94)[0] == "Good"
    assert category_for_score(75)[0] == "Good"
    assert category_for_score(74)[0] == "Moderate"
    assert category_for_score(50)[0] == "Moderate"
    assert category_for_score(49)[0] == "Poor"
    assert category_for_score(0)[0] == "Poor"


def test_partial_negative_data_is_not_scored_as_healthy():
    # Only energy is known: missing sugars/saturated fat/sodium must not be
    # treated as zero and turned into a near-perfect score.
    result = calculate_nutrition_score({"energy_kcal": 100})
    assert result.scored is False
    assert result.score == 0
    assert result.category == "Insufficient data"
    assert any("three of energy" in note for note in result.notes)


def test_sugary_spread_scores_poor():
    # Nutella-like per-100 g values: 539 kcal, 56.3 g sugars, 10.6 g sat fat.
    result = calculate_nutrition_score(
        {
            "energy_kcal": 539,
            "sugars_g": 56.3,
            "saturated_fat_g": 10.6,
            "sodium_mg": 43,
            "fiber_g": 0,
            "protein_g": 6.3,
        }
    )
    assert result.scored is True
    assert result.category == "Poor"


def test_empty_nutrition_is_not_scored_instead_of_scoring_high():
    result = calculate_nutrition_score({})
    assert result.completeness_pct == 0.0
    assert result.confidence == "low"
    assert result.negative_points == 0
    assert result.score == 0
    assert result.scored is False
    assert result.category == "Insufficient data"
    assert len(result.missing_fields) == 7


def test_type_error_for_non_dict():
    with pytest.raises(TypeError):
        calculate_nutrition_score([])  # type: ignore[arg-type]


def test_beverage_detection_ignores_umbrella_categories():
    solid = calculate_nutrition_score(
        {"energy_kcal": 350, "sugars_g": 2, "saturated_fat_g": 0.4, "sodium_mg": 300},
        categories=["en:plant-based-foods-and-beverages", "en:noodles"],
    )
    assert solid.product_type == "solid"

    drink = calculate_nutrition_score(
        {"energy_kcal": 42, "sugars_g": 10.6, "saturated_fat_g": 0, "sodium_mg": 4},
        categories=["en:beverages", "en:sodas"],
    )
    assert drink.product_type == "beverage"
