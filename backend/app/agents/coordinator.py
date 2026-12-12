"""Central AI coordinator.

Runs the five reviewer roles with a single NVIDIA NIM request and validates the
response into a fixed contract. Any failure (missing key, timeout, bad JSON,
invalid shape) falls back to the deterministic rule-based analysis and the
result is clearly labelled.

Safety invariant: a deterministic allergen/ingredient conflict can never be
downgraded by the model. If rules say "unsuitable", the final verdict stays
"unsuitable" even if the AI disagrees.
"""
from __future__ import annotations

import logging
from typing import Any

from ..scoring.guidance import DISCLAIMER
from ..services.nvidia_client import NvidiaClient, NvidiaUnavailable
from .prompts import REVIEWER_ROLES, SYSTEM_PROMPT, build_user_prompt
from .rule_based import build_rule_based_analysis

logger = logging.getLogger(__name__)

VERDICTS = {"suitable", "caution", "unsuitable", "insufficient_data"}
PROCESSING = {"minimally processed", "processed", "ultra-processed", "unknown"}
CONFIDENCE = {"high", "medium", "low"}


def _clean_str(value: Any, *, max_len: int = 1200) -> str:
    if not isinstance(value, str):
        return ""
    value = " ".join(value.split())
    return value[:max_len]


def _clean_list(value: Any, *, max_items: int = 8, max_len: int = 400) -> list[str]:
    if not isinstance(value, list):
        return []
    cleaned: list[str] = []
    for item in value[:max_items]:
        if isinstance(item, str):
            text = " ".join(item.split())[:max_len]
            if text:
                cleaned.append(text)
        elif isinstance(item, (int, float)):
            cleaned.append(str(item))
    return cleaned


def _section(raw: Any) -> dict:
    return raw if isinstance(raw, dict) else {}


