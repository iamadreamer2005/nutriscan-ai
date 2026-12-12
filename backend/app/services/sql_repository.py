"""Local SQLAlchemy repository (SQLite by default).

Implements the same interface as ``MemoryRepository`` and
``SupabaseRepository`` so the rest of the application never needs to know
which storage backend is active.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from functools import wraps

from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from ..models.db import Base, ProductCache, Profile, Scan
from ..utils.errors import StorageError
from .repository import Repository, _now_iso


def _storage_guard(method):
    """Map database failures to the API's consistent 503 StorageError."""

    @wraps(method)
    def wrapper(*args, **kwargs):
        try:
            return method(*args, **kwargs)
        except StorageError:
            raise
        except SQLAlchemyError as exc:
            raise StorageError("Database is temporarily unavailable.") from exc

    return wrapper


def _profile_to_dict(row: Profile) -> dict:
    return {
        "user_id": row.user_id,
        "email": row.email,
        "name": row.name,
        "age": row.age,
        "age_group": row.age_group,
        "height_cm": row.height_cm,
        "dietary_preference": row.dietary_preference,
        "allergies": list(row.allergies or []),
        "activity_level": row.activity_level,
        "nutrition_goals": list(row.nutrition_goals or []),
        "health_conditions": list(row.health_conditions or []),
        "health_data_consent": bool(row.health_data_consent),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _scan_to_dict(row: Scan) -> dict:
    return {
        "id": row.id,
        "user_id": row.user_id,
        "barcode": row.barcode,
        "product_name": row.product_name,
        "brand": row.brand,
        "image_url": row.image_url,
        "score": row.score,
        "score_category": row.score_category,
        "completeness_pct": row.completeness_pct,
        "generated_by": row.generated_by,
        "is_sample_data": bool(row.is_sample_data),
        "product_snapshot": row.product_snapshot or {},
        "score_snapshot": row.score_snapshot or {},
        "analysis_snapshot": row.analysis_snapshot or {},
        "created_at": row.created_at,
    }


class SqlRepository(Repository):
    """Persistent local repository backed by SQLAlchemy."""

    def __init__(self, database_url: str):
        if not database_url:
            raise ValueError("database_url is required")
        connect_args = {}
        if database_url.startswith("sqlite"):
            connect_args["check_same_thread"] = False
        self.engine = create_engine(
            database_url, future=True, connect_args=connect_args, pool_pre_ping=True
        )
        Base.metadata.create_all(self.engine)
        self._session = sessionmaker(bind=self.engine, future=True, expire_on_commit=False)

    def healthy(self) -> bool:
        try:
            with self.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return True
        except Exception:  # noqa: BLE001 - readiness probe must never raise
            return False

    # -- profiles --------------------------------------------------------
    @_storage_guard
    def get_profile(self, user_id: str) -> dict | None:
        with self._session() as session:
            row = session.get(Profile, user_id)
            return _profile_to_dict(row) if row else None

    @_storage_guard
    def upsert_profile(self, user_id, profile, email=None, name=None):
        with self._session() as session:
            row = session.get(Profile, user_id)
            if row is None:
                row = Profile(user_id=user_id, created_at=_now_iso())
                session.add(row)
            for field, value in profile.items():
                if field in {"user_id", "created_at", "updated_at"}:
                    continue
                if hasattr(row, field):
                    setattr(row, field, value)
            if email:
                row.email = email
            if name and not row.name:
                row.name = name
            row.updated_at = _now_iso()
            session.commit()
            session.refresh(row)
            return _profile_to_dict(row)

    # -- scans -----------------------------------------------------------
    @_storage_guard
    def create_scan(self, user_id: str, scan: dict) -> dict:
        with self._session() as session:
            row = Scan(
                id=str(uuid.uuid4()),
                user_id=user_id,
                barcode=scan.get("barcode") or None,
                product_name=scan.get("product_name") or "Unknown product",
                brand=scan.get("brand"),
                image_url=scan.get("image_url"),
                score=scan.get("score"),
                score_category=scan.get("score_category"),
                completeness_pct=scan.get("completeness_pct"),
                generated_by=scan.get("generated_by"),
                is_sample_data=bool(scan.get("is_sample_data")),
                product_snapshot=scan.get("product_snapshot") or {},
                score_snapshot=scan.get("score_snapshot") or {},
                analysis_snapshot=scan.get("analysis_snapshot") or {},
                created_at=_now_iso(),
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return _scan_to_dict(row)

    @_storage_guard
    def list_scans(self, user_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
        with self._session() as session:
            rows = (
                session.execute(
                    select(Scan)
                    .where(Scan.user_id == user_id)
                    .order_by(Scan.created_at.desc())
                    .limit(limit)
                    .offset(offset)
                )
                .scalars()
                .all()
            )
            return [_scan_to_dict(row) for row in rows]

    @_storage_guard
    def get_scan(self, user_id: str, scan_id: str) -> dict | None:
        with self._session() as session:
            row = session.get(Scan, scan_id)
            if row is None or row.user_id != user_id:
                return None
            return _scan_to_dict(row)

    @_storage_guard
    def delete_scan(self, user_id: str, scan_id: str) -> bool:
        with self._session() as session:
            row = session.get(Scan, scan_id)
            if row is None or row.user_id != user_id:
                return False
            session.delete(row)
            session.commit()
            return True

    @_storage_guard
    def delete_all_scans(self, user_id: str) -> int:
        with self._session() as session:
            result = session.execute(delete(Scan).where(Scan.user_id == user_id))
            session.commit()
            return int(result.rowcount or 0)

    @_storage_guard
    def delete_profile(self, user_id: str) -> bool:
        with self._session() as session:
            session.execute(delete(Scan).where(Scan.user_id == user_id))
            row = session.get(Profile, user_id)
            if row is not None:
                session.delete(row)
            session.commit()
            return row is not None

    # -- product cache ---------------------------------------------------
    @_storage_guard
    def get_cached_product(self, barcode: str) -> dict | None:
        with self._session() as session:
            row = session.get(ProductCache, barcode)
            if row is None:
                return None
            return {**(row.payload or {}), "cached_at": row.cached_at}

    @_storage_guard
    def cache_product(self, barcode: str, product: dict) -> None:
        with self._session() as session:
            row = session.get(ProductCache, barcode)
            if row is None:
                row = ProductCache(barcode=barcode)
                session.add(row)
            row.payload = product
            row.cached_at = datetime.now(timezone.utc).isoformat()
            session.commit()
