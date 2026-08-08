from __future__ import annotations

import random

from app.models import AssessmentInput, CareerReport
from app.services.catalog import CatalogService
from app.services.fallback import DeterministicCareerPlanner


SENIORITIES = ["student", "junior", "mid", "senior", "lead", "manager", "founder"]
EXPECTED_SECTOR_ORDER = [
    "technology-data",
    "business-operations",
    "creative-communication",
    "education-knowledge",
    "regulated-services",
    "independent-business",
]


def profile_for(track: dict, seniority: str = "mid", index: int = 0) -> AssessmentInput:
    tasks = list(track.get("common_tasks", []))[:4]
    while len(tasks) < 3:
        tasks.append(f"Complete recurring professional task {len(tasks) + 1}")
    return AssessmentInput.model_validate(
        {
            "track_id": track["id"],
            "role_title": track["name"],
            "industry": f"Test industry {index}",
            "work_setting": "student" if seniority == "student" else "employee",
            "seniority": seniority,
            "years_experience": 0 if seniority == "student" else min(30, 2 + index),
            "education": "Relevant education and professional experience",
            "languages_frameworks": ["Primary work platform", "Domain standards"],
            "daily_tasks": tasks,
            "tools_currently_used": ["Current work system"],
            "responsibilities": [
                "research_analysis",
                "writing_documentation",
                "decision_making",
                "confidential_data",
            ],
            "ai_usage": "weekly",
            "ai_comfort": 3,
            "concern_level": 3,
            "learning_hours_per_week": 6,
            "repetitive_hours_per_week": 8,
            "ai_policy_status": "limited",
            "career_goal": "Deliver reliable AI-assisted professional outcomes in my current field.",
            "biggest_concern": "Routine work may change faster than my skills develop.",
            "consent_professional_data": True,
        }
    )


def test_every_track_and_seniority_generates_valid_v2_report(settings) -> None:
    catalog = CatalogService(settings)
    planner = DeterministicCareerPlanner(catalog)
    generated = 0
    for track_index, track in enumerate(catalog.tracks):
        for seniority in SENIORITIES:
            profile = profile_for(track, seniority, track_index)
            report = planner.generate(profile)
            generated += 1
            assert len(report.task_map) >= 4
            assert {item.category for item in report.task_map} == {
                "automate",
                "accelerate",
                "human_led",
                "develop",
            }
            assert len(report.productivity_experiments) == 3
            assert 2 <= len(report.career_pathways) <= 3
            assert len(report.progress_metrics) >= 3
            assert len(report.roadmap) == 3
            assert len(report.tool_recommendations) >= 3
            assert len(report.resource_recommendations) >= 3
            assert all(item.tool_id in catalog.tool_ids for item in report.tool_recommendations)
            assert all(
                item.resource_id in catalog.resource_ids
                for item in report.resource_recommendations
            )
            assert all(item.minutes <= 240 for item in report.weekly_routine)
            assert (
                report.productivity_estimate.estimated_hours_reclaimed_per_week
                <= profile.repetitive_hours_per_week
            )
            assert all(
                pathway.track_id in {item["id"] for item in catalog.tracks}
                or pathway.track_id == "workflow-lead"
                for pathway in report.career_pathways
            )
    assert generated == 28 * 7


def test_randomized_profiles_remain_schema_valid(settings) -> None:
    catalog = CatalogService(settings)
    planner = DeterministicCareerPlanner(catalog)
    rng = random.Random(20260725)
    responsibilities = [
        "requirements",
        "testing",
        "client_communication",
        "research_analysis",
        "writing_documentation",
        "administration",
        "customer_service",
        "finance_budgeting",
        "teaching_training",
        "design_creative",
        "compliance_quality",
        "people_management",
        "decision_making",
        "confidential_data",
    ]
    for index in range(250):
        track = rng.choice(catalog.tracks)
        seniority = rng.choice(SENIORITIES)
        payload = profile_for(track, seniority, index).model_dump(mode="json")
        payload.update(
            {
                "years_experience": rng.randint(0, 40),
                "ai_usage": rng.choice(["never", "tried", "monthly", "weekly", "daily"]),
                "ai_comfort": rng.randint(1, 5),
                "concern_level": rng.randint(1, 5),
                "learning_hours_per_week": rng.randint(1, 25),
                "repetitive_hours_per_week": rng.uniform(0, 40),
                "ai_policy_status": rng.choice(
                    ["not_sure", "not_allowed", "limited", "approved", "personal_only"]
                ),
                "responsibilities": rng.sample(responsibilities, k=rng.randint(0, 8)),
            }
        )
        report = planner.generate(AssessmentInput.model_validate(payload))
        CareerReport.model_validate(report.model_dump())
        assert 0 <= report.scores.overall_readiness <= 100
        assert 0 <= report.scores.automation_exposure <= 100


