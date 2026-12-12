"""Deterministic, explainable fallback analysis.

Used when NVIDIA NIM is not configured or fails. Results are always labelled
``generated_by: rule_based`` so the UI can state that clearly.
"""
from __future__ import annotations

from typing import Any

from ..scoring.guidance import DISCLAIMER
from .prompts import REVIEWER_ROLES


def _fmt(value: Any, unit: str) -> str:
    if value is None:
        return "unavailable"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return f"{value} {unit}"


def _collect_allergy_matches(product: dict, profile: dict | None) -> list[str]:
    if not profile:
        return []
    allergies = [a.lower() for a in (profile.get("allergies") or [])]
    if not allergies:
        return []
    notes = []
    allergens = [a.lower() for a in (product.get("allergens") or [])]
    ingredients = (product.get("ingredients_text") or "").lower()
    for allergy in allergies:
        if allergy in allergens or (ingredients and allergy in ingredients):
            notes.append(
                f"The product lists or mentions '{allergy}', which conflicts with the allergy "
                "recorded in your profile. Avoid it unless a clinician confirms it is safe for you."
            )
    return notes


def _dietary_conflicts(product: dict, profile: dict | None) -> list[str]:
    if not profile:
        return []
    preference = (profile.get("dietary_preference") or "").lower()
    ingredients = (product.get("ingredients_text") or "").lower()
    if not ingredients:
        return []
    notes = []
    animal_markers = {
        "gelatin": "gelatin",
        "gelatine": "gelatin",
        "carmine": "carmine (E120)",
        "lard": "lard",
        "anchovy": "anchovy",
        "fish": "fish",
        "chicken": "chicken",
        "beef": "beef",
        "pork": "pork",
    }
    dairy_markers = ("milk", "whey", "casein", "butter", "cheese", "cream", "ghee", "curd", "yogurt")
    egg_markers = ("egg", "albumen", "ovalbumin")
    if preference in {"vegetarian", "vegan", "jain"}:
        for marker, label in animal_markers.items():
            if marker in ingredients:
                notes.append(f"The ingredient list mentions {label}, which is not compatible with a {preference} diet.")
    if preference == "vegan":
        for marker in dairy_markers:
            if marker in ingredients:
                notes.append(f"The ingredient list mentions {marker}, which is not vegan.")
                break
        for marker in egg_markers:
            if marker in ingredients:
                notes.append("The ingredient list mentions egg, which is not vegan.")
                break
    if preference == "jain":
        for marker in ("onion", "garlic", "potato", "ginger", "carrot"):
            if marker in ingredients:
                notes.append(f"Jain diets typically avoid {marker}, which appears in the ingredients.")
    return notes


