"""Tests for the optional local SQLAlchemy repository."""
from __future__ import annotations

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.services.sql_repository import SqlRepository
from app.utils.errors import StorageError
from tests.conftest import USER_ID, OTHER_USER_ID


def _repository(tmp_path, name="nutriscan-test.db"):
    url = f"sqlite:///{(tmp_path / name).as_posix()}"
    return SqlRepository(url)


def test_profile_round_trip_and_update(tmp_path):
    repo = _repository(tmp_path)
    assert repo.get_profile(USER_ID) is None

    created = repo.upsert_profile(
        USER_ID,
        {
            "name": "Test Student",
            "age": 21,
            "age_group": None,
            "dietary_preference": "vegetarian",
            "allergies": ["milk"],
            "nutrition_goals": ["more_fibre"],
            "health_conditions": [],
            "health_data_consent": True,
        },
        email="student@example.com",
    )
    assert created["user_id"] == USER_ID
    assert created["allergies"] == ["milk"]
    assert created["email"] == "student@example.com"

    updated = repo.upsert_profile(USER_ID, {"allergies": ["milk", "peanut"]})
    assert updated["allergies"] == ["milk", "peanut"]
    assert updated["email"] == "student@example.com"  # unchanged
    assert updated["name"] == "Test Student"


def test_scans_are_scoped_to_the_owner(tmp_path):
    repo = _repository(tmp_path)
    created = repo.create_scan(
        USER_ID,
        {
            "product_name": "Test Oat Biscuits",
            "brand": "Test Brand",
            "score": 64,
            "score_category": "Moderate",
            "completeness_pct": 100.0,
            "generated_by": "rule_based",
            "product_snapshot": {"name": "Test Oat Biscuits"},
            "score_snapshot": {"score": 64},
            "analysis_snapshot": {"generated_by": "rule_based"},
        },
    )
    assert created["id"]
    assert created["user_id"] == USER_ID

    assert repo.get_scan(USER_ID, created["id"])["product_name"] == "Test Oat Biscuits"
    assert repo.get_scan(OTHER_USER_ID, created["id"]) is None
    assert repo.list_scans(OTHER_USER_ID) == []
    assert repo.delete_scan(OTHER_USER_ID, created["id"]) is False
    assert repo.get_scan(USER_ID, created["id"]) is not None


def test_scan_listing_is_newest_first_and_paginated(tmp_path):
    repo = _repository(tmp_path)
    for index in range(5):
        repo.create_scan(
            USER_ID,
            {"product_name": f"Product {index}", "score": index * 10},
        )

    first_page = repo.list_scans(USER_ID, limit=2, offset=0)
    second_page = repo.list_scans(USER_ID, limit=2, offset=2)
    assert len(first_page) == 2
    assert len(second_page) == 2
    assert {item["id"] for item in first_page}.isdisjoint({item["id"] for item in second_page})
    # ISO-8601 timestamps sort lexicographically; newest first.
    assert first_page[0]["created_at"] >= first_page[1]["created_at"]


def test_delete_all_and_account_deletion(tmp_path):
    repo = _repository(tmp_path)
    repo.upsert_profile(USER_ID, {"name": "Test"})
    for index in range(3):
        repo.create_scan(USER_ID, {"product_name": f"Product {index}"})
    repo.create_scan(OTHER_USER_ID, {"product_name": "Other"})

    assert repo.delete_all_scans(USER_ID) == 3
    assert repo.list_scans(USER_ID) == []
    assert len(repo.list_scans(OTHER_USER_ID)) == 1

    assert repo.delete_profile(USER_ID) is True
    assert repo.get_profile(USER_ID) is None
    assert repo.get_profile(OTHER_USER_ID) is None


def test_database_failures_become_storage_errors(tmp_path, monkeypatch):
    repo = _repository(tmp_path)

    def boom():
        raise SQLAlchemyError("database is gone")

    monkeypatch.setattr(repo, "_session", boom)
    with pytest.raises(StorageError):
        repo.get_profile(USER_ID)


def test_product_cache_round_trip(tmp_path):
    repo = _repository(tmp_path)
    assert repo.get_cached_product("8901234567890") is None

    repo.cache_product("8901234567890", {"name": "Test Oat Biscuits", "nutrition": {}})
    cached = repo.get_cached_product("8901234567890")
    assert cached["name"] == "Test Oat Biscuits"
    assert cached["cached_at"]

    repo.cache_product("8901234567890", {"name": "Updated Biscuits"})
    assert repo.get_cached_product("8901234567890")["name"] == "Updated Biscuits"


def test_data_survives_a_new_repository_instance(tmp_path):
    repo = _repository(tmp_path)
    profile = repo.upsert_profile(USER_ID, {"name": "Persistent Student"})
    scan = repo.create_scan(USER_ID, {"product_name": "Saved Product", "score": 80})

    reopened = _repository(tmp_path)
    assert reopened.get_profile(USER_ID)["name"] == profile["name"]
    assert reopened.get_scan(USER_ID, scan["id"])["product_name"] == "Saved Product"
