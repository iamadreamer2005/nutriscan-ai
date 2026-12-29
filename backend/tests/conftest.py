"""Shared pytest fixtures. No network calls are made by the test suite."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app import create_app
from app.config import TestConfig

USER_ID = "11111111-1111-1111-1111-111111111111"
OTHER_USER_ID = "22222222-2222-2222-2222-222222222222"


def make_token(
    user_id: str = USER_ID,
    secret: str = "test-supabase-secret-at-least-32-bytes",
    expires_in: int = 3600,
    role: str = "authenticated",
    is_anonymous: bool = False,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "aud": "authenticated",
        "role": role,
        "is_anonymous": is_anonymous,
        "email": "student@example.com",
        "exp": int((now + timedelta(seconds=expires_in)).timestamp()),
        "iat": int(now.timestamp()),
        "user_metadata": {"full_name": "Test Student"},
    }
    return jwt.encode(payload, secret, algorithm="HS256")


SAMPLE_PRODUCT = {
    "barcode": "8901234567890",
    "name": "Test Oat Biscuits",
    "brand": "Test Brand",
    "image_url": None,
    "quantity": "150 g",
    "serving_size": "30 g",
    "categories": ["en:snacks", "en:biscuits"],
    "ingredients_text": "Whole grain oats, wheat flour, sugar, palm oil, salt, milk solids",
    "allergens": ["gluten", "milk"],
    "additives": ["e322"],
    "nutrition": {
        "energy_kcal": 470.0,
        "fat_g": 20.0,
        "saturated_fat_g": 8.0,
        "carbohydrates_g": 62.0,
        "sugars_g": 22.0,
        "protein_g": 7.0,
        "fiber_g": 5.0,
        "sodium_mg": 480.0,
        "fruits_veg_legumes_pct": 10.0,
    },
    "nutrition_per": "100g",
    "nova_group": 4,
    "nutriscore_grade": "d",
    "data_quality_issues": [],
    "nutrition_source": "Open Food Facts",
    "energy_source": "energy-kcal_100g",
}


_DEFAULT = object()


class FakeOffClient:
    def __init__(self, product=_DEFAULT, raise_error: Exception | None = None):
        self.product = SAMPLE_PRODUCT if product is _DEFAULT else product
        self.raise_error = raise_error
        self.lookups: list[str] = []
        self.searches: list[str] = []

    def lookup(self, barcode: str):
        self.lookups.append(barcode)
        if self.raise_error:
            raise self.raise_error
        return self.product

    def search(self, query: str, limit: int = 10):
        self.searches.append(query)
        if self.raise_error:
            raise self.raise_error
        return [self.product] if self.product else []


class FakeUsdaClient:
    enabled = True

    def __init__(self, product=None):
        self.product = product
        self.lookups: list[str] = []
        self.searches: list[str] = []

    def lookup_barcode(self, barcode: str):
        self.lookups.append(barcode)
        return self.product

    def search(self, query: str, limit: int = 10):
        self.searches.append(query)
        return [self.product] if self.product else []


@pytest.fixture()
def app():
    application = create_app(TestConfig)
    application.config.update(TESTING=True)
    application.extensions["nutriscan"]["off"] = FakeOffClient()
    application.extensions["nutriscan"]["usda"] = FakeUsdaClient()
    return application


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def token():
    return make_token()


@pytest.fixture()
def auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def other_auth():
    return {"Authorization": f"Bearer {make_token(OTHER_USER_ID)}"}
