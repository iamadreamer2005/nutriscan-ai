"""Input validation and normalisation helpers.

The rule throughout the backend: never trust data coming from the browser.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from .errors import ApiError

BARCODE_RE = re.compile(r"^\d{8,14}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

ALLOWED_DIETARY_PREFERENCES = {
    "omnivore",
    "vegetarian",
    "vegan",
    "eggetarian",
    "pescatarian",
    "jain",
    "gluten_free",
    "dairy_free",
    "low_carb",
    "other",
}
ALLOWED_ACTIVITY_LEVELS = {"sedentary", "light", "moderate", "active", "very_active"}
ALLOWED_AGE_GROUPS = {
    "child_under_5",
    "child_5_12",
    "teen_13_17",
    "adult_18_29",
    "adult_30_44",
    "adult_45_59",
    "senior_60_plus",
}
ALLOWED_GOALS = {
    "general_health",
    "weight_loss",
    "weight_gain",
    "muscle_gain",
    "heart_health",
    "diabetes_awareness",
    "better_digestion",
    "high_protein",
    "low_sugar",
    "low_sodium",
}


def require_json(data: Any) -> dict:
    if not isinstance(data, dict):
        raise ApiError("Request body must be a JSON object.", code="invalid_body")
    return data


def clean_text(value: Any, *, field: str, max_length: int = 200, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise ApiError(f"'{field}' is required.", code="validation_error")
        return None
    if not isinstance(value, str):
        raise ApiError(f"'{field}' must be a string.", code="validation_error")
    value = " ".join(value.split())
    if required and not value:
        raise ApiError(f"'{field}' is required.", code="validation_error")
    if len(value) > max_length:
        raise ApiError(
            f"'{field}' must be at most {max_length} characters.", code="validation_error"
        )
    return value or None


def clean_string_list(
    value: Any, *, field: str, allowed: Iterable[str] | None = None, max_items: int = 25
) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ApiError(f"'{field}' must be a list of strings.", code="validation_error")
    if len(value) > max_items:
        raise ApiError(f"'{field}' may contain at most {max_items} items.", code="validation_error")
    allowed_set = set(allowed) if allowed is not None else None
    cleaned: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ApiError(f"'{field}' must contain only strings.", code="validation_error")
        item = " ".join(item.split())
        if not item:
            continue
        if len(item) > 80:
            raise ApiError(f"'{field}' entries must be 80 characters or fewer.", code="validation_error")
        if allowed_set is not None:
            item = item.lower()
            if item not in allowed_set:
                raise ApiError(
                    f"'{field}' contains an unsupported value: {item}.",
                    code="validation_error",
                )
        if item not in cleaned:
            cleaned.append(item)
    return cleaned


def clean_age(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        age = int(value)
    except (TypeError, ValueError):
        raise ApiError("'age' must be a whole number.", code="validation_error")
    if age < 1 or age > 120:
        raise ApiError("'age' must be between 1 and 120.", code="validation_error")
    return age


def clean_number(value: Any, *, field: str, minimum: float = 0, maximum: float = 100000) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ApiError(f"'{field}' must be numeric.", code="validation_error")
    if number != number or number in (float("inf"), float("-inf")):
        raise ApiError(f"'{field}' must be a finite number.", code="validation_error")
    if number < minimum or number > maximum:
        raise ApiError(
            f"'{field}' must be between {minimum} and {maximum}.", code="validation_error"
        )
    return round(number, 4)


def clean_barcode(value: Any) -> str:
    if not isinstance(value, str):
        raise ApiError("'barcode' must be a string.", code="validation_error")
    barcode = value.strip()
    if not BARCODE_RE.match(barcode):
        raise ApiError(
            "Barcode must contain 8 to 14 digits (EAN-8, EAN-13, UPC-A or UPC-E).",
            code="validation_error",
        )
    return barcode


def clean_boolean(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value in (0, 1):
        return bool(value)
    raise ApiError("Expected a boolean value.", code="validation_error")


def reject_unknown_keys(data: dict, allowed: Iterable[str]) -> None:
    unknown = set(data.keys()) - set(allowed)
    if unknown:
        raise ApiError(
            "Unknown field(s): " + ", ".join(sorted(unknown)), code="validation_error"
        )


def parse_bool_env(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}
