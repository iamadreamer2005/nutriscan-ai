"""Product lookup, search and manual-entry tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.utils.errors import UpstreamError
from tests.conftest import SAMPLE_PRODUCT, FakeOffClient, FakeUsdaClient
from tests.test_usda_fdc import SAMPLE_USDA_FOOD
from app.services.usda_fdc import normalize_usda_food


def test_lookup_requires_auth(client):
    assert client.get("/api/products/lookup?barcode=8901234567890").status_code == 401


def test_lookup_returns_product_and_caches_it(client, auth, app):
    response = client.get("/api/products/lookup?barcode=8901234567890", headers=auth)
    assert response.status_code == 200
    body = response.get_json()
    assert body["product"]["name"] == "Test Oat Biscuits"
    assert body["source"] == "open_food_facts"

    second = client.get("/api/products/lookup?barcode=8901234567890", headers=auth)
    assert second.get_json()["source"] == "cache"
    # The internal freshness marker must never leak to the browser.
    assert "cached_at" not in second.get_json()["product"]
    assert len(app.extensions["nutriscan"]["off"].lookups) == 1


def test_stale_cached_product_is_refreshed(client, auth, app):
    repo = app.extensions["nutriscan"]["repo"]
    stale_at = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
    repo.cache_product("8901234567890", {"name": "Old Cached Product"})
    # Force the row to look old without waiting for the TTL.
    repo._products["8901234567890"]["cached_at"] = stale_at

    response = client.get("/api/products/lookup?barcode=8901234567890", headers=auth)
    assert response.status_code == 200
    body = response.get_json()
    assert body["source"] == "open_food_facts"
    assert body["product"]["name"] == "Test Oat Biscuits"
    assert len(app.extensions["nutriscan"]["off"].lookups) == 1


def test_lookup_rejects_invalid_barcode(client, auth):
    response = client.get("/api/products/lookup?barcode=abc", headers=auth)
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "validation_error"


def test_lookup_not_found(client, auth, app):
    app.extensions["nutriscan"]["off"] = FakeOffClient(product=None)
    response = client.get("/api/products/lookup?barcode=0000000000000", headers=auth)
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "product_not_found"


def test_lookup_upstream_failure(client, auth, app):
    app.extensions["nutriscan"]["off"] = FakeOffClient(
        raise_error=UpstreamError("Product database down.", code="off_unavailable")
    )
    response = client.get("/api/products/lookup?barcode=8901234567890", headers=auth)
    assert response.status_code == 502
    assert response.get_json()["error"]["code"] == "off_unavailable"


def test_search_requires_two_characters(client, auth):
    assert client.get("/api/products/search?q=a", headers=auth).status_code == 400
    response = client.get("/api/products/search?q=oats", headers=auth)
    assert response.status_code == 200
    assert response.get_json()["count"] == 1


def test_search_empty_results(client, auth, app):
    app.extensions["nutriscan"]["off"] = FakeOffClient(product=None)
    response = client.get("/api/products/search?q=nothing", headers=auth)
    assert response.status_code == 200
    assert response.get_json()["results"] == []


def test_lookup_enriches_sparse_off_product_from_usda(client, auth, app):
    sparse = {**SAMPLE_PRODUCT, "nutrition": {"energy_kcal": 390}}
    app.extensions["nutriscan"]["off"] = FakeOffClient(product=sparse)
    usda = FakeUsdaClient(product=normalize_usda_food(SAMPLE_USDA_FOOD))
    app.extensions["nutriscan"]["usda"] = usda

    response = client.get("/api/products/lookup?barcode=094395000172", headers=auth)
    assert response.status_code == 200
    body = response.get_json()
    assert body["source"] == "open_food_facts+usda_fdc"
    assert body["product"]["name"] == SAMPLE_PRODUCT["name"]
    assert body["product"]["nutrition"]["protein_g"] == 21.4
    assert usda.lookups == ["094395000172"]


def test_lookup_falls_back_to_usda_when_off_has_no_record(client, auth, app):
    app.extensions["nutriscan"]["off"] = FakeOffClient(product=None)
    app.extensions["nutriscan"]["usda"] = FakeUsdaClient(
        product=normalize_usda_food(SAMPLE_USDA_FOOD)
    )
    response = client.get("/api/products/lookup?barcode=094395000172", headers=auth)
    assert response.status_code == 200
    body = response.get_json()
    assert body["source"] == "usda_fdc"
    assert body["product"]["name"] == "CHEDDAR CHEESE"


def test_search_falls_back_to_usda_when_off_returns_no_results(client, auth, app):
    app.extensions["nutriscan"]["off"] = FakeOffClient(product=None)
    usda = FakeUsdaClient(product=normalize_usda_food(SAMPLE_USDA_FOOD))
    app.extensions["nutriscan"]["usda"] = usda
    response = client.get("/api/products/search?q=cheddar", headers=auth)
    assert response.status_code == 200
    assert response.get_json()["count"] == 1
    assert usda.searches == ["cheddar"]


def test_manual_product_requires_at_least_one_nutrition_value(client, auth):
    response = client.post("/api/products/manual", headers=auth, json={"name": "Home dal"})
    assert response.status_code == 400
    assert "nutrition" in response.get_json()["error"]["message"].lower()


def test_manual_product_accepts_valid_values(client, auth):
    payload = {
        "name": "Home-made dal",
        "brand": "Home",
        "nutrition": {"energy_kcal": 116, "protein_g": 9, "sugars_g": 1.2, "sodium_mg": 240},
        "ingredients_text": "Toor dal, turmeric, salt",
        "allergens": [],
    }
    response = client.post("/api/products/manual", headers=auth, json=payload)
    assert response.status_code == 201
    product = response.get_json()["product"]
    assert product["nutrition"]["protein_g"] == 9
    assert product["nutrition_source"].startswith("Manual entry")
    assert product["data_quality_issues"]


def test_manual_product_rejects_unknown_nutrition_field(client, auth):
    response = client.post(
        "/api/products/manual",
        headers=auth,
        json={"name": "X", "nutrition": {"magic_health_g": 5}},
    )
    assert response.status_code == 400


def test_manual_product_rejects_out_of_range_value(client, auth):
    response = client.post(
        "/api/products/manual",
        headers=auth,
        json={"name": "X", "nutrition": {"sugars_g": 250}},
    )
    assert response.status_code == 400


def test_manual_product_rejects_unknown_top_level_field(client, auth):
    response = client.post(
        "/api/products/manual",
        headers=auth,
        json={"name": "X", "nutrition": {"sugars_g": 1}, "score": 100},
    )
    assert response.status_code == 400


def test_missing_product_payload_is_not_invented(client, auth, app):
    """The API must not fabricate nutrition data when OFF has nothing."""
    app.extensions["nutriscan"]["off"] = FakeOffClient(product=None)
    response = client.post("/api/analyze", headers=auth, json={"barcode": "1234567890123"})
    assert response.status_code == 404
    assert SAMPLE_PRODUCT["barcode"] != "1234567890123"
