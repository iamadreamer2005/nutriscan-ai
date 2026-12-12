"""Tests for the side-by-side comparison endpoint."""
from __future__ import annotations

from tests.conftest import USER_ID

HEALTHY = {
    "energy_kcal": 120,
    "sugars_g": 2,
    "saturated_fat_g": 0.5,
    "sodium_mg": 60,
    "fiber_g": 6,
    "protein_g": 10,
    "fruits_veg_legumes_pct": 90,
}

UNHEALTHY = {
    "energy_kcal": 560,
    "sugars_g": 45,
    "saturated_fat_g": 12,
    "sodium_mg": 1200,
    "fiber_g": 0.5,
    "protein_g": 2,
    "fruits_veg_legumes_pct": 0,
}


def _create_scan(client, headers, name, nutrition):
    response = client.post(
        "/api/analyze",
        headers=headers,
        json={"product": {"name": name, "nutrition": nutrition}},
    )
    assert response.status_code == 200, response.get_json()
    return response.get_json()["scan_id"]


def _rows_by_key(body):
    return {row["key"]: row for row in body["rows"]}


def test_compare_requires_auth(client):
    assert client.post("/api/compare", json={"ids": ["a", "b"]}).status_code == 401


def test_compare_two_saved_scans(client, auth):
    first = _create_scan(client, auth, "Oat biscuits", HEALTHY)
    second = _create_scan(client, auth, "Sugary spread", UNHEALTHY)

    response = client.post("/api/compare", headers=auth, json={"ids": [first, second]})
    assert response.status_code == 200
    body = response.get_json()

    assert len(body["items"]) == 2
    assert {item["product_name"] for item in body["items"]} == {"Oat biscuits", "Sugary spread"}

    rows = _rows_by_key(body)
    assert rows["score"]["better_index"] == 0
    assert rows["completeness_pct"]["values"] == [100.0, 100.0]
    assert rows["sugars_g"]["values"] == [2, 45]
    assert rows["sugars_g"]["better_index"] == 0
    assert rows["sodium_mg"]["better_index"] == 0
    assert rows["fiber_g"]["better_index"] == 0
    assert rows["protein_g"]["better_index"] == 0
    assert rows["energy_kcal"]["better_index"] == 0


def test_compare_marks_missing_values_without_inventing_them(client, auth):
    complete = _create_scan(client, auth, "Complete product", HEALTHY)
    sparse = _create_scan(
        client,
        auth,
        "Sparse product",
        {"energy_kcal": 200, "sugars_g": 5, "saturated_fat_g": 1, "sodium_mg": 100},
    )

    body = client.post(
        "/api/compare", headers=auth, json={"ids": [complete, sparse]}
    ).get_json()
    rows = _rows_by_key(body)

    assert rows["fiber_g"]["values"] == [6, None]
    assert rows["fiber_g"]["better_index"] is None
    assert rows["protein_g"]["values"] == [10, None]
    assert rows["protein_g"]["better_index"] is None


def test_compare_unscored_product_shows_null_score(client, auth, app):
    complete = _create_scan(client, auth, "Complete product", HEALTHY)
    repo = app.extensions["nutriscan"]["repo"]
    unscored = repo.create_scan(
        USER_ID,
        {
            "product_name": "Mystery product",
            "score": 0,
            "score_category": "Insufficient data",
            "completeness_pct": 20.0,
            "score_snapshot": {"scored": False, "score": 0},
            "product_snapshot": {"name": "Mystery product", "nutrition": {}},
        },
    )

    body = client.post(
        "/api/compare", headers=auth, json={"ids": [complete, unscored["id"]]}
    ).get_json()
    items = {item["product_name"]: item for item in body["items"]}
    assert items["Mystery product"]["score"] is None
    assert items["Mystery product"]["scored"] is False
    rows = _rows_by_key(body)
    assert rows["score"]["values"] == [items["Complete product"]["score"], None]
    assert rows["score"]["better_index"] is None


def test_compare_rejects_same_scan_twice(client, auth):
    scan = _create_scan(client, auth, "One product", HEALTHY)
    response = client.post("/api/compare", headers=auth, json={"ids": [scan, scan]})
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "validation_error"


def test_compare_validates_ids_payload(client, auth):
    assert client.post("/api/compare", headers=auth, json={}).status_code == 400
    assert client.post("/api/compare", headers=auth, json={"ids": ["only-one"]}).status_code == 400
    assert (
        client.post("/api/compare", headers=auth, json={"ids": [1, 2]}).status_code == 400
    )


def test_compare_returns_404_for_missing_scan(client, auth):
    scan = _create_scan(client, auth, "One product", HEALTHY)
    response = client.post(
        "/api/compare", headers=auth, json={"ids": [scan, "does-not-exist"]}
    )
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "scan_not_found"


def test_compare_cannot_read_another_users_scan(client, auth, other_auth):
    mine = _create_scan(client, auth, "Mine", HEALTHY)
    theirs = _create_scan(client, other_auth, "Theirs", UNHEALTHY)

    response = client.post("/api/compare", headers=auth, json={"ids": [mine, theirs]})
    assert response.status_code == 404
