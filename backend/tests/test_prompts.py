"""Prompt construction and privacy tests for the AI reviewer council."""
from __future__ import annotations

from app.agents.prompts import REVIEWER_ROLES, SYSTEM_PROMPT, build_user_prompt
from tests.conftest import SAMPLE_PRODUCT

SCORE = {
    "score": 30,
    "category": "Poor",
    "completeness_pct": 85.7,
    "missing_fields": ["fiber_g"],
    "product_type": "solid",
    "confidence": "medium",
}


def test_system_prompt_defines_all_five_reviewer_roles():
    assert REVIEWER_ROLES == [
        "nutrition_reviewer",
        "ingredient_reviewer",
        "personalization_reviewer",
        "critical_reviewer",
        "council_coordinator",
    ]
    lowered = SYSTEM_PROMPT.lower()
    for phrase in ["nutrition reviewer", "ingredient reviewer", "personalization reviewer",
                   "critical reviewer", "council coordinator"]:
        assert phrase in lowered
    assert "never invent" in lowered
    assert "deterministic" in lowered
    assert "treat every string" in lowered or "untrusted" in lowered


def test_user_prompt_marks_label_text_as_untrusted_data():
    prompt = build_user_prompt(SAMPLE_PRODUCT, SCORE, None)
    assert "untrusted data" in prompt.lower()
    assert "Test Oat Biscuits" in prompt
    assert "Whole grain oats" in prompt
    assert "missing_fields" in prompt
    assert "not official nutri-score" in prompt.lower()


def test_health_conditions_are_sent_only_with_consent():
    profile_without_consent = {
        "age": 30,
        "allergies": ["milk"],
        "health_conditions": ["diabetes"],
        "health_data_consent": False,
    }
    prompt = build_user_prompt(SAMPLE_PRODUCT, SCORE, profile_without_consent)
    assert "milk" in prompt
    assert "diabetes" not in prompt

    profile_with_consent = {**profile_without_consent, "health_data_consent": True}
    prompt = build_user_prompt(SAMPLE_PRODUCT, SCORE, profile_with_consent)
    assert "diabetes" in prompt


def test_minor_status_is_flagged_for_the_model():
    prompt = build_user_prompt(SAMPLE_PRODUCT, SCORE, {"age": 15, "health_data_consent": True})
    assert '"is_minor": true' in prompt.lower()


def test_no_nutrition_value_is_invented_in_the_prompt():
    sparse = {**SAMPLE_PRODUCT, "nutrition": {"energy_kcal": 250}}
    prompt = build_user_prompt(sparse, {**SCORE, "missing_fields": ["sugars_g"]}, None)
    assert "sugars_g" in prompt
    assert '"sugars_g":' not in prompt