def build_rule_based_analysis(
    product: dict, score: dict, profile: dict | None = None
) -> dict:
    nutrition = product.get("nutrition") or {}
    missing = score.get("missing_fields") or []
    name = product.get("name") or "This product"
    brand = product.get("brand")

    sugar = nutrition.get("sugars_g")
    sodium = nutrition.get("sodium_mg")
    sat_fat = nutrition.get("saturated_fat_g")
    fiber = nutrition.get("fiber_g")
    protein = nutrition.get("protein_g")
    energy = nutrition.get("energy_kcal")

    highlights: list[str] = []
    concerns: list[str] = []
    advantages: list[str] = []
    disadvantages: list[str] = []

    if fiber is not None and fiber >= 3:
        highlights.append(f"Provides {_fmt(fiber, 'g')} of fibre per 100 g, which supports digestion.")
        advantages.append("Reasonably good source of dietary fibre.")
    if protein is not None and protein >= 6:
        highlights.append(f"Contains {_fmt(protein, 'g')} of protein per 100 g.")
        advantages.append("Useful protein contribution per 100 g.")
    if sugar is not None and sugar <= 5:
        highlights.append(f"Low sugar content at {_fmt(sugar, 'g')} per 100 g.")
        advantages.append("Low in total sugars.")
    if sat_fat is not None and sat_fat <= 1.5:
        highlights.append(f"Low saturated fat at {_fmt(sat_fat, 'g')} per 100 g.")
        advantages.append("Low in saturated fat.")
    if sodium is not None and sodium <= 120:
        highlights.append(f"Low sodium at {_fmt(sodium, 'mg')} per 100 g.")
        advantages.append("Low in sodium.")

    if sugar is not None and sugar > 15:
        concerns.append(f"High sugar: {_fmt(sugar, 'g')} per 100 g.")
        disadvantages.append("High in total sugars, so portion size matters.")
    elif sugar is not None and sugar > 8:
        concerns.append(f"Moderate sugar content: {_fmt(sugar, 'g')} per 100 g.")
    if sodium is not None and sodium > 500:
        concerns.append(f"High sodium: {_fmt(sodium, 'mg')} per 100 g.")
        disadvantages.append("High in sodium relative to general daily guidance.")
    if sat_fat is not None and sat_fat > 5:
        concerns.append(f"High saturated fat: {_fmt(sat_fat, 'g')} per 100 g.")
        disadvantages.append("High in saturated fat.")
    if energy is not None and energy > 450:
        concerns.append(f"Energy dense: {_fmt(energy, 'kcal')} per 100 g.")

    additives = product.get("additives") or []
    ingredients = (product.get("ingredients_text") or "").lower()
    notable: list[str] = []
    for keyword, label in (
        ("sugar", "Added sugar"),
        ("syrup", "Syrup / liquid sweetener"),
        ("palm oil", "Palm oil"),
        ("artificial", "Artificial flavouring"),
        ("preservative", "Preservatives"),
        ("colour", "Colours"),
        ("colour", "Colours"),
        ("sweetener", "Sweeteners"),
    ):
        if keyword in ingredients and label not in notable:
            notable.append(label)
    if additives:
        notable.extend(additives[:5])

    processing = "unknown"
    nova = product.get("nova_group")
    if nova == 1:
        processing = "minimally processed"
    elif nova == 2:
        processing = "processed"
    elif nova in (3, 4):
        processing = "ultra-processed" if nova == 4 else "processed"

    ingredient_concerns = []
    if additives:
        ingredient_concerns.append(
            f"The label lists {len(additives)} additive(s): " + ", ".join(additives[:6]) + "."
        )
    if "palm oil" in ingredients:
        ingredient_concerns.append("Contains palm oil; consider limiting overall saturated fat intake.")

    allergen_notes = _collect_allergy_matches(product, profile)
    diet_notes = _dietary_conflicts(product, profile)
    goal_notes: list[str] = []
    verdict = "insufficient_data"
    verdict_explanation = (
        "There is not enough nutrition data to judge suitability. Only the values listed above were available."
    )

    if profile:
        goals = [g.lower() for g in (profile.get("nutrition_goals") or [])]
        if sugar is not None and sugar > 15 and ("low_sugar" in goals or "weight_loss" in goals or "diabetes_awareness" in goals):
            goal_notes.append("The sugar content works against your stated low-sugar or weight goal.")
        if sodium is not None and sodium > 500 and ("low_sodium" in goals or "heart_health" in goals):
            goal_notes.append("The sodium content is high for a heart-health or low-sodium goal.")
        if protein is not None and protein >= 6 and ("high_protein" in goals or "muscle_gain" in goals):
            goal_notes.append("The protein content supports your high-protein goal.")
        if fiber is not None and fiber >= 3 and "better_digestion" in goals:
            goal_notes.append("The fibre content supports your digestion goal.")

        is_minor = bool(
            (profile.get("age") or 0) < 18
            or profile.get("age_group") in {"child_under_5", "child_5_12", "teen_13_17"}
        )
        if allergen_notes:
            verdict = "unsuitable"
            verdict_explanation = "A recorded allergy appears to match this product. Avoid it."
        elif diet_notes:
            verdict = "caution"
            verdict_explanation = "The product may conflict with your dietary preference."
        elif score.get("score", 0) >= 55:
            verdict = "suitable"
            verdict_explanation = "No allergy conflict was found and the nutrition profile is reasonable for occasional use."
        else:
            verdict = "caution"
            verdict_explanation = "No allergy conflict was found, but the nutrition profile suggests limiting frequency or portion size."
        if is_minor:
            verdict_explanation += (
                " As you are under 18, this is general food education only - no personalised diet targets are given."
            )
        if score.get("completeness_pct", 0) < 50:
            verdict = "insufficient_data"
            verdict_explanation = (
                "Too many nutrition values are missing for a reliable suitability assessment."
            )

    category = score.get("category", "Moderate")
    overall = (
        f"{name}{' by ' + brand if brand else ''} receives a simplified nutrition score of "
        f"{score.get('score')}/100 ({category}). This is a rule-based assessment, not AI-generated "
        "and not official Nutri-Score."
    )

    alternatives: list[str] = []
    if sugar is not None and sugar > 15:
        alternatives.append("Plain, unsweetened versions of the same food category.")
    if sodium is not None and sodium > 500:
        alternatives.append("Lower-salt alternatives such as unsalted nuts, plain oats or fresh snacks.")
    if sat_fat is not None and sat_fat > 5:
        alternatives.append("Options baked rather than fried, or lower-fat variants.")

    guidance = "Compare the label with your overall daily intake and keep portions moderate."
    if missing:
        guidance += " Some nutrition values were missing, so check the physical label before relying on this score."
    if sugar is not None and sugar > 15:
        guidance += " Keep sweetened products to occasional, small servings."
    if sodium is not None and sodium > 500:
        guidance += " Balance higher-sodium foods with fresh, unsalted meals during the day."

    conclusion = (
        f"Overall: {category.lower()} nutritional profile with "
        f"{score.get('completeness_pct', 0)}% data completeness."
    )

    missing_information = [
        f"{field.replace('_', ' ')} was not supplied." for field in missing
    ]
    uncertainties: list[str] = []
    if score.get("completeness_pct", 0) < 85:
        uncertainties.append(
            "The score is based on incomplete label data, so it should be treated as indicative only."
        )
    if not product.get("ingredients_text"):
        uncertainties.append("The ingredient list was unavailable, so ingredient and allergen checks are limited.")
    if not product.get("allergens"):
        uncertainties.append(
            "No declared allergens were supplied. This does not prove the product is allergen-free."
        )
    if verdict == "insufficient_data":
        uncertainties.append("There was not enough data for a personal suitability judgement.")

    overclaim_risks = [
        "A high nutrition score does not mean the product is suitable for everyone or safe for a person with an allergy.",
        "This is not official Nutri-Score, not a medical assessment and not a regulatory certification.",
    ]
    limitations = [
        "Only the nutrition and ingredient values provided by the data source were considered.",
        "The score is a simplified educational model and has not been clinically validated.",
    ]

    council_headline = (
        f"{name}: score {score.get('score')}/100 ({category}), "
        f"{score.get('completeness_pct', 0)}% data completeness."
    )
    key_observations = (highlights[:4] + concerns[:4])[:6]
    if not key_observations:
        key_observations = ["No notable nutrition observations could be made from the supplied values."]

    return {
        "generated_by": "rule_based",
        "model": None,
        "reviewers": REVIEWER_ROLES,
        "nutrition_analysis": {
            "summary": (
                f"Per {product.get('nutrition_per', '100 g')}: energy {_fmt(energy, 'kcal')}, "
                f"total fat {_fmt(nutrition.get('fat_g'), 'g')}, saturated fat {_fmt(sat_fat, 'g')}, "
                f"carbohydrates {_fmt(nutrition.get('carbohydrates_g'), 'g')}, sugars {_fmt(sugar, 'g')}, "
                f"protein {_fmt(protein, 'g')}, fibre {_fmt(fiber, 'g')}, sodium {_fmt(sodium, 'mg')}."
            ),
            "highlights": highlights,
            "concerns": concerns,
        },
        "ingredient_analysis": {
            "summary": (
                (product.get("ingredients_text") or "The ingredient list is not available for this product.")[:600]
            ),
            "processing_level": processing,
            "notable_ingredients": notable,
            "allergens": product.get("allergens") or [],
            "concerns": ingredient_concerns,
        },
        "personal_suitability": {
            "verdict": verdict,
            "explanation": verdict_explanation,
            "allergy_notes": allergen_notes + diet_notes,
            "goal_notes": goal_notes,
        },
        "recommendation": {
            "overall": overall,
            "advantages": advantages or ["No clear nutritional advantage stands out from the available data."],
            "disadvantages": disadvantages or ["No major nutritional disadvantage stands out from the available data."],
            "alternatives": alternatives,
            "consumption_guidance": guidance,
            "conclusion": conclusion,
        },
        "critical_review": {
            "missing_information": missing_information,
            "uncertainties": uncertainties,
            "overclaim_risks": overclaim_risks,
            "limitations": limitations,
        },
        "council_summary": {
            "headline": council_headline,
            "key_observations": key_observations,
            "practical_observations": [guidance],
            "bottom_line": overall,
        },
        "confidence": score.get("confidence", "low"),
        "disclaimer": DISCLAIMER,
        "notes": ["This analysis was produced by deterministic rules because the AI service was unavailable."],
    }
