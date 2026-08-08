from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from app.config import Settings
from app.models import Seniority
from app.storage.base import Storage


class CatalogService:
    """Load the reviewed V3 career, tool and learning catalogs.

    The model may reference catalog IDs, but it cannot invent public links. The
    browser resolves every recommendation to bundled metadata. Scope matching
    supports exact professional tracks, broad career categories and global
    entries marked with ``*``.
    """

    CATALOG_REVIEWED = "2026-07-28"

    def __init__(self, settings: Settings, storage: Storage | None = None) -> None:
        self.data_dir: Path = settings.data_dir
        self.storage = storage
        self._base_tracks: list[dict[str, Any]] = self._load("tracks.json")
        self._base_tools: list[dict[str, Any]] = self._load("tools.json")
        self._base_resources: list[dict[str, Any]] = self._load("resources.json")
        self.tracks: list[dict[str, Any]] = []
        self.tools: list[dict[str, Any]] = []
        self.resources: list[dict[str, Any]] = []
        self.reload()

    def reload(self) -> None:
        self.tracks = deepcopy(self._base_tracks)
        self.tools = deepcopy(self._base_tools)
        self.resources = deepcopy(self._base_resources)
        if self.storage:
            try:
                overrides = self.storage.list_entities(
                    "content_overrides",
                    filters={"status": "published"},
                    limit=1000,
                )
            except Exception:
                overrides = []
            mapping = {
                "track": self.tracks,
                "tool": self.tools,
                "resource": self.resources,
            }
            for override in overrides:
                target = mapping.get(str(override.get("content_type", "")))
                payload = override.get("payload")
                content_id = str(override.get("content_id", ""))
                if target is None or not isinstance(payload, dict) or not content_id:
                    continue
                normalized = deepcopy(payload)
                normalized["id"] = content_id
                existing_index = next(
                    (index for index, item in enumerate(target) if item.get("id") == content_id),
                    None,
                )
                if existing_index is None:
                    target.append(normalized)
                else:
                    target[existing_index] = normalized
        self._tracks_by_id = {item["id"]: item for item in self.tracks}
        self._tools_by_id = {item["id"]: item for item in self.tools}
        self._resources_by_id = {item["id"]: item for item in self.resources}

    def _load(self, filename: str) -> list[dict[str, Any]]:
        path = self.data_dir / filename
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, list):
            raise RuntimeError(f"Catalog file {filename} must contain a JSON list.")
        return payload

    def has_track(self, track_id: str) -> bool:
        return track_id in self._tracks_by_id

    def track(self, track_id: str) -> dict[str, Any]:
        try:
            return deepcopy(self._tracks_by_id[track_id])
        except KeyError as exc:
            raise KeyError(f"Unknown professional track: {track_id}") from exc

    def tool(self, tool_id: str) -> dict[str, Any] | None:
        item = self._tools_by_id.get(tool_id)
        return deepcopy(item) if item else None

    def resource(self, resource_id: str) -> dict[str, Any] | None:
        item = self._resources_by_id.get(resource_id)
        return deepcopy(item) if item else None

    @property
    def tool_ids(self) -> set[str]:
        return set(self._tools_by_id)

    @property
    def resource_ids(self) -> set[str]:
        return set(self._resources_by_id)

    @property
    def categories(self) -> list[dict[str, str]]:
        result: list[dict[str, str]] = []
        seen: set[str] = set()
        for track in self.tracks:
            category_id = str(track.get("category", "other"))
            if category_id in seen:
                continue
            seen.add(category_id)
            result.append(
                {
                    "id": category_id,
                    "label": str(track.get("category_label", category_id.replace("-", " ").title())),
                }
            )
        return result

    def _scope_matches(self, item: dict[str, Any], track_id: str) -> bool:
        track_ids = set(item.get("track_ids", []))
        if "*" in track_ids or track_id in track_ids:
            return True
        track = self._tracks_by_id.get(track_id)
        if not track:
            return False
        category_ids = set(item.get("category_ids", []))
        return track.get("category") in category_ids

    def tools_for(self, track_id: str, seniority: Seniority | str) -> list[dict[str, Any]]:
        level = seniority.value if isinstance(seniority, Seniority) else str(seniority)
        scoped = [item for item in self.tools if self._scope_matches(item, track_id)]
        matches = [item for item in scoped if level in item.get("skill_level", [])]
        if len(matches) < 3:
            matches = scoped
        return deepcopy(matches)

    def resources_for(
        self, track_id: str, seniority: Seniority | str
    ) -> list[dict[str, Any]]:
        level = seniority.value if isinstance(seniority, Seniority) else str(seniority)
        scoped = [item for item in self.resources if self._scope_matches(item, track_id)]
        matches = [item for item in scoped if level in item.get("level", [])]
        if len(matches) < 3:
            matches = scoped
        return deepcopy(matches)

    def public_catalog(self) -> dict[str, Any]:
        return {
            "tracks": deepcopy(self.tracks),
            "categories": deepcopy(self.categories),
            "tools": deepcopy(self.tools),
            "resources": deepcopy(self.resources),
            "catalog_reviewed": self.CATALOG_REVIEWED,
        }

    def compact_prompt_catalog(
        self, track_id: str, seniority: Seniority | str
    ) -> dict[str, Any]:
        """Return only the fields needed to constrain model recommendations."""
        tools = self.tools_for(track_id, seniority)
        resources = self.resources_for(track_id, seniority)
        return {
            "track": self.track(track_id),
            "allowed_tools": [
                {
                    "id": item["id"],
                    "name": item["name"],
                    "kind": item["kind"],
                    "best_for": item.get("best_for", []),
                    "privacy_note": item.get("privacy_note", ""),
                    "first_step": item.get("first_step", ""),
                }
                for item in tools
            ],
            "allowed_resources": [
                {
                    "id": item["id"],
                    "title": item["title"],
                    "provider": item["provider"],
                    "type": item["type"],
                    "duration": item.get("duration", ""),
                    "outcome": item.get("outcome", ""),
                }
                for item in resources
            ],
        }
