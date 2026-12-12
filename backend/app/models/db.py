"""SQLAlchemy models for local development persistence.

Production uses Supabase (PostgreSQL) through PostgREST and Row Level Security.
For a credential-free local run, the same repository interface is backed by a
local SQLAlchemy database (SQLite by default) so history survives restarts.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, Float, Index, Integer, JSON, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Base(DeclarativeBase):
    pass


class Profile(Base):
    __tablename__ = "profiles"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    age_group: Mapped[str | None] = mapped_column(String(30), nullable=True)
    height_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    dietary_preference: Mapped[str | None] = mapped_column(String(30), nullable=True)
    allergies: Mapped[list] = mapped_column(JSON, default=list)
    activity_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    nutrition_goals: Mapped[list] = mapped_column(JSON, default=list)
    health_conditions: Mapped[list] = mapped_column(JSON, default=list)
    health_data_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(String(40), default=utc_now_iso)


class Scan(Base):
    __tablename__ = "scans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    barcode: Mapped[str | None] = mapped_column(String(14), nullable=True)
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    brand: Mapped[str | None] = mapped_column(String(200), nullable=True)
    image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    score_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    completeness_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    generated_by: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_sample_data: Mapped[bool] = mapped_column(Boolean, default=False)
    product_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    score_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    analysis_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now_iso)

    __table_args__ = (Index("scans_user_created_idx", "user_id", "created_at"),)


class ProductCache(Base):
    __tablename__ = "products"

    barcode: Mapped[str] = mapped_column(String(14), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    cached_at: Mapped[str] = mapped_column(String(40), default=utc_now_iso)
