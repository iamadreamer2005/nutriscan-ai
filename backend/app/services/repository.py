"""Data access layer.

Two implementations share one interface:

* ``SupabaseRepository`` - production, talks to Supabase PostgREST with the
  service-role key. Row Level Security is still enabled on the tables; the
  API always filters by the verified user id as defence in depth.
* ``MemoryRepository`` - local development and tests only. Data disappears
  when the process stops.

Every method takes the authenticated user id explicitly; routes must pass the
id from the verified JWT, never from the request body.
"""
from __future__ import annotations

import logging
import threading
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone

import requests

from ..utils.errors import StorageError

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def fresh_cached_product(repo: "Repository", barcode: str, ttl) -> dict | None:
    """Return a cached product only when it is newer than ``ttl``.

    A missing/unparseable timestamp is treated as stale so old rows are
    refreshed instead of being trusted forever. The internal ``cached_at``
    marker is removed before the product is returned to the client.
    """
    cached = repo.get_cached_product(barcode)
    if not cached:
        return None
    raw = cached.get("cached_at")
    if not raw:
        return None
    try:
        cached_at = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if cached_at.tzinfo is None:
        cached_at = cached_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - cached_at > ttl:
        return None
    product = dict(cached)
    product.pop("cached_at", None)
    return product


class Repository(ABC):
    @abstractmethod
    def get_profile(self, user_id: str) -> dict | None: ...

    @abstractmethod
    def upsert_profile(self, user_id: str, profile: dict, email: str | None = None,
                       name: str | None = None) -> dict: ...

    @abstractmethod
    def create_scan(self, user_id: str, scan: dict) -> dict: ...

    @abstractmethod
    def list_scans(self, user_id: str, limit: int = 50, offset: int = 0) -> list[dict]: ...

    @abstractmethod
    def get_scan(self, user_id: str, scan_id: str) -> dict | None: ...

    @abstractmethod
    def delete_scan(self, user_id: str, scan_id: str) -> bool: ...

    @abstractmethod
    def delete_all_scans(self, user_id: str) -> int: ...

    @abstractmethod
    def delete_profile(self, user_id: str) -> bool: ...

    @abstractmethod
    def get_cached_product(self, barcode: str) -> dict | None: ...

    @abstractmethod
    def cache_product(self, barcode: str, product: dict) -> None: ...

    def healthy(self) -> bool:
        """Cheap liveness probe used by ``/api/ready``."""
        return True


