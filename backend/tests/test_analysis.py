"""Analysis endpoint and AI fallback tests."""
from __future__ import annotations

from app.agents.coordinator import AnalysisCoordinator
from app.services.nvidia_client import NvidiaUnavailable
from tests.conftest import SAMPLE_PRODUCT, FakeOffClient


def test_analyze_returns_score_and_rule_based_analysis(client, auth):
    response = client.post("/api/analyze", headers=auth, json={"barcode": "8901234567890"})
    assert response.status_code == 200
    body = response.get_json()
    assert body["scan_id"]
    assert 0 <= body["score"]["score"] <= 100
    assert body["score"]["completeness_pct"] == 100.0
    assert body["analysis"]["generated_by"] == "rule_based"
    assert body["analysis"]["recommendation"]["overall"]
    assert body["guidance"]["references"]
    assert body["is_sample_data"] is False


def test_analysis_is_saved_to_history(client, auth):
    client.post("/api/analyze", headers=auth, json={"barcode": "8901234567890"})
    history = client.get("/api/history", headers=auth).get_json()
    assert history["count"] == 1
    assert history["items"][0]["product_name"] == "Test Oat Biscuits"


def test_analyze_requires_barcode_or_product(client, auth):
    response = client.post("/api/analyze", headers=auth, json={})
    assert response.status_code == 400


def test_analyze_with_manual_product_payload(client, auth):
    payload = {
        "product": {
            "name": "Homemade khichdi",
            "nutrition": {
                "energy_kcal": 120,
                "sugars_g": 1,
                "saturated_fat_g": 0.4,
                "sodium_mg": 200,
                "fiber_g": 4,
                "protein_g": 6,
            },
        }
    }
    response = client.post("/api/analyze", headers=auth, json=payload)
    assert response.status_code == 200
    body = response.get_json()
    assert body["source"] == "manual"
    assert body["score"]["score"] > 50


def test_nutrition_only_endpoint_does_not_call_ai_or_persist(client, auth):
    response = client.post("/api/analyze/nutrition", headers=auth, json={"barcode": "8901234567890"})
    assert response.status_code == 200
    assert "analysis" not in response.get_json()
    assert client.get("/api/history", headers=auth).get_json()["count"] == 0


def test_missing_nutrition_data_is_reported_not_invented(client, auth, app):
    sparse = {**SAMPLE_PRODUCT, "nutrition": {"energy_kcal": 250}, "data_quality_issues": []}
    app.extensions["nutriscan"]["off"] = FakeOffClient(product=sparse)
    response = client.post("/api/analyze", headers=auth, json={"barcode": "8901234567890"})
    assert response.status_code == 200
    score = response.get_json()["score"]
    # One negative nutrient is not enough to judge the product; the API reports
    # insufficient data instead of turning missing values into a high score.
    assert score["scored"] is False
    assert score["category"] == "Insufficient data"
    assert score["completeness_pct"] < 50
    assert "sugars_g" in score["missing_fields"]
    assert score["confidence"] == "low"


def test_no_nutrition_at_all_means_no_score(client, auth, app):
    empty = {**SAMPLE_PRODUCT, "nutrition": {}}
    app.extensions["nutriscan"]["off"] = FakeOffClient(product=empty)
    response = client.post("/api/analyze", headers=auth, json={"barcode": "8901234567890"})
    assert response.status_code == 200
    score = response.get_json()["score"]
    assert score["scored"] is False
    assert score["score"] == 0
    assert score["category"] == "Insufficient data"


class FailingNvidia:
    enabled = True
    model = "nvidia/nemotron-3-ultra-550b-a55b"

    def chat_json(self, system_prompt, user_prompt):
        raise NvidiaUnavailable("simulated outage")


class GoodNvidia:
    enabled = True
    model = "nvidia/nemotron-3-ultra-550b-a55b"

    def __init__(self):
        self.calls = 0

    def chat_json(self, system_prompt, user_prompt):
        self.calls += 1
        assert "nvidia/nemotron" not in user_prompt
        return {
            "nutrition_analysis": {"summary": "Oaty and sweet.", "highlights": ["fibre"], "concerns": ["sugar"]},
            "ingredient_analysis": {
                "summary": "Oats, sugar, palm oil.",
                "processing_level": "ultra-processed",
                "notable_ingredients": ["sugar"],
                "allergens": ["milk"],
                "concerns": ["added sugar"],
            },
            "personal_suitability": {
                "verdict": "caution",
                "explanation": "Contains milk.",
                "allergy_notes": ["milk"],
                "goal_notes": [],
            },
            "recommendation": {
                "overall": "Occasional snack.",
                "advantages": ["fibre"],
                "disadvantages": ["sugar"],
                "alternatives": ["plain oats"],
                "consumption_guidance": "Small portion.",
                "conclusion": "Moderate.",
            },
            "critical_review": {
                "missing_information": ["Serving size is not verified."],
                "uncertainties": ["Data comes from a single source."],
                "overclaim_risks": ["Do not treat the score as certification."],
                "limitations": ["Only supplied values were considered."],
            },
            "council_summary": {
                "headline": "Oaty but sugary.",
                "key_observations": ["Some fibre", "High sugar"],
                "practical_observations": ["Keep the portion small."],
                "bottom_line": "A moderate occasional choice.",
            },
            "confidence": "medium",
        }


