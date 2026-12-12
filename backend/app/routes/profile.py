"""User profile endpoints. Identity always comes from the verified JWT."""
from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request

from ..utils.decorators import require_auth
from ..utils.errors import ApiError
from ..utils.validation import (
    ALLOWED_ACTIVITY_LEVELS,
    ALLOWED_AGE_GROUPS,
    ALLOWED_DIETARY_PREFERENCES,
    ALLOWED_GOALS,
    clean_age,
    clean_boolean,
    clean_number,
    clean_string_list,
    clean_text,
    reject_unknown_keys,
    require_json,
)

profile_bp = Blueprint("profile", __name__, url_prefix="/api")

PROFILE_FIELDS = {
    "name",
    "age",
    "age_group",
    "height_cm",
    "dietary_preference",
    "allergies",
    "activity_level",
    "nutrition_goals",
    "health_conditions",
    "health_data_consent",
}


@profile_bp.get("/profile")
@require_auth
def get_profile():
    repo = current_app.extensions["nutriscan"]["repo"]
    profile = repo.get_profile(g.user.id)
    if profile is None:
        return jsonify(
            {
                "profile": {
                    "user_id": g.user.id,
                    "email": g.user.email,
                    "name": g.user.name,
                    "age": None,
                    "age_group": None,
                    "height_cm": None,
                    "dietary_preference": None,
                    "allergies": [],
                    "activity_level": None,
                    "nutrition_goals": [],
                    "health_conditions": [],
                    "health_data_consent": False,
                },
                "exists": False,
            }
        )
    if not profile.get("health_data_consent"):
        profile["health_conditions"] = []
    return jsonify({"profile": profile, "exists": True})


@profile_bp.put("/profile")
@require_auth
def update_profile():
    from flask import request as flask_request

    data = require_json(flask_request.get_json(silent=True))
    reject_unknown_keys(data, PROFILE_FIELDS)

    update: dict = {}
    if "name" in data:
        name = clean_text(data["name"], field="name", max_length=80, required=True)
        update["name"] = name
    if "age" in data:
        update["age"] = clean_age(data["age"])
    if "age_group" in data:
        age_group = clean_text(data["age_group"], field="age_group", max_length=30)
        if age_group is not None:
            age_group = age_group.lower()
            if age_group not in ALLOWED_AGE_GROUPS:
                raise ApiError("Unsupported age group.", code="validation_error")
        update["age_group"] = age_group
    if "height_cm" in data:
        update["height_cm"] = clean_number(
            data["height_cm"], field="height_cm", minimum=50, maximum=250
        )
    if "dietary_preference" in data:
        preference = clean_text(
            data["dietary_preference"], field="dietary_preference", max_length=30
        )
        if preference is not None:
            preference = preference.lower()
            if preference not in ALLOWED_DIETARY_PREFERENCES:
                raise ApiError("Unsupported dietary preference.", code="validation_error")
        update["dietary_preference"] = preference
    if "allergies" in data:
        update["allergies"] = clean_string_list(
            data["allergies"], field="allergies", max_items=20
        )
    if "activity_level" in data:
        activity = clean_text(data["activity_level"], field="activity_level", max_length=20)
        if activity is not None:
            activity = activity.lower()
            if activity not in ALLOWED_ACTIVITY_LEVELS:
                raise ApiError("Unsupported activity level.", code="validation_error")
        update["activity_level"] = activity
    if "nutrition_goals" in data:
        update["nutrition_goals"] = clean_string_list(
            data["nutrition_goals"], field="nutrition_goals", allowed=ALLOWED_GOALS
        )

    repo = current_app.extensions["nutriscan"]["repo"]

    # Partial updates must be genuinely partial. Older clients send the whole
    # profile on every save, but API clients may send only one field; in that
    # case consent and already-consented conditions must survive untouched.
    existing = repo.get_profile(g.user.id) or {}
    if "health_data_consent" in data:
        consent = clean_boolean(data["health_data_consent"])
    else:
        consent = bool(existing.get("health_data_consent", False))

    if "health_conditions" in data:
        conditions = clean_string_list(
            data["health_conditions"], field="health_conditions", max_items=10
        )
    elif consent:
        # Consent is carried over, so keep the conditions it covers.
        conditions = list(existing.get("health_conditions") or [])
    else:
        # Consent was explicitly revoked (or was never granted): wipe them.
        conditions = []

    if conditions and not consent:
        raise ApiError(
            "Health conditions require explicit consent. Set health_data_consent to true or omit them.",
            code="consent_required",
        )
    if "health_data_consent" in data or "health_conditions" in data:
        update["health_data_consent"] = consent
        update["health_conditions"] = conditions if consent else []

    if not update:
        return jsonify({"error": {"code": "validation_error", "message": "No profile fields supplied."}}), 400

    saved = repo.upsert_profile(
        g.user.id, update, email=g.user.email, name=g.user.name or data.get("name")
    )
    if not saved.get("health_data_consent"):
        saved["health_conditions"] = []
    return jsonify({"profile": saved, "exists": True})