class MemoryRepository(Repository):
    """Thread-safe in-memory store (development/testing only)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._profiles: dict[str, dict] = {}
        self._scans: dict[str, dict] = {}
        self._products: dict[str, dict] = {}

    def get_profile(self, user_id: str) -> dict | None:
        with self._lock:
            profile = self._profiles.get(user_id)
            return dict(profile) if profile else None

    def upsert_profile(self, user_id, profile, email=None, name=None):
        with self._lock:
            existing = self._profiles.get(user_id, {})
            merged = {**existing, **profile}
            merged["user_id"] = user_id
            merged["updated_at"] = _now_iso()
            merged.setdefault("created_at", _now_iso())
            if email:
                merged["email"] = email
            if name:
                merged.setdefault("name", name)
            self._profiles[user_id] = merged
            return dict(merged)

    def create_scan(self, user_id: str, scan: dict) -> dict:
        scan_id = str(uuid.uuid4())
        record = {
            **scan,
            "id": scan_id,
            "user_id": user_id,
            "created_at": _now_iso(),
        }
        with self._lock:
            self._scans[scan_id] = record
        return dict(record)

    def list_scans(self, user_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
        with self._lock:
            items = [s for s in self._scans.values() if s["user_id"] == user_id]
        items.sort(key=lambda item: item["created_at"], reverse=True)
        return [dict(item) for item in items[offset : offset + limit]]

    def get_scan(self, user_id: str, scan_id: str) -> dict | None:
        with self._lock:
            scan = self._scans.get(scan_id)
            if not scan or scan["user_id"] != user_id:
                return None
            return dict(scan)

    def delete_scan(self, user_id: str, scan_id: str) -> bool:
        with self._lock:
            scan = self._scans.get(scan_id)
            if not scan or scan["user_id"] != user_id:
                return False
            del self._scans[scan_id]
            return True

    def delete_all_scans(self, user_id: str) -> int:
        with self._lock:
            ids = [sid for sid, scan in self._scans.items() if scan["user_id"] == user_id]
            for sid in ids:
                del self._scans[sid]
            return len(ids)

    def delete_profile(self, user_id: str) -> bool:
        with self._lock:
            self._scans = {k: v for k, v in self._scans.items() if v["user_id"] != user_id}
            return self._profiles.pop(user_id, None) is not None

    def get_cached_product(self, barcode: str) -> dict | None:
        with self._lock:
            cached = self._products.get(barcode)
            return dict(cached) if cached else None

    def cache_product(self, barcode: str, product: dict) -> None:
        with self._lock:
            self._products[barcode] = {**product, "cached_at": _now_iso()}


class SupabaseRepository(Repository):
    """PostgREST-backed repository using the service-role key (server only)."""

    def __init__(self, base_url: str, service_role_key: str, timeout: float = 10.0,
                 anon_key: str = ""):
        if not base_url or not service_role_key:
            raise ValueError("Supabase URL and service role key are required")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        key = service_role_key or anon_key
        self.session = requests.Session()
        self.session.headers.update(
            {
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Prefer": "return=representation",
            }
        )

    # -- helpers ---------------------------------------------------------
    def _url(self, table: str) -> str:
        return f"{self.base_url}/rest/v1/{table}"

    def healthy(self) -> bool:
        try:
            response = self.session.get(
                self._url("profiles"),
                params={"select": "user_id", "limit": "0"},
                timeout=min(self.timeout, 5.0),
            )
            return response.status_code < 400
        except requests.RequestException:
            return False

    def _request(self, method: str, table: str, *, params=None, json=None, prefer=None):
        headers = {}
        if prefer:
            headers["Prefer"] = prefer
        try:
            response = self.session.request(
                method, self._url(table), params=params, json=json, headers=headers,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            logger.error("Supabase request failed: %s", type(exc).__name__)
            raise StorageError("Database is unavailable.") from exc
        if response.status_code >= 400:
            logger.error(
                "Supabase %s %s failed with HTTP %s", method, table, response.status_code
            )
            raise StorageError("Database request failed.")
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            return None

    # -- profiles --------------------------------------------------------
    def get_profile(self, user_id: str) -> dict | None:
        data = self._request(
            "GET", "profiles", params={"user_id": f"eq.{user_id}", "select": "*", "limit": 1}
        )
        return data[0] if data else None

    def upsert_profile(self, user_id, profile, email=None, name=None):
        payload = {**profile, "user_id": user_id}
        if email:
            payload["email"] = email
        if name:
            payload["name"] = name
        data = self._request(
            "POST",
            "profiles",
            params={"on_conflict": "user_id"},
            json=payload,
            prefer="resolution=merge-duplicates,return=representation",
        )
        if not data:
            existing = self.get_profile(user_id)
            if existing is None:
                raise StorageError("Profile could not be saved.")
            return existing
        return data[0]

    # -- scans -----------------------------------------------------------
    def create_scan(self, user_id: str, scan: dict) -> dict:
        payload = {**scan, "user_id": user_id}
        payload.pop("id", None)
        data = self._request("POST", "scans", json=payload)
        if not data:
            raise StorageError("Scan could not be saved.")
        return data[0]

    def list_scans(self, user_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
        data = self._request(
            "GET",
            "scans",
            params={
                "user_id": f"eq.{user_id}",
                "select": "*",
                "order": "created_at.desc",
                "limit": limit,
                "offset": offset,
            },
        )
        return data or []

    def get_scan(self, user_id: str, scan_id: str) -> dict | None:
        data = self._request(
            "GET",
            "scans",
            params={"id": f"eq.{scan_id}", "user_id": f"eq.{user_id}", "select": "*", "limit": 1},
        )
        return data[0] if data else None

    def delete_scan(self, user_id: str, scan_id: str) -> bool:
        self._request(
            "DELETE",
            "scans",
            params={"id": f"eq.{scan_id}", "user_id": f"eq.{user_id}"},
            prefer="return=minimal",
        )
        return True

    def _count_rows(self, table: str, params: dict | None = None) -> int:
        query = {**(params or {}), "select": "id", "limit": "1"}
        try:
            response = self.session.get(
                self._url(table),
                params=query,
                headers={"Prefer": "count=exact"},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            logger.error("Supabase count request failed: %s", type(exc).__name__)
            raise StorageError("Database is unavailable.") from exc
        if response.status_code >= 400:
            raise StorageError("Database request failed.")
        content_range = response.headers.get("Content-Range", "")
        if "/" in content_range:
            total = content_range.rsplit("/", 1)[-1].strip()
            if total.isdigit():
                return int(total)
        # PostgREST may omit Content-Range for some proxies. Falling back to a
        # single-row read is honest, but callers only use this for reporting.
        return 0

    def delete_all_scans(self, user_id: str) -> int:
        before = self._count_rows("scans", {"user_id": f"eq.{user_id}"})
        self._request(
            "DELETE", "scans", params={"user_id": f"eq.{user_id}"}, prefer="return=minimal"
        )
        return before

    def delete_profile(self, user_id: str) -> bool:
        self.delete_all_scans(user_id)
        self._request(
            "DELETE", "profiles", params={"user_id": f"eq.{user_id}"}, prefer="return=minimal"
        )
        return True

    # -- product cache ---------------------------------------------------
    def get_cached_product(self, barcode: str) -> dict | None:
        data = self._request(
            "GET",
            "products",
            params={"barcode": f"eq.{barcode}", "select": "*", "limit": 1},
        )
        if not data:
            return None
        row = data[0]
        return {**(row.get("payload") or {}), "cached_at": row.get("cached_at")}

    def cache_product(self, barcode: str, product: dict) -> None:
        self._request(
            "POST",
            "products",
            params={"on_conflict": "barcode"},
            json={"barcode": barcode, "payload": product, "cached_at": _now_iso()},
            prefer="resolution=merge-duplicates,return=minimal",
        )
