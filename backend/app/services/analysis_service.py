"""Composes product data, the scoring engine and the AI coordinator."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from ..agents.coordinator import AnalysisCoordinator
from ..scoring.guidance import guidance_for_response
from ..scoring.nutrition_score import calculate_nutrition_score

logger = logging.getLogger(__name__)


class AnalysisService:
    def __init__(self, coordinator: AnalysisCoordinator):
        self.coordinator = coordinator

    def analyze(self, product: dict, profile: dict | None) -> dict:
        nutrition = product.get("nutrition") or {}
        score = calculate_nutrition_score(nutrition, product.get("categories"))
        ai_result = self.coordinator.analyze(product, score.to_dict(), profile)

        return {
            "product": product,
            "score": score.to_dict(),
            "analysis": ai_result,
            "guidance": guidance_for_response(),
            "analyzed_at": datetime.now(timezone.utc).isoformat(),
        }

    def build_scan_record(self, analysis: dict) -> dict:
        """Payload stored in the scans table (no secrets, only what the user saw)."""
        product = analysis["product"]
        return {
            "barcode": product.get("barcode") or "",
            "product_name": product.get("name") or "Unknown product",
            "brand": product.get("brand"),
            "image_url": product.get("image_url"),
            "score": analysis["score"]["score"],
            "score_category": analysis["score"]["category"],
            "completeness_pct": analysis["score"]["completeness_pct"],
            "generated_by": analysis["analysis"].get("generated_by"),
            "product_snapshot": product,
            "score_snapshot": analysis["score"],
            "analysis_snapshot": analysis["analysis"],
        }
