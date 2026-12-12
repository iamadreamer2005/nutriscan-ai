"""Helpers for presenting saved scans honestly.

The scoring engine sets ``score=0`` and ``scored=False`` when too many negative
nutrients are missing. Zero is a real score, so the API must expose those as
different states instead of letting clients treat "unscored" as "worst".
"""
from __future__ import annotations

from typing import Any


def scan_is_scored(scan: dict[str, Any] | None) -> bool:
    if not scan:
        return False
    snapshot = scan.get("score_snapshot")
    if isinstance(snapshot, dict) and "scored" in snapshot:
        return bool(snapshot.get("scored"))
    category = str(scan.get("score_category") or "").strip().lower()
    if category in {"insufficient data", "unscored"}:
        return False
    return isinstance(scan.get("score"), (int, float))


def normalise_scan(scan: dict[str, Any]) -> dict[str, Any]:
    """Return a copy with an explicit ``scored`` flag and null score if unscored."""
    result = dict(scan)
    scored = scan_is_scored(scan)
    result["scored"] = scored
    if not scored:
        result["score"] = None
    return result
