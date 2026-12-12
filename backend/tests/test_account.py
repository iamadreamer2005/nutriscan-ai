"""Account deletion tests."""
from __future__ import annotations


def test_account_deletion_requires_auth(client):
    assert client.delete("/api/account").status_code == 401


def test_account_deletion_removes_profile_and_scans(client, auth):
    client.put("/api/profile", headers=auth, json={"name": "Asha"})
    client.post("/api/analyze", headers=auth, json={"barcode": "8901234567890"})

    response = client.delete("/api/account", headers=auth)
    assert response.status_code == 200
    body = response.get_json()
    assert body["deleted"] is True
    assert body["note"]

    assert client.get("/api/history", headers=auth).get_json()["count"] == 0
    assert client.get("/api/profile", headers=auth).get_json()["exists"] is False


def test_account_deletion_does_not_touch_other_users(client, auth, other_auth):
    client.post("/api/analyze", headers=other_auth, json={"barcode": "8901234567890"})
    client.delete("/api/account", headers=auth)
    assert client.get("/api/history", headers=other_auth).get_json()["count"] == 1
