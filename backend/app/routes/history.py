"""Scan history. Every query is scoped to the authenticated user."""
from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request

from ..scoring.guidance import guidance_for_response
from ..utils.decorators import require_auth
from ..utils.errors import ApiError, NotFoundError
from ..utils.scans import normalise_scan

history_bp = Blueprint("history", __name__, url_prefix="/api/history")

SUMMARY_FIELDS = (
    "id",
    "created_at",
    "barcode",
    "product_name",
    "brand",
    "image_url",
    "score",
    "score_category",
    "completeness_pct",
    "generated_by",
    "is_sample_data",
    "scored",
)


@history_bp.get("")
@require_auth
def list_history():
    try:
        limit = int(request.args.get("limit", 25))
        offset = int(request.args.get("offset", 0))
    except (TypeError, ValueError):
        raise ApiError("'limit' and 'offset' must be numbers.", code="validation_error")
    limit = max(1, min(limit, 100))
    offset = max(0, offset)

    repo = current_app.extensions["nutriscan"]["repo"]
    # Fetch one extra row so has_more is accurate instead of "a full page".
    scans = repo.list_scans(g.user.id, limit=limit + 1, offset=offset)
    has_more = len(scans) > limit
    scans = scans[:limit]
    items = []
    for scan in scans:
        normalised = normalise_scan(scan)
        items.append({field: normalised.get(field) for field in SUMMARY_FIELDS})
    return jsonify(
        {
            "items": items,
            "count": len(items),
            "limit": limit,
            "offset": offset,
            "has_more": has_more,
            "is_sample_data": bool(g.user.is_demo),
        }
    )


@history_bp.get("/<scan_id>")
@require_auth
def get_history_item(scan_id: str):
    repo = current_app.extensions["nutriscan"]["repo"]
    scan = repo.get_scan(g.user.id, scan_id)
    if scan is None:
        raise NotFoundError("Scan not found.", code="scan_not_found")
    return jsonify({"scan": normalise_scan(scan), "guidance": guidance_for_response()})


@history_bp.delete("/<scan_id>")
@require_auth
def delete_history_item(scan_id: str):
    repo = current_app.extensions["nutriscan"]["repo"]
    scan = repo.get_scan(g.user.id, scan_id)
    if scan is None:
        raise NotFoundError("Scan not found.", code="scan_not_found")
    if not repo.delete_scan(g.user.id, scan_id):
        raise NotFoundError("Scan not found.", code="scan_not_found")
    return jsonify({"deleted": True, "id": scan_id})


@history_bp.delete("")
@require_auth
def clear_history():
    repo = current_app.extensions["nutriscan"]["repo"]
    deleted = repo.delete_all_scans(g.user.id)
    return jsonify({"deleted": True, "count": deleted})
