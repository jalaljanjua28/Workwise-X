from __future__ import annotations

import json
from copy import deepcopy
from datetime import date
from pathlib import Path
from typing import Any

from app.config import Settings
from app.services.catalog import CatalogService
from app.storage.base import Storage


class PlatformCatalogService:
    """Curated labs, consultant directory and dated career-intelligence feed."""

    def __init__(self, settings: Settings, storage: Storage, career_catalog: CatalogService) -> None:
        self.settings = settings
        self.storage = storage
        self.career_catalog = career_catalog
        self.data_dir: Path = settings.data_dir
        self._base_labs = self._load("labs.json")
        self._base_consultants = self._load("consultants.json")
        self._base_intelligence = self._load("intelligence.json")

    def _load(self, filename: str) -> list[dict[str, Any]]:
        path = self.data_dir / filename
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
        if not isinstance(value, list):
            raise RuntimeError(f"Platform catalog file {filename} must contain a JSON list.")
        return value

    def labs(self, track_id: str | None = None) -> list[dict[str, Any]]:
        items = deepcopy(self._base_labs)
        overrides = self.storage.list_entities(
            "content_overrides",
            filters={"status": "published"},
            limit=1000,
        )
        by_id = {item["id"]: item for item in items}
        for override in overrides:
            if override.get("content_type") != "lab" or not isinstance(override.get("payload"), dict):
                continue
            payload = deepcopy(override["payload"])
            payload["id"] = override.get("content_id")
            by_id[payload["id"]] = payload
        result = list(by_id.values())
        if track_id:
            track = self.career_catalog.track(track_id) if self.career_catalog.has_track(track_id) else None
            category = track.get("category") if track else None
            result = [
                item
                for item in result
                if "*" in item.get("track_ids", [])
                or track_id in item.get("track_ids", [])
                or category in item.get("category_ids", [])
            ]
        return sorted(result, key=lambda item: (item.get("level", ""), item.get("title", "")))

    def lab(self, lab_id: str) -> dict[str, Any] | None:
        return next((item for item in self.labs() if item.get("id") == lab_id), None)

    @staticmethod
    def public_lab(item: dict[str, Any]) -> dict[str, Any]:
        return {key: deepcopy(value) for key, value in item.items() if key not in {"scoring_keywords"}}

    def consultants(self) -> list[dict[str, Any]]:
        stored = self.storage.list_entities(
            "consultants", filters={"status": "approved"}, limit=500
        )
        items = deepcopy(self._base_consultants)
        by_id = {item["id"]: item for item in items}
        for item in stored:
            by_id[item["id"]] = item
        return sorted(
            [item for item in by_id.values() if item.get("status", "approved") == "approved"],
            key=lambda item: (not bool(item.get("accepting_bookings", False)), item.get("display_name", "")),
        )

    def consultant(self, consultant_id: str) -> dict[str, Any] | None:
        return next((item for item in self.consultants() if item.get("id") == consultant_id), None)

    def intelligence(
        self,
        *,
        track_id: str | None = None,
        include_expired: bool = False,
    ) -> list[dict[str, Any]]:
        stored = self.storage.list_entities("intelligence", limit=1000)
        by_id = {item["id"]: deepcopy(item) for item in self._base_intelligence}
        for item in stored:
            by_id[item["id"]] = item
        today = date.today().isoformat()
        result: list[dict[str, Any]] = []
        category = None
        if track_id and self.career_catalog.has_track(track_id):
            category = self.career_catalog.track(track_id).get("category")
        for item in by_id.values():
            status_value = item.get("status", "published")
            expires_at = str(item.get("expires_at") or "")
            expired = bool(expires_at and expires_at < today)
            if not include_expired and (status_value != "published" or expired):
                continue
            if track_id:
                track_ids = item.get("track_ids", [])
                category_ids = item.get("category_ids", [])
                if "*" not in track_ids and track_id not in track_ids and category not in category_ids:
                    continue
            normalized = deepcopy(item)
            normalized["expired"] = expired
            result.append(normalized)
        return sorted(result, key=lambda item: str(item.get("published_at", "")), reverse=True)
