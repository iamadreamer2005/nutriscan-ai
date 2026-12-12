"""Scan history, user isolation and deletion tests."""
from __future__ import annotations

from tests.conftest import USER_ID


def test_unscored_scan_is_null_not_zero(client, auth, app):
    repo = app.extensions["nutriscan"]["repo"]
    created = repo.create_scan(
        USER_ID,
        {
            "product_name": "Mystery product",
            "score": 0,
            "score_category": "Insufficient data",
            "score_snapshot": {"scored": False, "score": 0},
        },
    )

    listing = client.get("/api/history", headers=auth).get_json()
    item = next(entry for entry in listing["items"] if entry["id"] == created["id"])
    assert item["scored"] is False
    assert item["score"] is None

    detail = client.get(f"/api/history/{created['id']}", headers=auth).get_json()["scan"]
    assert detail["scored"] is False
    assert detail["score"] is None


def _create_scan(client, headers):
    response = client.post("/api/analyze", headers=headers, json={"barcode": "8901234567890"})
    assert response.status_code == 200
    return response.get_json()["scan_id"]


def test_history_requires_auth(client):
    assert client.get("/api/history").status_code == 401


def test_history_lists_own_scans(client, auth):
    _create_scan(client, auth)
    _create_scan(client, auth)
    body = client.get("/api/history", headers=auth).get_json()
    assert body["count"] == 2
    assert body["items"][0]["score"] is not None


def test_users_cannot_see_each_others_scans(client, auth, other_auth):
    scan_id = _create_scan(client, auth)
    other_history = client.get("/api/history", headers=other_auth).get_json()
    assert other_history["count"] == 0

    response = client.get(f"/api/history/{scan_id}", headers=other_auth)
    assert response.status_code == 404


def test_users_cannot_delete_each_others_scans(client, auth, other_auth):
    scan_id = _create_scan(client, auth)
    response = client.delete(f"/api/history/{scan_id}", headers=other_auth)
    assert response.status_code == 404
    assert client.get("/api/history", headers=auth).get_json()["count"] == 1


def test_delete_individual_scan(client, auth):
    scan_id = _create_scan(client, auth)
    response = client.delete(f"/api/history/{scan_id}", headers=auth)
    assert response.status_code == 200
    assert response.get_json()["deleted"] is True
    assert client.get("/api/history", headers=auth).get_json()["count"] == 0

    again = client.delete(f"/api/history/{scan_id}", headers=auth)
    assert again.status_code == 404


def test_clear_history_only_affects_current_user(client, auth, other_auth):
    _create_scan(client, auth)
    _create_scan(client, auth)
    _create_scan(client, other_auth)

    response = client.delete("/api/history", headers=auth)
    assert response.status_code == 200
    assert response.get_json()["count"] == 2

    assert client.get("/api/history", headers=auth).get_json()["count"] == 0
    assert client.get("/api/history", headers=other_auth).get_json()["count"] == 1


def test_history_pagination_validation(client, auth):
    assert client.get("/api/history?limit=abc", headers=auth).status_code == 400
    assert client.get("/api/history?offset=-5", headers=auth).status_code == 200


def test_unknown_history_item_returns_404(client, auth):
    assert client.get("/api/history/not-a-scan", headers=auth).status_code == 404
