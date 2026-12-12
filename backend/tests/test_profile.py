"""Profile validation, consent and isolation tests."""
from __future__ import annotations

from app.utils.errors import StorageError


def test_storage_failure_returns_503(client, auth, app):
    repo = app.extensions["nutriscan"]["repo"]

    def boom(user_id):
        raise StorageError("Database is temporarily unavailable.")

    repo.get_profile = boom
    response = client.get("/api/profile", headers=auth)
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "storage_unavailable"


def test_profile_defaults_for_new_user(client, auth):
    body = client.get("/api/profile", headers=auth).get_json()
    assert body["exists"] is False
    assert body["profile"]["allergies"] == []
    assert body["profile"]["health_conditions"] == []


def test_update_and_read_profile(client, auth):
    payload = {
        "name": "Asha",
        "age_group": "adult_18_29",
        "dietary_preference": "vegetarian",
        "allergies": ["peanut", "milk"],
        "activity_level": "moderate",
        "nutrition_goals": ["low_sugar", "high_protein"],
        "health_data_consent": False,
    }
    response = client.put("/api/profile", headers=auth, json=payload)
    assert response.status_code == 200
    profile = response.get_json()["profile"]
    assert profile["allergies"] == ["peanut", "milk"]

    read = client.get("/api/profile", headers=auth).get_json()
    assert read["exists"] is True
    assert read["profile"]["dietary_preference"] == "vegetarian"
    assert read["profile"]["nutrition_goals"] == ["low_sugar", "high_protein"]


def test_health_conditions_require_consent(client, auth):
    response = client.put(
        "/api/profile",
        headers=auth,
        json={"health_conditions": ["diabetes"], "health_data_consent": False},
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "consent_required"


def test_partial_update_preserves_consent_and_conditions(client, auth):
    created = client.put(
        "/api/profile",
        headers=auth,
        json={
            "name": "Asha",
            "health_conditions": ["hypertension"],
            "health_data_consent": True,
        },
    ).get_json()["profile"]
    assert created["health_data_consent"] is True

    # Changing an unrelated field must not silently revoke consent or wipe data.
    updated = client.put("/api/profile", headers=auth, json={"allergies": ["peanut"]})
    assert updated.status_code == 200
    profile = updated.get_json()["profile"]
    assert profile["health_data_consent"] is True
    assert profile["health_conditions"] == ["hypertension"]
    assert profile["allergies"] == ["peanut"]


def test_conditions_cannot_be_added_while_revoking_consent(client, auth):
    response = client.put(
        "/api/profile",
        headers=auth,
        json={"health_conditions": ["diabetes"], "health_data_consent": False},
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "consent_required"


def test_health_conditions_stored_only_with_consent(client, auth):
    response = client.put(
        "/api/profile",
        headers=auth,
        json={"health_conditions": ["hypertension"], "health_data_consent": True},
    )
    assert response.status_code == 200
    assert response.get_json()["profile"]["health_conditions"] == ["hypertension"]

    # Revoking consent removes the stored conditions.
    revoked = client.put("/api/profile", headers=auth, json={"health_data_consent": False})
    assert revoked.get_json()["profile"]["health_conditions"] == []


def test_invalid_age_rejected(client, auth):
    assert client.put("/api/profile", headers=auth, json={"age": 300}).status_code == 400
    assert client.put("/api/profile", headers=auth, json={"age": "old"}).status_code == 400


def test_invalid_enums_rejected(client, auth):
    assert (
        client.put("/api/profile", headers=auth, json={"dietary_preference": "carnivore-only"}).status_code
        == 400
    )
    assert client.put("/api/profile", headers=auth, json={"age_group": "wizard"}).status_code == 400
    assert (
        client.put("/api/profile", headers=auth, json={"nutrition_goals": ["become_batman"]}).status_code
        == 400
    )


def test_unknown_profile_field_rejected(client, auth):
    response = client.put("/api/profile", headers=auth, json={"is_admin": True})
    assert response.status_code == 400


def test_profiles_are_isolated(client, auth, other_auth):
    client.put("/api/profile", headers=auth, json={"name": "Asha", "allergies": ["milk"]})
    other = client.get("/api/profile", headers=other_auth).get_json()
    assert other["exists"] is False
    assert other["profile"]["allergies"] == []


def test_profile_requires_auth(client):
    assert client.put("/api/profile", json={"name": "x"}).status_code == 401


def test_profile_influences_suitability(client, auth):
    client.put(
        "/api/profile",
        headers=auth,
        json={"allergies": ["milk"], "dietary_preference": "vegan", "age_group": "adult_18_29"},
    )
    analysis = client.post(
        "/api/analyze", headers=auth, json={"barcode": "8901234567890"}
    ).get_json()
    suitability = analysis["analysis"]["personal_suitability"]
    assert suitability["verdict"] == "unsuitable"
    assert suitability["allergy_notes"]