def test_catalog_identifiers_scopes_and_links_are_valid(settings) -> None:
    catalog = CatalogService(settings)
    track_ids = {item["id"] for item in catalog.tracks}
    category_ids = {item["id"] for item in catalog.categories}
    assert len(track_ids) == 28
    assert len(category_ids) == 6

    for collection in (catalog.tracks, catalog.tools, catalog.resources):
        ids = [item["id"] for item in collection]
        assert len(ids) == len(set(ids))

    tool_names = [item["name"].strip().casefold() for item in catalog.tools]
    tool_urls = [item["url"].strip().casefold() for item in catalog.tools]
    resource_titles = [item["title"].strip().casefold() for item in catalog.resources]
    resource_urls = [item["url"].strip().casefold() for item in catalog.resources]
    assert len(tool_names) == len(set(tool_names))
    assert len(tool_urls) == len(set(tool_urls))
    assert len(resource_titles) == len(set(resource_titles))
    assert len(resource_urls) == len(set(resource_urls))

    assert all(item["url"].startswith("https://") for item in catalog.tools)
    assert all(item["url"].startswith("https://") for item in catalog.resources)

    for track in catalog.tracks:
        assert track["category"] in category_ids
        assert len(track["common_tasks"]) >= 3
        assert set(track["task_examples"]) == {
            "automate",
            "accelerate",
            "human_led",
            "develop",
        }
        assert len(track["starter_experiments"]) >= 3
        assert all(adjacent in track_ids for adjacent in track["adjacent_tracks"])
        for seniority in SENIORITIES:
            assert len(catalog.tools_for(track["id"], seniority)) >= 3
            assert len(catalog.resources_for(track["id"], seniority)) >= 3

    for item in [*catalog.tools, *catalog.resources]:
        assert set(item.get("category_ids", [])) <= category_ids
        assert set(item.get("track_ids", [])) <= track_ids | {"*"}


def test_career_catalog_is_complete_grouped_and_non_redundant(settings) -> None:
    catalog = CatalogService(settings)
    category_sequence: list[str] = []
    category_labels: dict[str, str] = {}
    narrative_fields = {
        "name": [],
        "audience": [],
        "why_people_feel_threatened": [],
        "advantage_shift": [],
        "portfolio.title": [],
        "portfolio.problem": [],
    }

    for track in catalog.tracks:
        category = track["category"]
        if not category_sequence or category_sequence[-1] != category:
            assert category not in category_sequence, "career sectors must be contiguous"
            category_sequence.append(category)
        category_labels.setdefault(category, track["category_label"])
        assert category_labels[category] == track["category_label"]

        assert len(track["common_tasks"]) == 6
        assert len(track["human_value"]) == 4
        assert len(track["preferred_tools"]) == 4
        assert len(track["preferred_resources"]) == 5
        assert len(track["starter_experiments"]) == 3
        assert len(track["adjacent_tracks"]) == 3
        assert len(set(track["adjacent_tracks"])) == 3
        assert track["id"] not in track["adjacent_tracks"]
        assert len(track["portfolio"]["deliverables"]) == 6
        assert len(track["portfolio"]["proof_metrics"]) == 5

        for values in (
            track["common_tasks"],
            track["human_value"],
            track["preferred_tools"],
            track["preferred_resources"],
            track["starter_experiments"],
            track["adjacent_tracks"],
            track["portfolio"]["deliverables"],
            track["portfolio"]["proof_metrics"],
        ):
            normalized = [str(value).strip().casefold() for value in values]
            assert len(normalized) == len(set(normalized))

        narrative_fields["name"].append(track["name"])
        narrative_fields["audience"].append(track["audience"])
        narrative_fields["why_people_feel_threatened"].append(
            track["why_people_feel_threatened"]
        )
        narrative_fields["advantage_shift"].append(track["advantage_shift"])
        narrative_fields["portfolio.title"].append(track["portfolio"]["title"])
        narrative_fields["portfolio.problem"].append(track["portfolio"]["problem"])

    assert category_sequence == EXPECTED_SECTOR_ORDER
    for field, values in narrative_fields.items():
        normalized = [value.strip().casefold() for value in values]
        assert len(normalized) == len(set(normalized)), f"duplicate {field} content"


