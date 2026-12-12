"""Authentication and JWT verification tests."""
from __future__ import annotations

from tests.conftest import USER_ID, make_token


def test_health_is_public(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"


def test_protected_route_requires_token(client):
    response = client.get("/api/profile")
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "unauthorized"


def test_invalid_token_rejected(client):
    response = client.get("/api/profile", headers={"Authorization": "Bearer not-a-real-token"})
    assert response.status_code == 401


def test_token_signed_with_wrong_secret_rejected(client):
    token = make_token(secret="wrong-secret")
    response = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_expired_token_rejected(client):
    token = make_token(expires_in=-10)
    response = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert "expired" in response.get_json()["error"]["message"].lower()


def test_valid_token_identifies_user(client, auth):
    response = client.get("/api/auth/session", headers=auth)
    assert response.status_code == 200
    user = response.get_json()["user"]
    assert user["id"] == USER_ID
    assert user["email"] == "student@example.com"
    assert user["is_demo"] is False


def test_non_authenticated_role_rejected(client):
    for role in ("anon", "service_role", "authenticated_user"):
        token = make_token(role=role)
        response = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401, role
        assert response.get_json()["error"]["code"] == "unauthorized"


def test_anonymous_token_rejected(client):
    token = make_token(is_anonymous=True)
    response = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_malformed_authorization_header_rejected(client):
    response = client.get("/api/profile", headers={"Authorization": "Token abc"})
    assert response.status_code == 401


def test_tampered_payload_rejected(client):
    token = make_token()
    header, payload, signature = token.split(".")
    forged = f"{header}.{payload[:-2]}AA.{signature}"
    response = client.get("/api/profile", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401


def test_demo_login_returns_labelled_sample_token(client):
    response = client.post("/api/auth/demo")
    assert response.status_code == 200
    body = response.get_json()
    assert body["is_sample_data"] is True
    token = body["token"]
    session = client.get("/api/auth/session", headers={"Authorization": f"Bearer {token}"})
    assert session.status_code == 200
    assert session.get_json()["user"]["is_demo"] is True