class AnalysisCoordinator:
    def __init__(self, nvidia_client: NvidiaClient | None):
        self.nvidia = nvidia_client

    def analyze(self, product: dict, score: dict, profile: dict | None) -> dict:
        fallback = build_rule_based_analysis(product, score, profile)
        if not self.nvidia or not self.nvidia.enabled:
            return fallback

        prompt = build_user_prompt(
            product,
            score,
            profile,
            rule_based_hints={
                "detected_allergens": product.get("allergens", []),
                "profile_allergies": (profile or {}).get("allergies", []),
                "data_quality_issues": product.get("data_quality_issues", []),
                "deterministic_allergy_conflict": fallback["personal_suitability"]["verdict"]
                == "unsuitable",
                "deterministic_diet_conflict": bool(
                    fallback["personal_suitability"]["allergy_notes"]
                ),
            },
        )
        try:
            raw = self.nvidia.chat_json(SYSTEM_PROMPT, prompt)
            return self._validate(raw, score, fallback)
        except NvidiaUnavailable as exc:
            logger.info("Falling back to rule-based analysis: %s", exc)
            fallback["notes"] = fallback.get("notes", []) + [
                "The AI service could not be reached, so this result was produced by NutriScan's rule engine."
            ]
            return fallback
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("Unexpected AI failure (%s); using rule-based analysis.", type(exc).__name__)
            return fallback

    def _validate(self, raw: dict, score: dict, fallback: dict | None = None) -> dict:
        nutrition = _section(raw.get("nutrition_analysis"))
        ingredient = _section(raw.get("ingredient_analysis"))
        suitability = _section(raw.get("personal_suitability"))
        recommendation = _section(raw.get("recommendation"))
        critical = _section(raw.get("critical_review"))
        council = _section(raw.get("council_summary"))

        verdict = str(suitability.get("verdict", "")).strip().lower()
        if verdict not in VERDICTS:
            verdict = "insufficient_data"
        processing = str(ingredient.get("processing_level", "")).strip().lower()
        if processing not in PROCESSING:
            processing = "unknown"
        confidence = str(raw.get("confidence", "")).strip().lower()
        if confidence not in CONFIDENCE:
            confidence = score.get("confidence", "low")

        notes: list[str] = []
        allergy_notes = _clean_list(suitability.get("allergy_notes"))

        # Deterministic conflicts always win over the model's opinion.
        if fallback and fallback.get("personal_suitability", {}).get("verdict") == "unsuitable":
            if verdict != "unsuitable":
                notes.append(
                    "A deterministic allergen/ingredient check found a conflict, so the suitability "
                    "verdict was kept as unsuitable regardless of the AI wording."
                )
            verdict = "unsuitable"
            for note in fallback["personal_suitability"].get("allergy_notes", [])[:3]:
                if note not in allergy_notes:
                    allergy_notes.insert(0, note)

        missing_fields = score.get("missing_fields") or []
        limitations = _clean_list(critical.get("limitations"))
        if not limitations:
            limitations = [
                "The analysis is limited to the nutrition and ingredient values supplied by the data source.",
            ]
        if missing_fields:
            limitations.append(
                "Some nutrition fields were unavailable and were not estimated: "
                + ", ".join(str(field) for field in missing_fields)
                + "."
            )

        headline = _clean_str(council.get("headline"), max_len=300)
        bottom_line = _clean_str(council.get("bottom_line"), max_len=600)
        overall = _clean_str(recommendation.get("overall"))
        if not headline:
            headline = f"Nutrition score {score.get('score')}/100 ({score.get('category', 'unscored')})."
        if not bottom_line:
            bottom_line = overall or _clean_str(recommendation.get("conclusion"), max_len=600)

        result = {
            "generated_by": "nvidia_nim",
            "model": self.nvidia.model if self.nvidia else None,
            "reviewers": REVIEWER_ROLES,
            "nutrition_analysis": {
                "summary": _clean_str(nutrition.get("summary")),
                "highlights": _clean_list(nutrition.get("highlights")),
                "concerns": _clean_list(nutrition.get("concerns")),
            },
            "ingredient_analysis": {
                "summary": _clean_str(ingredient.get("summary")),
                "processing_level": processing,
                "notable_ingredients": _clean_list(ingredient.get("notable_ingredients")),
                "allergens": _clean_list(ingredient.get("allergens")),
                "concerns": _clean_list(ingredient.get("concerns")),
            },
            "personal_suitability": {
                "verdict": verdict,
                "explanation": _clean_str(suitability.get("explanation")),
                "allergy_notes": allergy_notes,
                "goal_notes": _clean_list(suitability.get("goal_notes")),
            },
            "recommendation": {
                "overall": overall,
                "advantages": _clean_list(recommendation.get("advantages")),
                "disadvantages": _clean_list(recommendation.get("disadvantages")),
                "alternatives": _clean_list(recommendation.get("alternatives"), max_items=5),
                "consumption_guidance": _clean_str(recommendation.get("consumption_guidance")),
                "conclusion": _clean_str(recommendation.get("conclusion")),
            },
            "critical_review": {
                "missing_information": _clean_list(critical.get("missing_information"))
                or [f"Missing nutrition field: {field}." for field in missing_fields[:8]],
                "uncertainties": _clean_list(critical.get("uncertainties")),
                "overclaim_risks": _clean_list(critical.get("overclaim_risks")),
                "limitations": limitations[:8],
            },
            "council_summary": {
                "headline": headline,
                "key_observations": _clean_list(council.get("key_observations")),
                "practical_observations": _clean_list(council.get("practical_observations")),
                "bottom_line": bottom_line,
            },
            "confidence": confidence,
            "disclaimer": DISCLAIMER,
            "notes": notes,
        }

        # If the model produced an empty shell, prefer the deterministic result.
        if not result["nutrition_analysis"]["summary"] and not result["recommendation"]["overall"]:
            logger.warning("NVIDIA response was empty after validation; using rule-based fallback.")
            if fallback is not None:
                fallback["notes"] = [
                    "The AI response was incomplete, so the rule engine produced this result."
                ]
                return fallback
            return build_rule_based_analysis({}, score, None)
        return result
