"""Small, clearly-labelled sample data for the credential-free demo account.

This runs only when demo mode is enabled and a local repository is in use. It is
idempotent: sample scans are detected by their fixed demo barcodes. Supabase
deployments must run ``database/seed_demo.sql`` explicitly instead.
"""
from __future__ import annotations

import logging

from ..utils.errors import StorageError
from .auth import DEMO_USER_ID

logger = logging.getLogger(__name__)

DEMO_EMAIL = "demo@nutriscan.local"
DEMO_NAME = "Demo User (sample data)"

_DEMO_PRODUCT = {
    "barcode": "8900000000001",
    "name": "Sample Multigrain Biscuits",
    "brand": "Sample Foods",
    "image_url": None,
    "quantity": "150 g",
    "serving_size": "30 g",
    "categories": ["en:snacks", "en:biscuits"],
    "ingredients_text": "Whole wheat flour, oats, sugar, edible vegetable oil, salt",
    "allergens": ["gluten"],
    "additives": [],
    "nutrition": {
        "energy_kcal": 470.0,
        "fat_g": 20.0,
        "saturated_fat_g": 8.0,
        "carbohydrates_g": 62.0,
        "sugars_g": 22.0,
        "protein_g": 7.0,
        "fiber_g": 5.0,
        "sodium_mg": 480.0,
    },
    "nutrition_per": "100g",
    "nova_group": 4,
    "nutriscore_grade": "d",
    "data_quality_issues": ["Sample data; not a real product."],
    "nutrition_source": "Sample data (not a real product)",
    "energy_source": "energy-kcal_100g",
}

_DEMO_SCORE = {
    "score": 46,
    "category": "Moderate",
    "band_color": "#e0a400",
    "negative_points": 22,
    "positive_points": 8,
    "net_points": 14,
    "breakdown": {"negative": {}, "positive": {}},
    "missing_fields": ["fruits_veg_legumes_pct"],
    "completeness_pct": 71.4,
    "confidence": "medium",
    "product_type": "solid",
    "scored": True,
    "notes": ["Sample data for demonstration only."],
}

_DEMO_ANALYSIS = {
    "generated_by": "rule_based",
    "model": None,
    "reviewers": [],
    "nutrition_analysis": {
        "summary": "Sample analysis showing how fibre and sugar are presented.",
        "highlights": ["Contains some fibre"],
        "concerns": ["High sugar"],
    },
    "ingredient_analysis": {
        "summary": "Sample ingredient list.",
        "processing_level": "ultra-processed",
        "notable_ingredients": ["sugar"],
        "allergens": ["gluten"],
        "concerns": [],
    },
    "personal_suitability": {
        "verdict": "caution",
        "explanation": "Sample suitability note.",
        "allergy_notes": [],
        "goal_notes": [],
    },
    "recommendation": {
        "overall": "Sample recommendation.",
        "advantages": ["Fibre"],
        "disadvantages": ["Sugar"],
        "alternatives": [],
        "consumption_guidance": "Occasional small portion.",
        "conclusion": "Sample conclusion.",
    },
    "critical_review": {
        "missing_information": ["Fruit/vegetable/legume content unavailable."],
        "uncertainties": [],
        "overclaim_risks": [],
        "limitations": ["Sample data for demonstration only."],
    },
    "council_summary": {
        "headline": "Sample assessment — moderate nutrition score.",
        "key_observations": [],
        "practical_observations": [],
        "bottom_line": "Explore the full analysis with a real product.",
    },
    "confidence": "medium",
    "disclaimer": "Sample data for demonstration only. Not medical advice.",
    "notes": [],
}


def seed_demo_data(repo, *, enabled: bool, backend_name: str) -> None:
    """Insert demo profile/sample scans when safe and idempotent."""
    if not enabled or backend_name == "supabase":
        return
    try:
        if repo.get_profile(DEMO_USER_ID) is None:
            repo.upsert_profile(
                DEMO_USER_ID,
                {
                    "name": DEMO_NAME,
                    "age_group": "adult_18_29",
                    "dietary_preference": "vegetarian",
                    "allergies": ["peanut"],
                    "activity_level": "moderate",
                    "nutrition_goals": ["general_health", "low_sugar"],
                    "health_data_consent": False,
                    "health_conditions": [],
                },
                email=DEMO_EMAIL,
                name=DEMO_NAME,
            )
        existing = repo.list_scans(DEMO_USER_ID, limit=100)
        if not any(scan.get("is_sample_data") for scan in existing):
            repo.create_scan(
                DEMO_USER_ID,
                {
                    "barcode": _DEMO_PRODUCT["barcode"],
                    "product_name": _DEMO_PRODUCT["name"],
                    "brand": _DEMO_PRODUCT["brand"],
                    "image_url": None,
                    "score": _DEMO_SCORE["score"],
                    "score_category": _DEMO_SCORE["category"],
                    "completeness_pct": _DEMO_SCORE["completeness_pct"],
                    "generated_by": "rule_based",
                    "is_sample_data": True,
                    "product_snapshot": _DEMO_PRODUCT,
                    "score_snapshot": _DEMO_SCORE,
                    "analysis_snapshot": _DEMO_ANALYSIS,
                },
            )
    except StorageError as exc:
        # Demo data is a convenience: it must never prevent the app starting.
        logger.warning("Could not seed local demo data: %s", exc)
