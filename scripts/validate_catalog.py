#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.services.catalog import CatalogService  # noqa: E402


class CatalogError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CatalogError(message)


def valid_https_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme == "https" and bool(parsed.netloc)


def load(filename: str) -> list[dict]:
    payload = json.loads((ROOT / "app" / "data" / filename).read_text(encoding="utf-8"))
    require(isinstance(payload, list), f"{filename} must contain a JSON list")
    return payload


def unique_ids(name: str, items: list[dict]) -> set[str]:
    ids = [str(item.get("id", "")).strip() for item in items]
    require(all(ids), f"{name} contains an empty ID")
    require(len(ids) == len(set(ids)), f"{name} contains duplicate IDs")
    return set(ids)


def normalized_unique(values: list[object]) -> bool:
    normalized = [str(value).strip().casefold() for value in values]
    return len(normalized) == len(set(normalized))


def main() -> None:
    settings = Settings(environment="test", ai_enabled=False, realtime_enabled=False, _env_file=None)
    catalog = CatalogService(settings)
    tracks = catalog.tracks
    tools = catalog.tools
    resources = catalog.resources
    labs = load("labs.json")
    consultants = load("consultants.json")
    intelligence = load("intelligence.json")

    track_ids = unique_ids("tracks", tracks)
    tool_ids = unique_ids("tools", tools)
    resource_ids = unique_ids("resources", resources)
    lab_ids = unique_ids("labs", labs)
    unique_ids("consultants", consultants)
    unique_ids("intelligence", intelligence)
    category_ids = {item["id"] for item in catalog.categories}

    require(normalized_unique([item.get("name", "") for item in tools]), "tools contain duplicate names")
    require(normalized_unique([item.get("url", "") for item in tools]), "tools contain duplicate URLs")
    require(normalized_unique([item.get("title", "") for item in resources]), "resources contain duplicate titles")
    require(normalized_unique([item.get("url", "") for item in resources]), "resources contain duplicate URLs")
    require(normalized_unique([item.get("title", "") for item in labs]), "labs contain duplicate titles")
    require(normalized_unique([item.get("title", "") for item in intelligence]), "intelligence contains duplicate titles")
    require(normalized_unique([item.get("source_url", "") for item in intelligence]), "intelligence contains duplicate source URLs")

    require(len(tracks) == 28, f"expected 28 tracks, found {len(tracks)}")
    require(len(category_ids) == 6, f"expected 6 categories, found {len(category_ids)}")
    require(len(tools) >= 35, f"expected at least 35 tools, found {len(tools)}")
    require(len(resources) >= 50, f"expected at least 50 resources, found {len(resources)}")
    require(len(labs) >= 17, f"expected at least 17 labs, found {len(labs)}")
    require(len(intelligence) >= 8, f"expected at least 8 intelligence items, found {len(intelligence)}")

    required_examples = {"automate", "accelerate", "human_led", "develop"}
    expected_category_order = [
        "technology-data",
        "business-operations",
        "creative-communication",
        "education-knowledge",
        "regulated-services",
        "independent-business",
    ]
    category_sequence: list[str] = []
    category_labels: dict[str, str] = {}
    narrative_fields: dict[str, list[object]] = {
        "name": [],
        "audience": [],
        "why_people_feel_threatened": [],
        "advantage_shift": [],
        "portfolio title": [],
        "portfolio problem": [],
    }
    for track in tracks:
        prefix = f"track {track['id']}"
        category = str(track.get("category", ""))
        require(category in category_ids, f"{prefix} has an unknown category")
        if not category_sequence or category_sequence[-1] != category:
            require(category not in category_sequence, f"{prefix} reopens a previously closed sector block")
            category_sequence.append(category)
        label = str(track.get("category_label", "")).strip()
        require(bool(label), f"{prefix} needs a category label")
        require(
            category not in category_labels or category_labels[category] == label,
            f"{prefix} uses an inconsistent category label",
        )
        category_labels[category] = label

        require(bool(str(track.get("icon", "")).strip()), f"{prefix} needs an icon")
        require(bool(str(track.get("audience", "")).strip()), f"{prefix} needs an audience description")
        require(
            bool(str(track.get("why_people_feel_threatened", "")).strip()),
            f"{prefix} needs a threat explanation",
        )
        require(bool(str(track.get("advantage_shift", "")).strip()), f"{prefix} needs an advantage shift")
        require(0 <= int(track.get("exposure_base", -1)) <= 100, f"{prefix} has an invalid exposure score")
        require(len(track.get("common_tasks", [])) == 6, f"{prefix} needs exactly 6 common tasks")
        require(set(track.get("task_examples", {})) == required_examples, f"{prefix} must define all four task examples")
        require(len(track.get("human_value", [])) == 4, f"{prefix} needs exactly 4 human-value strengths")
        require(len(track.get("starter_experiments", [])) == 3, f"{prefix} needs exactly 3 experiments")
        require(len(track.get("preferred_tools", [])) == 4, f"{prefix} needs exactly 4 preferred tools")
        require(len(track.get("preferred_resources", [])) == 5, f"{prefix} needs exactly 5 preferred resources")
        adjacent = list(track.get("adjacent_tracks", []))
        require(len(adjacent) == 3, f"{prefix} needs exactly 3 adjacent career paths")
        require(normalized_unique(adjacent), f"{prefix} repeats an adjacent career path")
        require(track["id"] not in adjacent, f"{prefix} cannot link to itself")
        require(set(adjacent) <= track_ids, f"{prefix} references an unknown adjacent track")
        portfolio = track.get("portfolio", {})
        require(bool(str(portfolio.get("title", "")).strip()), f"{prefix} needs a portfolio title")
        require(bool(str(portfolio.get("problem", "")).strip()), f"{prefix} needs a portfolio problem")
        require(len(portfolio.get("deliverables", [])) == 6, f"{prefix} needs exactly 6 portfolio deliverables")
        require(len(portfolio.get("proof_metrics", [])) == 5, f"{prefix} needs exactly 5 proof metrics")
        require(set(track.get("preferred_tools", [])) <= tool_ids, f"{prefix} references an unknown tool")
        require(set(track.get("preferred_resources", [])) <= resource_ids, f"{prefix} references an unknown resource")

        for field_name, values in (
            ("common tasks", track.get("common_tasks", [])),
            ("human values", track.get("human_value", [])),
            ("task examples", list(track.get("task_examples", {}).values())),
            ("preferred tools", track.get("preferred_tools", [])),
            ("preferred resources", track.get("preferred_resources", [])),
            ("starter experiments", track.get("starter_experiments", [])),
            ("portfolio deliverables", portfolio.get("deliverables", [])),
            ("proof metrics", portfolio.get("proof_metrics", [])),
        ):
            require(normalized_unique(list(values)), f"{prefix} repeats content in {field_name}")

        narrative_fields["name"].append(track["name"])
        narrative_fields["audience"].append(track["audience"])
        narrative_fields["why_people_feel_threatened"].append(track["why_people_feel_threatened"])
        narrative_fields["advantage_shift"].append(track["advantage_shift"])
        narrative_fields["portfolio title"].append(portfolio["title"])
        narrative_fields["portfolio problem"].append(portfolio["problem"])

    require(
        category_sequence == expected_category_order,
        f"career sectors are not in the intended order: {category_sequence}",
    )
    for field_name, values in narrative_fields.items():
        require(normalized_unique(values), f"tracks contain duplicate {field_name} content")

    for name, collection in (("tool", tools), ("resource", resources)):
        for item in collection:
            prefix = f"{name} {item['id']}"
            require(valid_https_url(str(item.get("url", ""))), f"{prefix} must have an HTTPS URL")
            require(set(item.get("track_ids", [])) <= track_ids | {"*"}, f"{prefix} references an unknown track")
            require(set(item.get("category_ids", [])) <= category_ids, f"{prefix} references an unknown category")
            require(bool(item.get("track_ids")) or bool(item.get("category_ids")), f"{prefix} has no career scope")

    allowed_levels = {"beginner", "intermediate", "advanced"}
    for lab in labs:
        prefix = f"lab {lab['id']}"
        require(lab.get("level") in allowed_levels, f"{prefix} has an invalid level")
        require(15 <= int(lab.get("estimated_minutes", 0)) <= 480, f"{prefix} has an invalid duration")
        require(set(lab.get("track_ids", [])) <= track_ids | {"*"}, f"{prefix} references an unknown track")
        require(set(lab.get("category_ids", [])) <= category_ids, f"{prefix} references an unknown category")
        require(bool(lab.get("track_ids")) or bool(lab.get("category_ids")), f"{prefix} has no career scope")
        require(len(lab.get("objectives", [])) >= 2, f"{prefix} needs objectives")
        require(len(lab.get("deliverables", [])) >= 2, f"{prefix} needs deliverables")
        require(len(lab.get("checklist", [])) >= 3, f"{prefix} needs a checklist")
        require(len(lab.get("scoring_keywords", [])) >= 4, f"{prefix} needs hidden scoring terms")
        require(50 <= int(lab.get("pass_score", 0)) <= 90, f"{prefix} has an unreasonable pass score")
        rubric = lab.get("rubric", {})
        require(sum(int(value) for value in rubric.values()) == 100, f"{prefix} rubric must total 100")

    for consultant in consultants:
        prefix = f"consultant {consultant['id']}"
        require(consultant.get("accepting_bookings") is False, f"{prefix} bundled showcase must not accept bookings")
        require(consultant.get("user_id") is None, f"{prefix} bundled showcase must not impersonate a user")
        require(set(consultant.get("track_ids", [])) <= track_ids | {"*"}, f"{prefix} references an unknown track")
        require(bool(consultant.get("conflict_statement")), f"{prefix} needs a conflict statement")

    for item in intelligence:
        prefix = f"intelligence {item['id']}"
        require(valid_https_url(str(item.get("source_url", ""))), f"{prefix} must have an HTTPS source")
        require(item.get("status") in {"draft", "published", "expired", "archived"}, f"{prefix} has invalid status")
        require(item.get("confidence") in {"high", "medium", "low"}, f"{prefix} has invalid confidence")
        require(set(item.get("track_ids", [])) <= track_ids | {"*"}, f"{prefix} references an unknown track")
        require(set(item.get("category_ids", [])) <= category_ids, f"{prefix} references an unknown category")
        require(len(item.get("implications", [])) >= 1, f"{prefix} needs implications")
        require(len(item.get("recommended_actions", [])) >= 1, f"{prefix} needs actions")
        require(str(item.get("reviewed_at", "")) >= str(item.get("published_at", "")), f"{prefix} review predates publication")
        if item.get("expires_at"):
            require(str(item["expires_at"]) >= str(item["reviewed_at"]), f"{prefix} expires before review")

    seniorities = ["student", "junior", "mid", "senior", "lead", "manager", "founder"]
    for track_id in sorted(track_ids):
        for seniority in seniorities:
            require(len(catalog.tools_for(track_id, seniority)) >= 3, f"{track_id}/{seniority} has fewer than 3 tool choices")
            require(len(catalog.resources_for(track_id, seniority)) >= 3, f"{track_id}/{seniority} has fewer than 3 learning resources")

    print(
        "Catalog validation passed: "
        f"{len(tracks)} tracks, {len(category_ids)} sectors, {len(tools)} tools, "
        f"{len(resources)} resources, {len(labs)} labs, {len(consultants)} showcase profiles, "
        f"{len(intelligence)} intelligence items."
    )


if __name__ == "__main__":
    try:
        main()
    except CatalogError as exc:
        print(f"Catalog validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
