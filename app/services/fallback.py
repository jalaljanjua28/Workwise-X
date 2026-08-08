from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.models import (
    AIPolicyStatus,
    AIUsage,
    AssessmentInput,
    CareerPathway,
    CareerReport,
    PortfolioProject,
    ProductivityEstimate,
    ProductivityExperiment,
    ResourceRecommendation,
    RoadmapPhase,
    ScoreCard,
    TaskMapItem,
    ToolRecommendation,
    WeeklyRoutineItem,
    WorkplaceConversationPlan,
    WorkSetting,
)
from app.services.catalog import CatalogService


def _clamp(value: float, low: int = 0, high: int = 100) -> int:
    return max(low, min(high, round(value)))


def _contains(text: str, phrases: Iterable[str]) -> bool:
    lowered = text.casefold()
    return any(str(phrase).casefold() in lowered for phrase in phrases)


def _unique(items: Iterable[str], limit: int | None = None) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in items:
        item = re.sub(r"\s+", " ", str(raw)).strip()
        if not item or item.casefold() in seen:
            continue
        seen.add(item.casefold())
        result.append(item)
        if limit and len(result) >= limit:
            break
    return result


def _lower_clause(value: str, fallback: str) -> str:
    """Normalize a catalog sentence for use inside a longer sentence."""
    clause = re.sub(r"\s+", " ", str(value or fallback)).strip().rstrip(".")
    if not clause:
        clause = fallback
    return clause[0].lower() + clause[1:]


