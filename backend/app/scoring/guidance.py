"""Nutrition guidance references shown to users (India + international).

These are informational references, not regulatory claims. Every entry carries
its source, version/effective date and retrieval date so the UI can cite it.
"""
from __future__ import annotations

GUIDANCE_REFERENCES = [
    {
        "id": "fssai-label-2020",
        "source": "FSSAI",
        "title": "Food Safety and Standards (Labelling and Display) Regulations, 2020",
        "effective": "2020 (amended 2022)",
        "retrieved": "2026-11-04",
        "url": "https://www.fssai.gov.in/",
        "note": "Indian packaged-food labelling requirements; used to explain label fields.",
    },
    {
        "id": "icmr-nin-2024",
        "source": "ICMR-NIN",
        "title": "Dietary Guidelines for Indians, 2024 (National Institute of Nutrition)",
        "effective": "2024",
        "retrieved": "2026-11-04",
        "url": "https://www.nin.res.in/",
        "note": "General Indian dietary guidance: limit added sugar, salt and ultra-processed foods.",
    },
    {
        "id": "who-healthy-diet",
        "source": "WHO",
        "title": "Healthy diet fact sheet",
        "effective": "2024 update",
        "retrieved": "2026-11-04",
        "url": "https://www.who.int/news-room/fact-sheets/detail/healthy-diet",
        "note": "WHO recommends limiting free sugars to <10% of energy and salt to <5 g/day.",
    },
    {
        "id": "who-sugar-guideline",
        "source": "WHO",
        "title": "Guideline: Sugars intake for adults and children",
        "effective": "2015",
        "retrieved": "2026-11-04",
        "url": "https://www.who.int/publications/i/item/9789241549028",
        "note": "Conditional recommendation to reduce free sugars to below 10% of total energy intake.",
    },
]

SCORE_METHOD = (
    "Simplified Nutri-Score-inspired model. Each per-100 g/ml nutrient maps to points using "
    "general-food or beverage tables; negative points are offset by fibre, protein and "
    "fruit/vegetable/legume content. The result is a 0-100 educational score, not official "
    "Nutri-Score, not clinically validated and not a safety certification."
)

DISCLAIMER = (
    "NutriScan AI provides general food information and education only. It is not medical advice, "
    "does not diagnose or treat any condition, and is not affiliated with or certified by FSSAI, "
    "ICMR-NIN, WHO or the official Nutri-Score programme. Always read the product label and consult "
    "a qualified health professional for personal medical decisions."
)


def guidance_for_response() -> dict:
    return {
        "references": GUIDANCE_REFERENCES,
        "disclaimer": DISCLAIMER,
        "score_method": SCORE_METHOD,
    }
