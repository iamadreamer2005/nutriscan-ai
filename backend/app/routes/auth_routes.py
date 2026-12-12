"""Session helper endpoints."""
from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify

from ..services.auth import create_demo_token
from ..utils.decorators import require_auth
from ..utils.errors import ForbiddenError

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.get("/session")
@require_auth
def session():
    return jsonify(
        {
            "user": {
                "id": g.user.id,
                "email": g.user.email,
                "name": g.user.name,
                "avatar_url": g.user.avatar_url,
                "is_demo": g.user.is_demo,
            }
        }
    )


@auth_bp.post("/demo")
def demo_login():
    """Issue a short-lived token for the sample account.

    Disabled unless ALLOW_DEMO_MODE=true. Records created here are returned
    with ``is_sample_data: true`` so the UI can label them.
    """
    config = current_app.config
    if not config.get("ALLOW_DEMO_MODE"):
        raise ForbiddenError("Demo mode is not enabled on this server.")
    token = create_demo_token(config["DEMO_JWT_SECRET"])
    return jsonify(
        {
            "token": token,
            "token_type": "Bearer",
            "expires_in": 12 * 3600,
            "is_sample_data": True,
            "notice": "Demo mode: this account and its history contain sample data only.",
        }
    )