class DeterministicCareerPlanner:
    """Cross-profession planning engine used with or without an OpenAI key.

    It is intentionally transparent and conservative. The engine uses the
    reviewed career catalog, the user's real tasks and simple coaching
    indicators. It does not claim to predict employment outcomes.
    """

    AUTOMATE = (
        "data entry",
        "format",
        "transcribe",
        "transcription",
        "schedule",
        "boilerplate",
        "copy and paste",
        "template",
        "routine email",
        "basic documentation",
        "first draft",
        "tag records",
        "categorize",
        "rename files",
        "meeting notes",
        "simple summary",
        "repetitive",
    )
    HUMAN_LED = (
        "approve",
        "decision",
        "strategy",
        "negotiate",
        "counsel",
        "legal advice",
        "clinical",
        "diagnose",
        "safety",
        "compliance",
        "privacy",
        "confidential",
        "stakeholder",
        "client",
        "lead",
        "mentor",
        "hire",
        "performance review",
        "conflict",
        "accountable",
        "sign off",
        "risk acceptance",
        "architecture",
        "production",
    )
    DEVELOP = (
        "learn",
        "strengthen",
        "improve skill",
        "governance",
        "verification",
        "quality control",
        "measurement",
        "system design",
        "data literacy",
        "prompt design",
        "automation design",
        "accessibility",
        "security",
        "observability",
    )

    JUDGMENT_RESPONSIBILITIES = {
        "requirements",
        "architecture",
        "testing",
        "security",
        "deployment",
        "production_support",
        "client_communication",
        "product_decisions",
        "data_handling",
        "team_leadership",
        "research_analysis",
        "customer_service",
        "finance_budgeting",
        "teaching_training",
        "compliance_quality",
        "people_management",
        "decision_making",
        "confidential_data",
        "vendor_management",
    }

    def __init__(self, catalog: CatalogService) -> None:
        self.catalog = catalog

    def generate(self, profile: AssessmentInput) -> CareerReport:
        track = self.catalog.track(profile.track_id)
        tools = self._tools(profile, track)
        resources = self._resources(profile, track)
        productivity = self._productivity_estimate(profile, track)
        project = self._portfolio_project(profile, track)
        experiments = self._experiments(profile, track, productivity)
        pathways = self._career_pathways(track)
        advantage_shift = str(
            track.get(
                "advantage_shift",
                "Move toward supervised outcomes, stronger verification and accountable professional judgment.",
            )
        ).strip()
        accelerate_example = _lower_clause(
            track.get("task_examples", {}).get("accelerate", "accelerate a reviewable task"),
            "accelerate a reviewable task",
        )
        human_led_example = _lower_clause(
            track.get("task_examples", {}).get("human_led", "own the final professional decision"),
            "own the final professional decision",
        )

        return CareerReport(
            headline=f"{track['name']}: {advantage_shift.rstrip('.')}",
            reassurance=(
                f"Your {profile.years_experience} years of experience, understanding of "
                f"{profile.industry}, and knowledge of how work is actually completed are not erased by AI. "
                "They become more valuable when you can direct an assistant, detect weak output and remain accountable for the result."
            ),
            reality_check=(
                f"{track.get('why_people_feel_threatened', 'Routine information work is becoming faster.')} "
                f"The practical response is to {track.get('advantage_shift', 'move toward supervised outcomes and stronger judgment').rstrip('.').lower()}. "
                "This is a task transition, not a scientifically certain prediction about your job."
            ),
            role_transition=(
                f"{profile.role_title} → AI-enabled {track['name']} who uses AI to "
                f"{accelerate_example} while retaining human ownership of “{track.get('task_examples', {}).get('human_led', 'the final professional decision')}”"
            ),
            scores=self._scores(profile, track),
            task_map=self._task_map(profile, track),
            existing_strengths=self._strengths(profile, track),
            priority_skill_gaps=self._gaps(profile, track),
            productivity_estimate=productivity,
            productivity_experiments=experiments,
            career_pathways=pathways,
            workplace_conversation=self._workplace_conversation(profile, track),
            roadmap=self._roadmap(profile, track, tools, resources, project),
            tool_recommendations=tools,
            resource_recommendations=resources,
            portfolio_project=project,
            progress_metrics=_unique(track.get("portfolio", {}).get("proof_metrics", []), 6)[
                :6
            ]
            or ["Cycle time", "Quality", "Human review corrections"],
            weekly_routine=self._weekly_routine(
                profile.learning_hours_per_week,
                track,
                tools,
                resources,
            ),
            privacy_rules=self._privacy_rules(profile, track),
            next_step=self._next_step(track, tools),
            disclaimer=(
                "This report provides educational career and productivity guidance. Its scores and time estimates are coaching indicators, "
                "not validated probabilities, guarantees of job security, legal advice, financial advice, clinical advice or employer approval."
            ),
        )

    def _scores(self, profile: AssessmentInput, track: dict[str, Any]) -> ScoreCard:
        usage_points = {
            AIUsage.never: 8,
            AIUsage.tried: 24,
            AIUsage.monthly: 40,
            AIUsage.weekly: 62,
            AIUsage.daily: 78,
        }[profile.ai_usage]
        selected = {item.value for item in profile.responsibilities}
        judgment_count = len(selected & self.JUDGMENT_RESPONSIBILITIES)
        seniority_bonus = {
            "student": 0,
            "junior": 4,
            "mid": 10,
            "senior": 17,
            "lead": 22,
            "manager": 24,
            "founder": 24,
        }[profile.seniority.value]
        junior_adjustment = {
            "student": 8,
            "junior": 7,
            "mid": 2,
            "senior": -4,
            "lead": -8,
            "manager": -10,
            "founder": -7,
        }[profile.seniority.value]
        policy_bonus = {
            AIPolicyStatus.approved: 8,
            AIPolicyStatus.limited: 3,
            AIPolicyStatus.personal_only: 0,
            AIPolicyStatus.not_sure: -3,
            AIPolicyStatus.not_allowed: -10,
        }[profile.ai_policy_status]

        learning = _clamp(
            20 + profile.learning_hours_per_week * 5 + profile.ai_comfort * 6
        )
        verification = _clamp(
            20 + judgment_count * 6 + seniority_bonus + usage_points * 0.18
        )
        human = _clamp(
            38
            + judgment_count * 4.5
            + seniority_bonus
            + profile.years_experience * 1.1
        )
        exposure = _clamp(float(track.get("exposure_base", 62)) + junior_adjustment)
        opportunity = _clamp(
            62
            + (100 - usage_points) * 0.14
            + profile.concern_level * 2
            + min(10, profile.repetitive_hours_per_week * 0.8)
        )
        readiness = _clamp(
            usage_points * 0.26
            + learning * 0.24
            + verification * 0.25
            + human * 0.20
            + policy_bonus
        )
        return ScoreCard(
            overall_readiness=readiness,
            automation_exposure=exposure,
            augmentation_opportunity=opportunity,
            human_advantage=human,
            learning_momentum=learning,
            verification_judgment=verification,
        )

    def _category(self, task: str, track: dict[str, Any]) -> str:
        keywords = track.get("task_keywords", {})
        human = list(self.HUMAN_LED) + list(keywords.get("human_led", []))
        develop = list(self.DEVELOP) + list(keywords.get("develop", []))
        automate = list(self.AUTOMATE) + list(keywords.get("automate", []))
        if _contains(task, human):
            return "human_led"
        if _contains(task, develop):
            return "develop"
        if _contains(task, automate):
            return "automate"
        return "accelerate"

    @staticmethod
    def _task_item(
        task: str,
        category: str,
        track: dict[str, Any],
    ) -> TaskMapItem:
        track_name = str(track["name"])
        examples = track.get("task_examples", {})
        proof_metric = str(
            (track.get("portfolio", {}).get("proof_metrics") or ["quality"])[0]
        )
        human_led_example = str(
            examples.get("human_led", "Own the final professional decision")
        ).rstrip(".")
        develop_example = str(
            examples.get("develop", "Strengthen verification and professional judgment")
        ).rstrip(".")
        advantage_shift = str(
            track.get("advantage_shift", "Move toward supervised professional outcomes")
        ).rstrip(".")
        messages: dict[str, tuple[str, str]] = {
            "automate": (
                f"In {track_name}, “{task}” has a repeatable structure that may suit a constrained first draft or routine transformation.",
                f"Use a non-sensitive example, define the required format, then verify {proof_metric.lower()} before approving the result for reuse.",
            ),
            "accelerate": (
                f"AI may shorten “{task}” for a {track_name}, but it does not know the full professional context or downstream consequences.",
                f"Compare an AI-assisted attempt with your normal method and record time, corrections and {proof_metric.lower()}.",
            ),
            "human_led": (
                f"“{task}” overlaps with the human-led {track_name} responsibility “{human_led_example}” and therefore requires accountable judgment.",
                "Use AI only for options, preparation or a checklist; verify the evidence and document the named human decision.",
            ),
            "develop": (
                f"This capability supports the {track_name} shift described in the plan: “{advantage_shift}.”",
                f"Turn “{develop_example}” into one measurable learning objective and demonstrate it in the 90-day portfolio project.",
            ),
        }
        why, action = messages[category]
        return TaskMapItem(task=task, category=category, why=why, first_action=action)

    def _task_map(
        self, profile: AssessmentInput, track: dict[str, Any]
    ) -> list[TaskMapItem]:
        items: list[TaskMapItem] = []
        seen: set[str] = set()
        for task in profile.daily_tasks:
            key = task.casefold()
            if key not in seen:
                seen.add(key)
                items.append(
                    self._task_item(task, self._category(task, track), track)
                )

        categories = {item.category for item in items}
        examples = track.get("task_examples", {})
        for category in ("automate", "accelerate", "human_led", "develop"):
            task = examples.get(category)
            if not task:
                continue
            if category not in categories or len(items) < 6:
                if task.casefold() not in seen:
                    items.append(self._task_item(task, category, track))
                    seen.add(task.casefold())
                    categories.add(category)
            if len(items) >= 10 and len(categories) == 4:
                break
        return items[:15]

    def _strengths(
        self, profile: AssessmentInput, track: dict[str, Any]
    ) -> list[str]:
        strengths: list[str] = [
            (
                f"{profile.years_experience} years of accumulated context in {profile.industry}; "
                "AI does not automatically possess that lived organizational and professional knowledge."
            ),
        ]
        strengths.extend(
            f"Human advantage: {value}." for value in track.get("human_value", [])[:3]
        )
        if profile.languages_frameworks:
            strengths.append(
                "Existing fluency with "
                + ", ".join(profile.languages_frameworks[:4])
                + " gives you concrete standards against which to judge AI output."
            )
        if profile.responsibilities:
            readable = profile.responsibilities[0].value.replace("_", " ")
            strengths.append(
                f"You already carry responsibility for {readable}, which supports higher-value supervision and accountability."
            )
        if profile.learning_hours_per_week >= 4:
            strengths.append(
                f"You can dedicate {profile.learning_hours_per_week} focused hours each week—enough for a disciplined learn–apply–measure cycle."
            )
        return _unique(strengths, 8)[:8]

    def _gaps(self, profile: AssessmentInput, track: dict[str, Any]) -> list[str]:
        examples = track.get("task_examples", {})
        metrics = list(track.get("portfolio", {}).get("proof_metrics", []))
        metric_text = ", ".join(str(item).lower() for item in metrics[:3]) or (
            "cycle time, quality and human corrections"
        )
        gaps = [
            (
                f"Translate {track['name'].lower()} work such as “{examples.get('accelerate', 'a repeated professional task')}” "
                "into clear context, constraints, examples, acceptance criteria and a required output format."
            ),
            (
                f"Verify output connected to “{examples.get('human_led', 'the final professional decision')}” "
                "against authoritative sources, professional standards and real-world edge cases."
            ),
            f"Measure {metric_text} instead of relying on a subjective feeling of productivity.",
            examples.get(
                "develop",
                "Build deeper domain and quality-control skills that remain valuable when first drafts become cheaper.",
            ),
        ]
        if profile.ai_policy_status == AIPolicyStatus.not_sure:
            gaps.append(
                "Clarify employer or client policy, approved accounts and prohibited data before applying AI to real work."
            )
        elif profile.ai_policy_status == AIPolicyStatus.not_allowed:
            gaps.append(
                "Separate personal learning with synthetic examples from workplace use until policy explicitly changes."
            )
        elif profile.ai_policy_status == AIPolicyStatus.limited:
            gaps.append(
                "Document exactly which tasks, data types and review steps are permitted under the limited policy."
            )
        if profile.ai_usage in {AIUsage.never, AIUsage.tried}:
            gaps.append(
                "Build basic AI literacy: what the tool can do, where it fabricates or omits information, and how to challenge its result."
            )
        return _unique(gaps, 8)[:8]

    def _tools(
        self, profile: AssessmentInput, track: dict[str, Any]
    ) -> list[ToolRecommendation]:
        available = self.catalog.tools_for(profile.track_id, profile.seniority)
        by_id = {item["id"]: item for item in available}
        ordered_ids = list(track.get("preferred_tools", [])) + [
            item["id"] for item in available
        ]
        chosen: list[dict[str, Any]] = []
        seen: set[str] = set()
        for tool_id in ordered_ids:
            item = by_id.get(tool_id)
            if not item or tool_id in seen:
                continue
            seen.add(tool_id)
            chosen.append(item)
            if len(chosen) >= 4:
                break
        return [
            ToolRecommendation(
                tool_id=item["id"],
                use_case="; ".join(item.get("best_for", [])[:2])
                or f"A supervised {item.get('kind', 'AI')} workflow.",
                first_experiment=item.get(
                    "first_step",
                    "Try one non-sensitive repeated task and compare it with the manual baseline.",
                ),
                caution=item.get(
                    "privacy_note",
                    "Use only approved data and review every professional output.",
                ),
            )
            for item in chosen
        ]

    def _resources(
        self, profile: AssessmentInput, track: dict[str, Any]
    ) -> list[ResourceRecommendation]:
        available = self.catalog.resources_for(profile.track_id, profile.seniority)
        by_id = {item["id"]: item for item in available}
        ordered_ids = list(track.get("preferred_resources", [])) + [
            item["id"] for item in available
        ]
        chosen: list[dict[str, Any]] = []
        seen: set[str] = set()
        for resource_id in ordered_ids:
            item = by_id.get(resource_id)
            if not item or resource_id in seen:
                continue
            seen.add(resource_id)
            chosen.append(item)
            if len(chosen) >= 5:
                break
        return [
            ResourceRecommendation(
                resource_id=item["id"],
                reason=item.get(
                    "outcome", "Build a practical, responsible AI-assisted work skill."
                ),
                completion_target=(
                    f"Complete the sections relevant to your first experiment during the 90-day plan; "
                    f"listed commitment: {item.get('duration', 'self-paced')}."
                ),
            )
            for item in chosen
        ]

    def _productivity_estimate(
        self,
        profile: AssessmentInput,
        track: dict[str, Any],
    ) -> ProductivityEstimate:
        usage_bonus = {
            AIUsage.never: 0,
            AIUsage.tried: 2,
            AIUsage.monthly: 4,
            AIUsage.weekly: 7,
            AIUsage.daily: 9,
        }[profile.ai_usage]
        rate = 8 + profile.ai_comfort * 2 + usage_bonus
        policy_warning = ""
        if profile.ai_policy_status == AIPolicyStatus.not_allowed:
            rate = 0
            policy_warning = " Workplace use is currently marked not allowed, so the estimate is set to zero until policy changes."
        elif profile.ai_policy_status in {
            AIPolicyStatus.not_sure,
            AIPolicyStatus.personal_only,
        }:
            rate = min(rate, 12)
            policy_warning = " The estimate is capped because workplace approval is uncertain or limited to personal use."
        elif profile.ai_policy_status == AIPolicyStatus.limited:
            rate = min(rate, 18)
            policy_warning = " The estimate assumes only approved, low-risk tasks are included."
        rate = _clamp(rate, 0, 30)
        weekly = round(profile.repetitive_hours_per_week * rate / 100, 2)
        yearly = round(weekly * 46, 1)
        proof_metric = str(
            (track.get("portfolio", {}).get("proof_metrics") or ["quality"])[0]
        ).lower()
        return ProductivityEstimate(
            baseline_repetitive_hours_per_week=round(
                profile.repetitive_hours_per_week, 1
            ),
            conservative_savings_rate_percent=rate,
            estimated_hours_reclaimed_per_week=weekly,
            estimated_hours_reclaimed_per_year=yearly,
            assumptions=(
                f"Planning estimate for {track['name']} based on the user's self-reported repetitive hours, current AI experience, comfort and policy status; "
                "it assumes 46 working weeks and equal-or-better quality after human review."
            ),
            warning=(
                f"This {track['name'].lower()} estimate is not a guaranteed saving. Baseline a real task, track {proof_metric}, "
                "and count review, correction and rework time before claiming value."
                + policy_warning
            ),
        )

    def _experiments(
        self,
        profile: AssessmentInput,
        track: dict[str, Any],
        estimate: ProductivityEstimate,
    ) -> list[ProductivityExperiment]:
        starters = list(track.get("starter_experiments", []))
        while len(starters) < 3:
            starters.append(
                "Compare one repeated task before and after a constrained AI-assisted draft"
            )
        proof = list(track.get("portfolio", {}).get("proof_metrics", [])) or [
            "Cycle time",
            "Quality",
            "Human corrections",
        ]
        shares = (0.40, 0.35, 0.25)
        regulated = track.get("category") == "regulated-services"
        human_led_example = str(
            track.get("task_examples", {}).get(
                "human_led", "the final professional decision"
            )
        ).rstrip(".")
        result: list[ProductivityExperiment] = []
        for index, task in enumerate(starters[:3]):
            metric = str(proof[index % len(proof)])
            guardrail = (
                f"For {track['name']}, use synthetic or de-identified information, verify against authoritative sources, "
                f"and obtain qualified human approval before the output affects “{human_led_example}”."
                if regulated
                else (
                    f"For {track['name']}, use only approved, non-confidential information and require human review "
                    f"before the output affects “{human_led_example}” or another person or business process."
                )
            )
            result.append(
                ProductivityExperiment(
                    task=task,
                    workflow=(
                        f"Record how you currently complete “{task}” → give an approved assistant the relevant {track['name'].lower()} "
                        "context, constraints and quality checklist → review and correct the draft → record the final result."
                    ),
                    baseline_measure=(
                        f"For “{task}”, measure elapsed time, active work time, errors, corrections, review effort and the current {metric.lower()}."
                    ),
                    guardrail=guardrail,
                    success_metric=(
                        f"Track {metric.lower()} and accept the workflow only when final quality is equal or better after human review."
                    ),
                    estimated_weekly_hours_reclaimed=round(
                        estimate.estimated_hours_reclaimed_per_week * shares[index], 2
                    ),
                )
            )
        return result

    @staticmethod
    def _as_infinitive(statement: str) -> str:
        """Turn a catalog recommendation into a readable infinitive clause."""
        clause = re.sub(r"\s+", " ", str(statement)).strip().rstrip(".")
        if not clause:
            return "to strengthen judgment and supervised delivery"
        if clause.casefold().startswith("to "):
            return clause
        return "to " + clause[0].lower() + clause[1:]

    def _career_pathways(self, track: dict[str, Any]) -> list[CareerPathway]:
        pathways: list[CareerPathway] = []
        for adjacent_id in track.get("adjacent_tracks", [])[:3]:
            if not self.catalog.has_track(adjacent_id):
                continue
            adjacent = self.catalog.track(adjacent_id)
            skills = _unique(
                list(adjacent.get("human_value", [])[:3])
                + list(adjacent.get("common_tasks", [])[:1]),
                4,
            )
            while len(skills) < 2:
                skills.append("AI workflow verification")
            portfolio_title = adjacent.get("portfolio", {}).get(
                "title", f"{adjacent['name']} case study"
            )
            pathways.append(
                CareerPathway(
                    track_id=adjacent_id,
                    title=adjacent["name"],
                    why_it_fits=(
                        "It builds on your current domain context. In that pathway, the advantage is "
                        + self._as_infinitive(
                            adjacent.get(
                                "advantage_shift",
                                "Strengthen judgment and supervised delivery.",
                            )
                        )
                        + "."
                    ),
                    skills_to_add=skills[:5],
                    first_evidence=(
                        f"Complete a small version of the adjacent track's portfolio: {portfolio_title}."
                    ),
                )
            )
        if len(pathways) < 2:
            pathways.extend(
                [
                    CareerPathway(
                        track_id=track["id"],
                        title=f"AI-enabled {track['name']}",
                        why_it_fits="It compounds your existing professional context rather than forcing an unnecessary career reset.",
                        skills_to_add=[
                            "AI workflow design",
                            "Quality verification and measurement",
                        ],
                        first_evidence="Document one repeatable workflow with before-and-after evidence.",
                    ),
                    CareerPathway(
                        track_id="workflow-lead",
                        title="AI Workflow and Quality Lead",
                        why_it_fits="Teams need people who can identify safe use cases, set controls and review outcomes across a process.",
                        skills_to_add=["Process design", "Governance and facilitation"],
                        first_evidence="Write a low-risk pilot proposal with a quality scorecard.",
                    ),
                ]
            )
        return pathways[:3]

    def _workplace_conversation(
        self, profile: AssessmentInput, track: dict[str, Any]
    ) -> WorkplaceConversationPlan:
        audience = {
            WorkSetting.employee: "manager or AI-policy owner",
            WorkSetting.freelancer: "client",
            WorkSetting.business_owner: "team, vendors or data-protection adviser",
            WorkSetting.student: "instructor or institution",
            WorkSetting.job_seeker: "mentor or prospective employer",
        }[profile.work_setting]
        first_task = str(
            (track.get("starter_experiments") or ["one non-sensitive repeated task"])[
                0
            ]
        ).rstrip(".")
        proof_metric = str(
            (track.get("portfolio", {}).get("proof_metrics") or ["quality"])[0]
        )
        human_led_example = str(
            track.get("task_examples", {}).get(
                "human_led", "the final professional decision"
            )
        ).rstrip(".")
        opening = (
            f"I would like to run a two-week, low-risk {track['name']} pilot focused on “{first_task}.” "
            f"I will use approved data, keep the responsibility “{human_led_example}” human-led, and report {proof_metric.lower()} and human-correction effort—not just speed."
        )
        questions = [
            f"Which tools, accounts and integrations are approved for the pilot “{first_task}”?",
            f"Which {track['name'].lower()} information, source material or identifiers must never be entered or processed?",
            f"Who must review or sign off when the work touches “{human_led_example}”?",
            f"What minimum threshold for {proof_metric.lower()} should the pilot meet before it is repeated?",
            "Who should approve the pilot, and how should an error, privacy concern or other incident be escalated?",
        ]
        if profile.ai_policy_status == AIPolicyStatus.not_allowed:
            questions.insert(
                0,
                "Is personal learning with synthetic examples permitted even though workplace use is currently prohibited?",
            )
        boundaries = [
            "No credentials, personal records, client secrets or proprietary material in an unapproved service",
            f"A named human remains accountable for “{human_led_example}” and any consequential {track['name'].lower()} decision",
            f"A written baseline for {proof_metric.lower()} and a quality checklist before “{first_task}” begins",
            "Stop the pilot if errors, bias, privacy risk or review effort outweigh the benefit",
        ]
        pilot = (
            f"Ask the {audience} to approve “{first_task}” as a two-week experiment using non-sensitive information, "
            f"a before-and-after {proof_metric.lower()} scorecard, and a documented keep, revise or stop decision."
        )
        return WorkplaceConversationPlan(
            opening_message=opening,
            approval_questions=questions[:6],
            boundaries=boundaries[:6],
            pilot_request=pilot,
        )

    def _roadmap(
        self,
        profile: AssessmentInput,
        track: dict[str, Any],
        tools: list[ToolRecommendation],
        resources: list[ResourceRecommendation],
        project: PortfolioProject,
    ) -> list[RoadmapPhase]:
        primary_tool_id = tools[0].tool_id if tools else ""
        primary_tool_item = self.catalog.tool(primary_tool_id) if primary_tool_id else None
        primary_tool = (
            str(primary_tool_item.get("name"))
            if primary_tool_item
            else "an approved AI assistant"
        )
        first_resource_id = resources[0].resource_id if resources else ""
        first_resource_item = (
            self.catalog.resource(first_resource_id) if first_resource_id else None
        )
        first_resource = (
            str(first_resource_item.get("title"))
            if first_resource_item
            else "an AI literacy guide"
        )
        starters = list(
            track.get("starter_experiments", ["one repeated non-sensitive task"])
        )
        while len(starters) < 3:
            starters.append(starters[0])
        first_task = str(starters[0]).rstrip(".")
        second_task = str(starters[1]).rstrip(".")
        third_task = str(starters[2]).rstrip(".")
        examples = track.get("task_examples", {})
        human_led_example = str(
            examples.get("human_led", "the final professional decision")
        ).rstrip(".")
        develop_example = str(
            examples.get("develop", "strengthen verification and professional judgment")
        ).rstrip(".")
        advantage_shift = str(
            track.get("advantage_shift", "Move toward supervised professional outcomes")
        ).rstrip(".")
        proof_metrics = list(track.get("portfolio", {}).get("proof_metrics", [])) or [
            "Cycle time",
            "Quality",
            "Human corrections",
        ]
        primary_metric = str(proof_metrics[0])
        secondary_metric = str(proof_metrics[1 % len(proof_metrics)])
        first_deliverable = (
            project.deliverables[0]
            if project.deliverables
            else "A reviewed professional deliverable"
        )
        hours_30 = _clamp(profile.learning_hours_per_week * 4, 6, 60)
        hours_60 = _clamp(profile.learning_hours_per_week * 4, 8, 70)
        hours_90 = _clamp(profile.learning_hours_per_week * 4, 10, 80)
        return [
            RoadmapPhase(
                period="Days 1–30",
                title=f"Baseline a safe {track['name']} experiment",
                objective=(
                    f"Establish a trustworthy baseline for “{first_task}” and begin this professional shift: "
                    f"{advantage_shift}."
                ),
                actions=[
                    f"Complete the sections of {first_resource} needed for “{first_task}” and summarize the relevant limitations in your own words.",
                    f"Confirm the policy, approved accounts, prohibited data and required review for {track['name'].lower()} work.",
                    f"Baseline this experiment: {first_task}.",
                    f"Use {primary_tool} with explicit context, constraints, examples and a checklist tied to {primary_metric.lower()}.",
                    f"Record total time, errors, human corrections and whether {primary_metric.lower()} was equal or better.",
                ],
                proof_of_progress=(
                    f"A before-and-after {track['name'].lower()} experiment with the baseline, workflow, review record, corrections and measured {primary_metric.lower()}."
                ),
                estimated_hours=hours_30,
            ),
            RoadmapPhase(
                period="Days 31–60",
                title=f"Turn the {track['name']} pilot into a repeatable workflow",
                objective=(
                    f"Move beyond one-off prompting by building a process for “{second_task}” that another person can review and repeat safely."
                ),
                actions=[
                    f"Create a reusable template for “{second_task}” covering purpose, context, sources, constraints, output format and acceptance criteria.",
                    f"Apply the same structure to “{third_task}” and record where it fails or needs more {track['name'].lower()} context.",
                    f"Build a verification checklist around {secondary_metric.lower()} and the human-led responsibility “{human_led_example}.”",
                    f"Keep a decision log showing what {primary_tool} proposed, what you changed or rejected and why.",
                    f"Ask a colleague, manager, client, instructor or mentor to review the deliverable “{first_deliverable}.”",
                ],
                proof_of_progress=(
                    f"A documented {track['name'].lower()} workflow used on at least two tasks, with {secondary_metric.lower()} evidence, exception handling and a clear approval point."
                ),
                estimated_hours=hours_60,
            ),
            RoadmapPhase(
                period="Days 61–90",
                title=f"Prove higher-value {track['name']} outcomes",
                objective=(
                    f"Complete “{project.title}” and show measurable progress on “{develop_example}” rather than merely demonstrating tool use."
                ),
                actions=[
                    f"Complete the portfolio project: {project.title}.",
                    f"Document the problem, stakeholders, constraints and where judgment about “{human_led_example}” changed the outcome.",
                    f"Review privacy, bias, safety, compliance and failure modes relevant to {track['name'].lower()} work.",
                    f"Summarize {primary_metric.lower()}, {secondary_metric.lower()}, review effort, remaining limitations and conditions under which the workflow should not be used.",
                    f"Translate the evidence into a résumé bullet, development goal, proposal or case study aligned with this goal: {profile.career_goal}",
                ],
                proof_of_progress=(
                    f"A reproducible {track['name'].lower()} case study with deliverables, measured results, human-review evidence and explicit limitations."
                ),
                estimated_hours=hours_90,
            ),
        ]

    def _portfolio_project(
        self, profile: AssessmentInput, track: dict[str, Any]
    ) -> PortfolioProject:
        portfolio = track.get("portfolio", {})
        deliverables = _unique(portfolio.get("deliverables", []), 8)
        while len(deliverables) < 3:
            deliverables.append("Before-and-after evidence with a human review record")
        review = [
            "Can you explain the source, assumptions and important decisions behind the final result?",
            "Was the output checked against an authoritative source, standard, calculation, test or real stakeholder requirement?",
            "Were credentials, confidential information, personal records and proprietary identifiers excluded or handled only in an approved system?",
            "Did a named human review the high-consequence decisions, exceptions and failure modes?",
            "Does the final outcome solve the original problem rather than merely look polished or plausible?",
        ]
        category = track.get("category")
        if category == "regulated-services":
            review[-1] = (
                "Was the result reviewed by an appropriately qualified person before it affected a legal, healthcare, financial or regulated process?"
            )
        elif category == "technology-data":
            review.append(
                "Were security, data quality, edge cases and operational failure paths tested?"
            )
        elif category == "creative-communication":
            review.append(
                "Were originality, licensing, attribution, brand fit and audience harm reviewed?"
            )
        safe_goal = re.sub(r"\s+", " ", profile.career_goal).strip()
        return PortfolioProject(
            title=portfolio.get(
                "title", f"AI-supervised {track['name']} delivery case study"
            ),
            problem=(
                f"{portfolio.get('problem', 'Improve one real professional workflow safely and measurably.')} "
                f"Connect it to this goal: {safe_goal}"
            ),
            deliverables=deliverables[:8],
            human_review_checklist=review[:8],
            evidence_of_value=(
                "Compare the original and AI-assisted process using "
                + ", ".join(
                    str(metric).lower()
                    for metric in portfolio.get(
                        "proof_metrics",
                        ["cycle time", "quality", "human corrections"],
                    )[:5]
                )
                + ". Include review and rework time, not only generation speed."
            ),
        )

    def _weekly_routine(
        self,
        hours: int,
        track: dict[str, Any],
        tools: list[ToolRecommendation],
        resources: list[ResourceRecommendation],
    ) -> list[WeeklyRoutineItem]:
        total_minutes = max(60, hours * 60)
        primary_tool_id = tools[0].tool_id if tools else ""
        primary_tool_item = self.catalog.tool(primary_tool_id) if primary_tool_id else None
        primary_tool = (
            str(primary_tool_item.get("name"))
            if primary_tool_item
            else "an approved AI assistant"
        )
        first_resource_id = resources[0].resource_id if resources else ""
        first_resource_item = (
            self.catalog.resource(first_resource_id) if first_resource_id else None
        )
        first_resource = (
            str(first_resource_item.get("title"))
            if first_resource_item
            else "a selected AI literacy resource"
        )
        first_task = str(
            (track.get("starter_experiments") or ["one repeated task"])[0]
        ).rstrip(".")
        proof_metric = str(
            (track.get("portfolio", {}).get("proof_metrics") or ["quality"])[0]
        )
        human_value = str(
            (track.get("human_value") or ["professional judgment"])[0]
        ).rstrip(".")
        develop_example = str(
            track.get("task_examples", {}).get(
                "develop", "Strengthen verification and professional judgment"
            )
        ).rstrip(".")
        blocks = [
            (
                "Learning block",
                0.20,
                f"One {track['name']} concept or limitation is explained in your own words and linked to “{develop_example}.”",
            ),
            (
                "Workflow block",
                0.38,
                f"A reviewable part of “{first_task}” or the {track['name']} portfolio is completed.",
            ),
            (
                "Verification block",
                0.26,
                f"The result is checked for {proof_metric.lower()}, relevant standards, edge cases and the human advantage “{human_value}.”",
            ),
            (
                "Reflection block",
                0.16,
                f"Time, {proof_metric.lower()}, corrections, rejected suggestions and the next {track['name'].lower()} adjustment are recorded.",
            ),
        ]
        activities = {
            "Learning block": f"Study the relevant part of {first_resource} and connect it to “{develop_example}” without copying blindly.",
            "Workflow block": f"Use {primary_tool} to advance “{first_task}” with approved data, explicit constraints and a small reviewable scope.",
            "Verification block": f"Challenge the {track['name'].lower()} result using authoritative sources, professional checks and the metric {proof_metric.lower()}.",
            "Reflection block": f"Update the {track['name']} evidence log and decide what to keep, revise or stop next week.",
        }
        routine: list[WeeklyRoutineItem] = []
        for name, fraction, outcome in blocks:
            minutes = min(
                240, max(15, round((total_minutes * fraction) / 5) * 5)
            )
            routine.append(
                WeeklyRoutineItem(
                    day_or_block=name,
                    activity=activities[name],
                    minutes=minutes,
                    outcome=outcome,
                )
            )
        return routine

    def _next_step(
        self,
        track: dict[str, Any],
        tools: list[ToolRecommendation],
    ) -> str:
        first_task = str(
            (track.get("starter_experiments") or ["one repeated non-sensitive task"])[
                0
            ]
        ).rstrip(".")
        proof_metric = str(
            (track.get("portfolio", {}).get("proof_metrics") or ["quality"])[0]
        )
        primary_tool_id = tools[0].tool_id if tools else ""
        primary_tool_item = self.catalog.tool(primary_tool_id) if primary_tool_id else None
        primary_tool = (
            str(primary_tool_item.get("name"))
            if primary_tool_item
            else "one approved AI assistant"
        )
        return (
            f"Begin with “{first_task}.” Record the current {proof_metric.lower()}, confirm that {primary_tool} and the data are approved, "
            "then run one non-sensitive attempt and make a documented keep, revise or stop decision after human review."
        )

    @staticmethod
    def _privacy_rules(
        profile: AssessmentInput, track: dict[str, Any]
    ) -> list[str]:
        rules = [
            "Do not enter employer secrets, client records, credentials, personal identifiers, unpublished research or proprietary material into an unapproved AI service.",
            "Use synthetic, public or properly de-identified examples until the organization has approved the tool, account, data flow and retention settings.",
            "Treat generated text, analysis, media, calculations and code as untrusted drafts that require profession-appropriate verification.",
            "Confirm retention, training use, regional processing, access controls, integrations and deletion terms before professional adoption.",
            "Keep a named human accountable for decisions involving safety, rights, money, employment, education, legal matters, health, security or production operations.",
        ]
        if track.get("category") == "regulated-services":
            rules.append(
                "Do not use the platform as a substitute for a licensed professional, clinical record system, legal research verification or regulated decision process."
            )
        if profile.ai_policy_status == AIPolicyStatus.not_allowed:
            rules.append(
                "Because workplace use is marked not allowed, keep practice outside real work and use synthetic examples unless explicit written permission is granted."
            )
        return rules[:8]

    def consult(self, message: str, report: CareerReport | None = None) -> str:
        lowered = message.casefold()
        if any(
            word in lowered
            for word in ("replace", "useless", "job", "scared", "fear", "threat")
        ):
            return (
                "Your concern is understandable, but a useful decision cannot be made from a job title alone. "
                "Separate your real work into repeatable drafts, accelerated analysis, human-led judgment and skills to develop. "
                "Begin with one low-risk task, measure quality and review effort, and strengthen the parts where your context and accountability matter."
            )
        if any(
            word in lowered
            for word in ("tool", "agent", "copilot", "assistant", "automation")
        ):
            return (
                "Choose one approved assistant first, not a large stack. Give it a small non-confidential task with context, constraints, examples and a quality checklist. "
                "Review the result against an authoritative source or professional standard, then add specialist automation only after the first workflow is reliable."
            )
        if any(
            word in lowered
            for word in ("course", "learn", "study", "roadmap", "training")
        ):
            next_step = (
                report.next_step
                if report
                else "Choose one reviewed AI-literacy resource and apply it immediately to a repeated task."
            )
            return (
                f"Use a learn–apply–verify–reflect cycle each week. {next_step} "
                "A certificate is useful only when it leads to a reviewed artifact and measurable professional improvement."
            )
        if any(
            word in lowered
            for word in ("privacy", "secret", "company", "client", "data", "policy")
        ):
            return (
                "Assume professional data is restricted until the responsible organization approves the tool and configuration. "
                "Never enter credentials, customer or patient records, legal files, employee information, proprietary documents or confidential work into an unapproved service. "
                "Use synthetic examples, confirm retention and training terms, and retain human accountability."
            )
        if any(word in lowered for word in ("manager", "boss", "workplace", "approve")):
            if report:
                return (
                    report.workplace_conversation.opening_message
                    + " "
                    + report.workplace_conversation.pilot_request
                )
            return (
                "Propose a small, time-limited pilot using approved, non-sensitive data. Define the baseline, quality checklist, human reviewer and stop conditions before beginning."
            )
        return (
            "Turn the question into a measurable professional experiment: define the intended outcome, constraints, source evidence and approval boundary; "
            "use AI for a draft; review it; then record time, quality, corrections and what still required your judgment."
        )
