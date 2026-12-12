"""Transparent, testable nutrition scoring engine.

The scoring model is *inspired by* the public Nutri-Score algorithm (Sante
Publique France, 2017 general-foods tables) but it is an independent,
simplified implementation. It is not an official Nutri-Score calculation and
the output must never be presented as certification or regulatory approval.

Design rules:
* All inputs are per 100 g (solids) or per 100 ml (beverages).
* Missing values are skipped, never coerced to zero.
* A score needs at least three of the four negative nutrients; otherwise the
  result is labelled "Insufficient data".
* Every calculation returns the components used, the components missing and a
  data-completeness percentage so the UI can be honest about confidence.
* The score (0-100) is separated from personal suitability, which lives in the
  AI/rule-based analysis layer.

Reference for the point tables: Nutri-Score scientific committee tables,
general foods (solids) and beverages, per 100 g / 100 ml.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any

from ..utils.food_taxonomy import categories_indicate_beverage

# --------------------------------------------------------------------------
# Point tables (inclusive upper bounds; last band is "above previous bound")
# --------------------------------------------------------------------------

ENERGY_KCAL_SOLID = [80, 160, 240, 320, 400, 480, 560, 640, 720, 800]
SUGARS_SOLID = [4.5, 9, 13.5, 18, 22.5, 27, 31, 36, 40, 45]
SAT_FAT_SOLID = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
SODIUM_MG_SOLID = [90, 180, 270, 360, 450, 540, 630, 720, 810, 900]

FIBRE_SOLID = [0.9, 1.9, 2.8, 3.7, 4.7]  # 0..5 points
PROTEIN_SOLID = [1.6, 3.2, 4.8, 6.4, 8.0]  # 0..5 points
FRUIT_VEG_SOLID = [(40, 0), (60, 1), (80, 2), (100, 5)]  # % -> points

ENERGY_KCAL_BEVERAGE = [0, 7, 14, 22, 29, 36, 43, 50, 57, 65]  # 0..10
SUGARS_BEVERAGE = [0, 1.5, 3, 4.5, 6, 7.5, 9, 10.5, 12, 13.5]

MAX_POINTS = 40   # worst case: 40 negatives and no positive points

# A credible score needs most of the negative nutrients. With only one or two
# of them present, a high score would effectively treat the missing values as
# zero, so the result is reported as insufficient data instead.
MIN_NEGATIVE_COMPONENTS = 3

# Fields we try to collect. fruits_veg_pct is optional upstream data.
TRACKED_FIELDS = [
    "energy_kcal",
    "sugars_g",
    "saturated_fat_g",
    "sodium_mg",
    "fiber_g",
    "protein_g",
    "fruits_veg_legumes_pct",
]


@dataclass
class ScoreResult:
    score: int
    category: str
    band_color: str
    negative_points: int
    positive_points: int
    net_points: int
    breakdown: dict[str, Any]
    missing_fields: list[str]
    completeness_pct: float
    confidence: str
    product_type: str
    scored: bool = True
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _band_points(value: float, thresholds: list[float]) -> int:
    """Return 0..len(thresholds) for a value against ascending thresholds."""
    for index, limit in enumerate(thresholds):
        if value <= limit:
            return index
    return len(thresholds)


def _fruit_veg_points(pct: float | None) -> int:
    if pct is None:
        return 0
    for limit, points in FRUIT_VEG_SOLID:
        if pct <= limit:
            return points
    return 5


def category_for_score(score: int) -> tuple[str, str]:
    """Map 0-100 onto four labels aligned with Nutri-Score-style grades.

    With net points mapped linearly (0 -> 100, 40 -> 0), these bands make
    grade A/B products Excellent, grade C Good, grade D Moderate and grade E
    Poor, instead of letting typical junk food land in "Moderate".
    """
    if score >= 95:
        return "Excellent", "#1b7f4b"
    if score >= 75:
        return "Good", "#5aa832"
    if score >= 50:
        return "Moderate", "#e0a400"
    return "Poor", "#c0392b"


def _confidence(completeness: float) -> str:
    if completeness >= 85:
        return "high"
    if completeness >= 50:
        return "medium"
    return "low"


def _is_beverage(nutrition: dict, categories: list[str] | None) -> bool:
    for key in ("is_beverage", "is_liquid"):
        if key in nutrition and isinstance(nutrition[key], bool):
            return nutrition[key]
    return categories_indicate_beverage(categories)


def calculate_nutrition_score(
    nutrition: dict, categories: list[str] | None = None
) -> ScoreResult:
    """Score a product's nutrition facts.

    ``nutrition`` keys (all optional; per 100 g / 100 ml):
        energy_kcal, sugars_g, saturated_fat_g, sodium_mg, fiber_g, protein_g,
        fruits_veg_legumes_pct, is_beverage
    """
    if not isinstance(nutrition, dict):
        raise TypeError("nutrition must be a dict")

    values: dict[str, float | None] = {}
    for name in TRACKED_FIELDS:
        raw = nutrition.get(name)
        if raw is None or raw == "":
            values[name] = None
            continue
        # Booleans are not measurements, and numeric strings are rejected so a
        # unit mix-up ("5 g" vs 5) cannot silently become a value.
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            values[name] = None
            continue
        try:
            number = float(raw)
        except (TypeError, ValueError):
            values[name] = None
            continue
        if number < 0:
            values[name] = None
            continue
        values[name] = number

    missing = [name for name in TRACKED_FIELDS if values[name] is None]
    present = len(TRACKED_FIELDS) - len(missing)
    completeness = round(present / len(TRACKED_FIELDS) * 100, 1)

    is_beverage = _is_beverage(nutrition, categories)
    product_type = "beverage" if is_beverage else "solid"

    energy_key = "energy_kcal"
    energy_table = ENERGY_KCAL_BEVERAGE if is_beverage else ENERGY_KCAL_SOLID
    sugars_table = SUGARS_BEVERAGE if is_beverage else SUGARS_SOLID

    neg_components: dict[str, dict[str, Any]] = {}

    def add_negative(name: str, table: list[float], unit: str) -> None:
        value = values.get(name)
        if value is None:
            return
        points = _band_points(value, table)
        neg_components[name] = {"value": round(value, 2), "unit": unit, "points": points}

    add_negative(energy_key, energy_table, "kcal")
    add_negative("sugars_g", sugars_table, "g")
    add_negative("saturated_fat_g", SAT_FAT_SOLID, "g")
    add_negative("sodium_mg", SODIUM_MG_SOLID, "mg")

    negative_points = sum(item["points"] for item in neg_components.values())

    pos_components: dict[str, dict[str, Any]] = {}
    if not is_beverage:
        if values["fiber_g"] is not None:
            p = _band_points(values["fiber_g"], FIBRE_SOLID)
            pos_components["fiber_g"] = {"value": round(values["fiber_g"], 2), "unit": "g", "points": p}
        if values["protein_g"] is not None:
            p = _band_points(values["protein_g"], PROTEIN_SOLID)
            pos_components["protein_g"] = {"value": round(values["protein_g"], 2), "unit": "g", "points": p}
        if values["fruits_veg_legumes_pct"] is not None:
            p = _fruit_veg_points(values["fruits_veg_legumes_pct"])
            pos_components["fruits_veg_legumes_pct"] = {
                "value": round(values["fruits_veg_legumes_pct"], 1),
                "unit": "%",
                "points": p,
            }
    else:
        # Beverage variant: only fruit/vegetable contribution is positive.
        if values["fruits_veg_legumes_pct"] is not None:
            p = _fruit_veg_points(values["fruits_veg_legumes_pct"])
            pos_components["fruits_veg_legumes_pct"] = {
                "value": round(values["fruits_veg_legumes_pct"], 1),
                "unit": "%",
                "points": p,
            }

    positive_points = sum(item["points"] for item in pos_components.values())

    notes: list[str] = []
    # General-foods rule: when negative points >= 11, protein points only count
    # if the fruit/vegetable/nut component is at its maximum (5 points).
    if not is_beverage and negative_points >= 11 and "protein_g" in pos_components:
        fruit_points = 0
        if "fruits_veg_legumes_pct" in pos_components:
            fruit_points = pos_components["fruits_veg_legumes_pct"]["points"]
        if fruit_points != 5:
            removed = pos_components.pop("protein_g")
            positive_points -= removed["points"]
            notes.append(
                "Protein points were not counted because the product is high in negative nutrients."
            )

    net_points = negative_points - positive_points
    # Map net points onto 0..100 where a net of 0 or better is 100. Positive
    # net points (worse nutrition) reduce the score linearly down to 0 at 40.
    score = round(100 - (net_points / MAX_POINTS) * 100)
    score = max(0, min(100, score))
    category, color = category_for_score(score)
    scored = True
    if len(neg_components) < MIN_NEGATIVE_COMPONENTS:
        # Too many negative nutrients are unknown. Returning a high score here
        # would imply the product is healthy, which the data does not support.
        score = 0
        category = "Insufficient data"
        color = "#7f8c8d"
        scored = False
        notes.append(
            "At least three of energy, total sugars, saturated fat and sodium are needed "
            "to calculate a score; only "
            f"{len(neg_components)} of 4 were available."
        )

    if missing:
        notes.append(
            "Missing per-100 g values were skipped (not treated as zero): " + ", ".join(missing) + "."
        )
    if completeness < 50:
        notes.append("Low data completeness: treat this score as indicative only.")
    if is_beverage and "fiber_g" in values and values["fiber_g"] is not None:
        notes.append("Fibre and protein are not scored for beverages in this model.")
    if values["fruits_veg_legumes_pct"] is None:
        notes.append(
            "Fruit/vegetable/legume content was unavailable, so those positive points could not be awarded."
        )

    return ScoreResult(
        score=score,
        category=category,
        band_color=color,
        negative_points=negative_points,
        positive_points=positive_points,
        net_points=net_points,
        breakdown={"negative": neg_components, "positive": pos_components},
        missing_fields=missing,
        completeness_pct=completeness,
        confidence=_confidence(completeness),
        product_type=product_type,
        scored=scored,
        notes=notes,
    )
