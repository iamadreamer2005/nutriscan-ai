"""Side-by-side comparison of two saved assessments."""
from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request

from ..utils.decorators import require_auth
from ..utils.errors import ApiError, NotFoundError
from ..utils.scans import normalise_scan
from ..utils.validation import require_json

compare_bp = Blueprint("compare", __name__, url_prefix="/api")

# metric key, label, unit, higher_is_better
METRICS = [
    ("score", "Nutrition score", "/100", True),
    ("completeness_pct", "Data completeness", "%", True),
    ("energy_kcal", "Energy", "kcal", False),
    ("sugars_g", "Sugars", "g", False),
    ("saturated_fat_g", "Saturated fat", "g", False),
    ("sodium_mg", "Sodium", "mg", False),
    ("fiber_g", "Dietary fibre", "g", True),
    ("protein_g", "Protein", "g", True),
]


def _summary(scan: dict) -> dict:
    normalised = normalise_scan(scan)
    product = scan.get("product_snapshot") or {}
    score = scan.get("score_snapshot") or {}
    nutrition = product.get("nutrition") or {}
    return {
        "id": scan.get("id"),
        "product_name": scan.get("product_name"),
        "brand": scan.get("brand"),
        "image_url": scan.get("image_url"),
        "created_at": scan.get("created_at"),
        "barcode": scan.get("barcode"),
        "score": normalised.get("score"),
        "scored": normalised.get("scored"),
        "score_category": scan.get("score_category"),
        "completeness_pct": scan.get("completeness_pct"),
        "generated_by": scan.get("generated_by"),
        "is_sample_data": bool(scan.get("is_sample_data")),
        "nutrition_per": product.get("nutrition_per", "100g"),
        "nutrition": nutrition,
        "score_snapshot": score,
        "product": {
            "name": product.get("name"),
            "brand": product.get("brand"),
            "image_url": product.get("image_url"),
            "ingredients_text": product.get("ingredients_text"),
            "allergens": product.get("allergens") or [],
            "ingredients_available": bool(product.get("ingredients_text")),
        },
    }


@compare_bp.post("/compare")
@require_auth
def compare():
    payload = require_json(request.get_json(silent=True))
    ids = payload.get("ids")
    if not isinstance(ids, list) or len(ids) != 2:
        raise ApiError("Provide exactly two scan ids in 'ids'.", code="validation_error")
    if not all(isinstance(item, str) and item.strip() for item in ids):
        raise ApiError("Each scan id must be a non-empty string.", code="validation_error")
    if ids[0] == ids[1]:
        raise ApiError("Choose two different assessments to compare.", code="validation_error")

    repo = current_app.extensions["nutriscan"]["repo"]
    scans = [repo.get_scan(g.user.id, scan_id) for scan_id in ids]
    if any(scan is None for scan in scans):
        raise NotFoundError("One of the selected assessments was not found.", code="scan_not_found")

    summaries = [_summary(scan) for scan in scans]

    rows = []
    for key, label, unit, higher_is_better in METRICS:
        values = []
        for scan, summary in zip(scans, summaries):
            if key == "score":
                value = summary.get("score")
            elif key == "completeness_pct":
                value = summary.get("completeness_pct")
            else:
                value = (summary.get("nutrition") or {}).get(key)
            values.append(value if isinstance(value, (int, float)) else None)

        better = None
        available = [(index, value) for index, value in enumerate(values) if value is not None]
        if len(available) == 2 and values[0] != values[1]:
            best = max(available, key=lambda pair: pair[1]) if higher_is_better else min(
                available, key=lambda pair: pair[1]
            )
            better = best[0]

        rows.append(
            {
                "key": key,
                "label": label,
                "unit": unit,
                "higher_is_better": higher_is_better,
                "values": values,
                "better_index": better,
            }
        )

    return jsonify({"items": summaries, "rows": rows})
