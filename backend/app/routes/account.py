"""Account deletion.

Removes the user's profile and scan history. When a Supabase service-role key
is configured, the Supabase Auth user is removed too, which completes the
"delete my account" promise. Without the service key the auth record must be
deleted from the Supabase dashboard; the response says so explicitly.
"""
from __future__ import annotations

import logging

import requests
from flask import Blueprint, current_app, g, jsonify

from ..services.repository import SupabaseRepository
from ..utils.decorators import require_auth

logger = logging.getLogger(__name__)
account_bp = Blueprint("account", __name__, url_prefix="/api")


@account_bp.delete("/account")
@require_auth
def delete_account():
    services = current_app.extensions["nutriscan"]
    repo = services["repo"]

    repo.delete_profile(g.user.id)

    auth_deleted = False
    note = None
    if isinstance(repo, SupabaseRepository) and current_app.config.get("SUPABASE_SERVICE_ROLE_KEY"):
        url = f"{current_app.config['SUPABASE_URL']}/auth/v1/admin/users/{g.user.id}"
        headers = {
            "apikey": current_app.config["SUPABASE_SERVICE_ROLE_KEY"],
            "Authorization": f"Bearer {current_app.config['SUPABASE_SERVICE_ROLE_KEY']}",
        }
        try:
            response = requests.delete(url, headers=headers, timeout=10)
            auth_deleted = response.status_code in (200, 204, 404)
        except requests.RequestException:
            logger.warning("Could not delete Supabase auth user for %s", g.user.id)
        if not auth_deleted:
            note = (
                "Your profile and scans were deleted. The sign-in record could not be removed "
                "automatically; contact support or remove it from the Supabase dashboard."
            )
    elif g.user.is_demo:
        note = "Demo account: local demo data was cleared."
    else:
        note = (
            "Your profile and scans were deleted. Sign-in records are managed by Supabase Auth; "
            "an administrator must remove the auth user if required."
        )

    return jsonify(
        {"deleted": True, "auth_user_deleted": auth_deleted, "note": note}
    )