SCORE = {
    "score": 45,
    "category": "Moderate",
    "completeness_pct": 100.0,
    "missing_fields": [],
    "product_type": "solid",
    "confidence": "high",
}


def test_coordinator_falls_back_when_nvidia_fails():
    coordinator = AnalysisCoordinator(FailingNvidia())
    result = coordinator.analyze(SAMPLE_PRODUCT, SCORE, None)
    assert result["generated_by"] == "rule_based"
    assert result["notes"]
    assert result["recommendation"]["overall"]


def test_coordinator_uses_single_nvidia_request_and_validates_shape():
    nvidia = GoodNvidia()
    coordinator = AnalysisCoordinator(nvidia)
    result = coordinator.analyze(SAMPLE_PRODUCT, SCORE, None)
    assert nvidia.calls == 1
    assert result["generated_by"] == "nvidia_nim"
    assert result["model"] == "nvidia/nemotron-3-ultra-550b-a55b"
    assert result["personal_suitability"]["verdict"] == "caution"
    assert result["ingredient_analysis"]["processing_level"] == "ultra-processed"
    assert result["reviewers"] == [
        "nutrition_reviewer",
        "ingredient_reviewer",
        "personalization_reviewer",
        "critical_reviewer",
        "council_coordinator",
    ]
    assert result["critical_review"]["missing_information"]
    assert result["council_summary"]["headline"] == "Oaty but sugary."
    assert result["disclaimer"]


def test_deterministic_allergy_conflict_cannot_be_overridden_by_ai():
    profile = {
        "allergies": ["milk"],
        "health_data_consent": True,
        "dietary_preference": "vegetarian",
    }
    # The fake model says "caution"; the deterministic check finds milk and must
    # keep the final verdict at "unsuitable".
    result = AnalysisCoordinator(GoodNvidia()).analyze(SAMPLE_PRODUCT, SCORE, profile)
    assert result["generated_by"] == "nvidia_nim"
    assert result["personal_suitability"]["verdict"] == "unsuitable"
    assert any("deterministic" in note.lower() for note in result["notes"])
    assert any("milk" in note.lower() for note in result["personal_suitability"]["allergy_notes"])


def test_ai_response_missing_new_sections_gets_safe_defaults():
    class OldShapeNvidia(GoodNvidia):
        def chat_json(self, system_prompt, user_prompt):
            return {
                "nutrition_analysis": {"summary": "Sweet."},
                "recommendation": {"overall": "Occasional."},
                "confidence": "medium",
            }

    result = AnalysisCoordinator(OldShapeNvidia()).analyze(SAMPLE_PRODUCT, SCORE, None)
    assert result["generated_by"] == "nvidia_nim"
    assert result["critical_review"]["limitations"]
    assert result["council_summary"]["bottom_line"] == "Occasional."
    assert result["council_summary"]["headline"].startswith("Nutrition score 45/100")


def test_coordinator_rejects_invalid_ai_values():
    class BadNvidia(GoodNvidia):
        def chat_json(self, system_prompt, user_prompt):
            return {
                "nutrition_analysis": {"summary": "x"},
                "ingredient_analysis": {"processing_level": "radioactive"},
                "personal_suitability": {"verdict": "definitely safe"},
                "recommendation": {"overall": "y", "advantages": "not-a-list"},
                "confidence": "certain",
            }

    result = AnalysisCoordinator(BadNvidia()).analyze(SAMPLE_PRODUCT, SCORE, None)
    assert result["ingredient_analysis"]["processing_level"] == "unknown"
    assert result["personal_suitability"]["verdict"] == "insufficient_data"
    assert result["recommendation"]["advantages"] == []
    assert result["confidence"] == "high"  # falls back to the score's confidence


def test_ai_disabled_without_api_key(client, auth):
    config = client.get("/api/config").get_json()
    assert config["ai_enabled"] is False
    assert config["ai_model"] == "nvidia/nemotron-3-ultra-550b-a55b"
    assert "api_key" not in str(config).lower()