def test_actionable_fallback_guidance_is_specific_to_each_career(settings) -> None:
    catalog = CatalogService(settings)
    planner = DeterministicCareerPlanner(catalog)
    signatures: dict[str, list[object]] = {
        "headline": [],
        "role_transition": [],
        "next_step": [],
        "experiments": [],
        "workplace": [],
        "roadmap": [],
        "weekly_routine": [],
        "task_explanations": [],
    }
    disclaimers: set[str] = set()
    privacy_rule_sets: set[tuple[str, ...]] = set()

    for index, track in enumerate(catalog.tracks):
        report = planner.generate(profile_for(track, "mid", index))
        first_tool = catalog.tool(report.tool_recommendations[0].tool_id)
        first_resource = catalog.resource(report.resource_recommendations[0].resource_id)

        assert track["name"] in report.headline
        assert track["starter_experiments"][0].rstrip(".") in report.next_step
        assert first_tool and first_tool["name"] in " ".join(report.roadmap[0].actions)
        assert first_resource and first_resource["title"] in " ".join(
            report.roadmap[0].actions
        )
        assert report.tool_recommendations[0].tool_id not in " ".join(
            report.roadmap[0].actions
        )
        assert report.resource_recommendations[0].resource_id not in " ".join(
            report.roadmap[0].actions
        )

        signatures["headline"].append(report.headline)
        signatures["role_transition"].append(report.role_transition)
        signatures["next_step"].append(report.next_step)
        signatures["experiments"].append(
            tuple(item.workflow for item in report.productivity_experiments)
        )
        signatures["workplace"].append(report.workplace_conversation.opening_message)
        signatures["roadmap"].append(
            tuple(
                (phase.title, phase.objective, tuple(phase.actions))
                for phase in report.roadmap
            )
        )
        signatures["weekly_routine"].append(
            tuple((item.activity, item.outcome) for item in report.weekly_routine)
        )
        signatures["task_explanations"].append(
            tuple((item.why, item.first_action) for item in report.task_map)
        )
        disclaimers.add(report.disclaimer)
        privacy_rule_sets.add(tuple(report.privacy_rules))

    for name, values in signatures.items():
        assert len(values) == len(set(values)) == len(catalog.tracks), (
            f"actionable report section {name} is repeated across career tracks"
        )

    # These are deliberately standardized safety controls, not duplicated career content.
    assert len(disclaimers) == 1
    assert 1 <= len(privacy_rule_sets) <= 3


def test_v1_saved_report_is_migrated_when_opened_in_v2(settings) -> None:
    catalog = CatalogService(settings)
    planner = DeterministicCareerPlanner(catalog)
    current = planner.generate(profile_for(catalog.track("software-developer")))
    legacy = current.model_dump(mode="json")
    for field in (
        "productivity_estimate",
        "productivity_experiments",
        "career_pathways",
        "workplace_conversation",
        "progress_metrics",
    ):
        legacy.pop(field)

    reopened = CareerReport.model_validate(legacy)
    assert reopened.productivity_estimate.estimated_hours_reclaimed_per_week == 0
    assert len(reopened.productivity_experiments) == 3
    assert len(reopened.career_pathways) == 2
    assert len(reopened.workplace_conversation.approval_questions) == 3
    assert reopened.progress_metrics == [
        "Cycle time",
        "Quality or error rate",
        "Human review corrections",
    ]
