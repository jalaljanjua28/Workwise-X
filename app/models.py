from __future__ import annotations

import re
from datetime import date, datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator


class Seniority(str, Enum):
    student = "student"
    junior = "junior"
    mid = "mid"
    senior = "senior"
    lead = "lead"
    manager = "manager"
    founder = "founder"


class AIUsage(str, Enum):
    never = "never"
    tried = "tried"
    monthly = "monthly"
    weekly = "weekly"
    daily = "daily"


class WorkSetting(str, Enum):
    employee = "employee"
    freelancer = "freelancer"
    business_owner = "business_owner"
    student = "student"
    job_seeker = "job_seeker"


class AIPolicyStatus(str, Enum):
    not_sure = "not_sure"
    not_allowed = "not_allowed"
    limited = "limited"
    approved = "approved"
    personal_only = "personal_only"


class Responsibility(str, Enum):
    # V1 technology responsibilities remain valid for saved profiles.
    requirements = "requirements"
    architecture = "architecture"
    implementation = "implementation"
    testing = "testing"
    security = "security"
    deployment = "deployment"
    production_support = "production_support"
    client_communication = "client_communication"
    product_decisions = "product_decisions"
    data_handling = "data_handling"
    team_leadership = "team_leadership"

    # V2 cross-profession responsibilities.
    research_analysis = "research_analysis"
    writing_documentation = "writing_documentation"
    administration = "administration"
    customer_service = "customer_service"
    sales_business_development = "sales_business_development"
    finance_budgeting = "finance_budgeting"
    teaching_training = "teaching_training"
    design_creative = "design_creative"
    compliance_quality = "compliance_quality"
    people_management = "people_management"
    decision_making = "decision_making"
    physical_on_site = "physical_on_site"
    confidential_data = "confidential_data"
    vendor_management = "vendor_management"


class AssessmentInput(BaseModel):
    track_id: str = Field(min_length=2, max_length=80)
    role_title: str = Field(min_length=2, max_length=120)
    industry: str = Field(default="Not specified", min_length=2, max_length=120)
    work_setting: WorkSetting = WorkSetting.employee
    seniority: Seniority
    years_experience: int = Field(ge=0, le=50)
    education: str = Field(min_length=2, max_length=600)
    # Kept under the V1 API name so existing clients and saved profiles remain valid.
    # In V2 the UI labels it as skills, software, systems or platforms.
    languages_frameworks: list[str] = Field(default_factory=list, max_length=25)
    daily_tasks: list[str] = Field(min_length=3, max_length=15)
    tools_currently_used: list[str] = Field(default_factory=list, max_length=25)
    responsibilities: list[Responsibility] = Field(default_factory=list, max_length=25)
    ai_usage: AIUsage
    ai_comfort: int = Field(ge=1, le=5)
    concern_level: int = Field(ge=1, le=5)
    learning_hours_per_week: int = Field(ge=1, le=25)
    repetitive_hours_per_week: float = Field(default=4.0, ge=0, le=40)
    ai_policy_status: AIPolicyStatus = AIPolicyStatus.not_sure
    career_goal: str = Field(min_length=10, max_length=700)
    biggest_concern: str = Field(min_length=5, max_length=700)
    consent_professional_data: bool

    @field_validator(
        "track_id",
        "role_title",
        "industry",
        "education",
        "career_goal",
        "biggest_concern",
    )
    @classmethod
    def strip_text(cls, value: str) -> str:
        return " ".join(value.strip().split())

    @field_validator("languages_frameworks", "tools_currently_used", mode="before")
    @classmethod
    def normalize_short_lists(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            value = value.split(",")
        result: list[str] = []
        seen: set[str] = set()
        for item in value:
            cleaned = " ".join(str(item).strip().split())[:80]
            if cleaned and cleaned.casefold() not in seen:
                seen.add(cleaned.casefold())
                result.append(cleaned)
        return result

    @field_validator("daily_tasks", mode="before")
    @classmethod
    def normalize_tasks(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            value = [line for line in value.splitlines() if line.strip()]
        if not isinstance(value, list):
            raise ValueError("daily_tasks must be a list")
        tasks: list[str] = []
        seen: set[str] = set()
        for item in value:
            cleaned = " ".join(str(item).strip().split())[:300]
            if cleaned and cleaned.casefold() not in seen:
                seen.add(cleaned.casefold())
                tasks.append(cleaned)
        return tasks

    @field_validator("responsibilities", mode="before")
    @classmethod
    def normalize_responsibilities(cls, value: Any) -> list[Any]:
        if value is None:
            return []
        if not isinstance(value, list):
            value = [value]
        result: list[Any] = []
        seen: set[str] = set()
        for item in value:
            key = item.value if isinstance(item, Responsibility) else str(item)
            if key not in seen:
                seen.add(key)
                result.append(item)
        return result

    @model_validator(mode="after")
    def require_consent(self) -> "AssessmentInput":
        if not self.consent_professional_data:
            raise ValueError("Consent is required before professional information is analyzed.")
        return self


class ScoreCard(BaseModel):
    overall_readiness: int = Field(ge=0, le=100)
    automation_exposure: int = Field(ge=0, le=100)
    augmentation_opportunity: int = Field(ge=0, le=100)
    human_advantage: int = Field(ge=0, le=100)
    learning_momentum: int = Field(ge=0, le=100)
    verification_judgment: int = Field(ge=0, le=100)


class TaskMapItem(BaseModel):
    task: str
    category: Literal["automate", "accelerate", "human_led", "develop"]
    why: str
    first_action: str


class RoadmapPhase(BaseModel):
    period: Literal["Days 1–30", "Days 31–60", "Days 61–90"]
    title: str
    objective: str
    actions: list[str] = Field(min_length=3, max_length=7)
    proof_of_progress: str
    estimated_hours: int = Field(ge=3, le=120)


class ToolRecommendation(BaseModel):
    tool_id: str
    use_case: str
    first_experiment: str
    caution: str


class ResourceRecommendation(BaseModel):
    resource_id: str
    reason: str
    completion_target: str


class PortfolioProject(BaseModel):
    title: str
    problem: str
    deliverables: list[str] = Field(min_length=3, max_length=8)
    human_review_checklist: list[str] = Field(min_length=3, max_length=8)
    evidence_of_value: str


class WeeklyRoutineItem(BaseModel):
    day_or_block: str
    activity: str
    minutes: int = Field(ge=10, le=240)
    outcome: str


class ProductivityEstimate(BaseModel):
    baseline_repetitive_hours_per_week: float = Field(ge=0, le=40)
    conservative_savings_rate_percent: int = Field(ge=0, le=60)
    estimated_hours_reclaimed_per_week: float = Field(ge=0, le=25)
    estimated_hours_reclaimed_per_year: float = Field(ge=0, le=1300)
    assumptions: str
    warning: str


class ProductivityExperiment(BaseModel):
    task: str
    workflow: str
    baseline_measure: str
    guardrail: str
    success_metric: str
    estimated_weekly_hours_reclaimed: float = Field(ge=0, le=10)


class CareerPathway(BaseModel):
    track_id: str
    title: str
    why_it_fits: str
    skills_to_add: list[str] = Field(min_length=2, max_length=5)
    first_evidence: str


class WorkplaceConversationPlan(BaseModel):
    opening_message: str
    approval_questions: list[str] = Field(min_length=3, max_length=6)
    boundaries: list[str] = Field(min_length=3, max_length=6)
    pilot_request: str


class CareerReport(BaseModel):
    headline: str
    reassurance: str
    reality_check: str
    role_transition: str
    scores: ScoreCard
    task_map: list[TaskMapItem] = Field(min_length=4, max_length=15)
    existing_strengths: list[str] = Field(min_length=3, max_length=8)
    priority_skill_gaps: list[str] = Field(min_length=3, max_length=8)
    productivity_estimate: ProductivityEstimate
    productivity_experiments: list[ProductivityExperiment] = Field(min_length=3, max_length=3)
    career_pathways: list[CareerPathway] = Field(min_length=2, max_length=3)
    workplace_conversation: WorkplaceConversationPlan
    roadmap: list[RoadmapPhase] = Field(min_length=3, max_length=3)
    tool_recommendations: list[ToolRecommendation] = Field(min_length=3, max_length=6)
    resource_recommendations: list[ResourceRecommendation] = Field(min_length=3, max_length=8)
    portfolio_project: PortfolioProject
    progress_metrics: list[str] = Field(min_length=3, max_length=6)
    weekly_routine: list[WeeklyRoutineItem] = Field(min_length=3, max_length=7)
    privacy_rules: list[str] = Field(min_length=4, max_length=8)
    next_step: str
    disclaimer: str

    @model_validator(mode="before")
    @classmethod
    def migrate_v1_report(cls, value: Any) -> Any:
        """Allow V1 reports already saved in SQLite or Firestore to reopen in V2."""
        if not isinstance(value, dict):
            return value
        data = dict(value)
        data.setdefault(
            "productivity_estimate",
            {
                "baseline_repetitive_hours_per_week": 0,
                "conservative_savings_rate_percent": 0,
                "estimated_hours_reclaimed_per_week": 0,
                "estimated_hours_reclaimed_per_year": 0,
                "assumptions": "This report predates V2 productivity baselining. Re-run the assessment for an estimate.",
                "warning": "No productivity gain is guaranteed; measure a real task before changing a workflow.",
            },
        )
        data.setdefault(
            "productivity_experiments",
            [
                {
                    "task": "Baseline one repeated task",
                    "workflow": "Measure the current method, try an approved AI-assisted draft, then perform human review.",
                    "baseline_measure": "Record time, quality, rework and review effort.",
                    "guardrail": "Use only non-confidential or synthetic information.",
                    "success_metric": "Equal or better quality with documented time saved.",
                    "estimated_weekly_hours_reclaimed": 0,
                },
                {
                    "task": "Build a reusable quality checklist",
                    "workflow": "Turn common errors and acceptance criteria into a checklist applied to every AI-assisted result.",
                    "baseline_measure": "Record defects found before and after the checklist.",
                    "guardrail": "Keep a human accountable for the final decision.",
                    "success_metric": "Fewer repeated errors without additional risk.",
                    "estimated_weekly_hours_reclaimed": 0,
                },
                {
                    "task": "Create evidence of professional value",
                    "workflow": "Document the problem, AI contribution, human corrections and final outcome in a short case study.",
                    "baseline_measure": "Record the original cycle time and result.",
                    "guardrail": "Remove employer, client and personal identifiers.",
                    "success_metric": "A reproducible case study another person can review.",
                    "estimated_weekly_hours_reclaimed": 0,
                },
            ],
        )
        data.setdefault(
            "career_pathways",
            [
                {
                    "track_id": "current-role",
                    "title": "AI-enabled version of your current role",
                    "why_it_fits": "It compounds existing domain experience instead of discarding it.",
                    "skills_to_add": ["AI workflow design", "Verification and measurement"],
                    "first_evidence": "Complete one measured, human-reviewed workflow improvement.",
                },
                {
                    "track_id": "workflow-lead",
                    "title": "AI workflow or quality lead",
                    "why_it_fits": "Professionals who can set boundaries, review output and improve processes create cross-team value.",
                    "skills_to_add": ["Process design", "Governance and communication"],
                    "first_evidence": "Write and test a safe team pilot proposal.",
                },
            ],
        )
        data.setdefault(
            "workplace_conversation",
            {
                "opening_message": "I would like to test one low-risk AI-assisted workflow with clear privacy boundaries and measurable quality checks.",
                "approval_questions": [
                    "Which AI tools and accounts are approved?",
                    "Which information must never be entered?",
                    "Who reviews the output before it is used?",
                ],
                "boundaries": [
                    "No confidential or personal information",
                    "Human review before professional use",
                    "Documented baseline and outcome",
                ],
                "pilot_request": "Request a small time-limited pilot on synthetic or non-sensitive work, followed by a written review.",
            },
        )
        data.setdefault(
            "progress_metrics",
            ["Cycle time", "Quality or error rate", "Human review corrections"],
        )
        return data


class AssessmentRecord(BaseModel):
    id: str
    user_id: str | None
    profile: AssessmentInput
    report: CareerReport
    generated_by: Literal["openai", "deterministic_fallback"]
    generation_warning: str | None = None
    created_at: datetime


class AssessmentResponse(BaseModel):
    assessment_id: str
    report: CareerReport
    generated_by: Literal["openai", "deterministic_fallback"]
    generation_warning: str | None = None
    created_at: datetime
    saved: bool


_ACTION_ID = re.compile(r"^phase-[0-2]-action-[0-6]$")


class ProgressUpdateRequest(BaseModel):
    completed_action_ids: list[str] = Field(default_factory=list, max_length=21)
    evidence_notes: str = Field(default="", max_length=4000)
    weekly_hours_logged: float = Field(default=0, ge=0, le=500)
    current_focus: str = Field(default="", max_length=500)

    @field_validator("completed_action_ids", mode="before")
    @classmethod
    def clean_action_ids(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("completed_action_ids must be a list")
        result: list[str] = []
        seen: set[str] = set()
        for raw in value:
            item = str(raw).strip()
            if not _ACTION_ID.fullmatch(item):
                raise ValueError(f"Invalid roadmap action ID: {item}")
            if item not in seen:
                seen.add(item)
                result.append(item)
        return result

    @field_validator("evidence_notes", "current_focus")
    @classmethod
    def clean_progress_text(cls, value: str) -> str:
        return value.strip()


class ProgressRecord(ProgressUpdateRequest):
    assessment_id: str
    user_id: str
    updated_at: datetime


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    accept_terms: bool = True
    consent_professional_data: bool = True

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return " ".join(value.strip().split())

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        categories = sum(
            [
                any(c.islower() for c in value),
                any(c.isupper() for c in value),
                any(c.isdigit() for c in value),
                any(not c.isalnum() for c in value),
            ]
        )
        if categories < 3:
            raise ValueError(
                "Password must contain at least three of: lowercase, uppercase, number, symbol."
            )
        return value

    @model_validator(mode="after")
    def require_registration_consent(self) -> "RegisterRequest":
        if not self.accept_terms or not self.consent_professional_data:
            raise ValueError("Terms and professional-data consent are required to create an account.")
        return self


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PublicUser(BaseModel):
    id: str
    name: str
    email: EmailStr
    created_at: datetime
    role: Literal["user", "platform_admin"] = "user"
    email_verified: bool = False
    status: Literal["active", "disabled", "deleted"] = "active"
    consent_version: str = "legacy"
    privacy_version: str = "legacy"


class UserRecord(PublicUser):
    password_hash: str
    email_verified_at: datetime | None = None
    updated_at: datetime | None = None
    last_login_at: datetime | None = None
    auth_generation: int = Field(default=0, ge=0)


class AuthResponse(BaseModel):
    user: PublicUser


class ConsultRequest(BaseModel):
    message: str = Field(min_length=2, max_length=2000)
    assessment_id: str | None = Field(default=None, max_length=80)
    report_context: dict[str, Any] | None = None

    @field_validator("message")
    @classmethod
    def clean_message(cls, value: str) -> str:
        return " ".join(value.strip().split())


class ConsultResponse(BaseModel):
    answer: str
    generated_by: Literal["openai", "deterministic_fallback"]


class FeedbackRequest(BaseModel):
    assessment_id: str | None = Field(default=None, max_length=80)
    helpful: bool
    note: str = Field(default="", max_length=1000)
    relevance: int | None = Field(default=None, ge=1, le=5)
    accuracy: int | None = Field(default=None, ge=1, le=5)
    actionability: int | None = Field(default=None, ge=1, le=5)
    tone: int | None = Field(default=None, ge=1, le=5)


# ---------------------------------------------------------------------------
# V3 platform models. All defaults are migration-safe so V1/V2 records remain
# readable when the Firestore or SQLite store already contains older documents.
# ---------------------------------------------------------------------------


class SessionRecord(BaseModel):
    id: str
    user_id: str
    created_at: datetime
    expires_at: datetime
    last_seen_at: datetime
    user_agent: str = Field(default="Unknown browser", max_length=300)
    ip_hash: str = Field(default="", max_length=128)
    revoked_at: datetime | None = None


class AuthTokenRecord(BaseModel):
    id: str
    user_id: str
    purpose: Literal["verify_email", "reset_password"]
    token_hash: str
    created_at: datetime
    expires_at: datetime
    consumed_at: datetime | None = None


class EmailRequest(BaseModel):
    email: EmailStr


class TokenConfirmRequest(BaseModel):
    token: str = Field(min_length=20, max_length=500)


class PasswordResetConfirmRequest(TokenConfirmRequest):
    new_password: str = Field(min_length=10, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_new_password_strength(cls, value: str) -> str:
        categories = sum(
            [
                any(c.islower() for c in value),
                any(c.isupper() for c in value),
                any(c.isdigit() for c in value),
                any(not c.isalnum() for c in value),
            ]
        )
        if categories < 3:
            raise ValueError(
                "Password must contain at least three of: lowercase, uppercase, number, symbol."
            )
        return value


class AccountProfileUpdateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    consent_professional_data: bool = True

    @field_validator("name")
    @classmethod
    def clean_account_name(cls, value: str) -> str:
        return " ".join(value.strip().split())


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_changed_password(cls, value: str) -> str:
        return PasswordResetConfirmRequest.validate_new_password_strength(value)


class AccountDeleteRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    confirmation: Literal["DELETE MY ACCOUNT"]


class EvidenceStatus(str, Enum):
    draft = "draft"
    submitted = "submitted"
    verified = "verified"
    rejected = "rejected"


class PassportEvidenceCreate(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    track_id: str = Field(min_length=2, max_length=80)
    evidence_type: Literal[
        "workflow_project",
        "guided_lab",
        "course_completion",
        "manager_review",
        "consultant_review",
        "case_study",
    ] = "workflow_project"
    problem: str = Field(min_length=10, max_length=2000)
    ai_contribution: str = Field(min_length=5, max_length=2000)
    human_contribution: str = Field(min_length=10, max_length=2000)
    verification_performed: str = Field(min_length=10, max_length=2000)
    result: str = Field(min_length=10, max_length=2000)
    baseline_minutes: float | None = Field(default=None, ge=0, le=100000)
    final_minutes: float | None = Field(default=None, ge=0, le=100000)
    corrections_count: int = Field(default=0, ge=0, le=10000)
    evidence_url: str | None = Field(default=None, max_length=1000)
    skills: list[str] = Field(default_factory=list, max_length=20)
    privacy_confirmed: bool

    @field_validator("title", "problem", "ai_contribution", "human_contribution", "verification_performed", "result")
    @classmethod
    def clean_evidence_text(cls, value: str) -> str:
        return " ".join(value.strip().split())

    @field_validator("skills", mode="before")
    @classmethod
    def clean_skills(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            value = value.split(",")
        result: list[str] = []
        seen: set[str] = set()
        for raw in value:
            item = " ".join(str(raw).strip().split())[:80]
            if item and item.casefold() not in seen:
                seen.add(item.casefold())
                result.append(item)
        return result

    @model_validator(mode="after")
    def require_privacy_confirmation(self) -> "PassportEvidenceCreate":
        if not self.privacy_confirmed:
            raise ValueError("Confirm that evidence contains no confidential or personal information.")
        return self


class PassportEvidenceRecord(PassportEvidenceCreate):
    id: str
    user_id: str
    status: EvidenceStatus = EvidenceStatus.draft
    reviewer_id: str | None = None
    reviewer_note: str = ""
    created_at: datetime
    updated_at: datetime
    verified_at: datetime | None = None


class EvidenceStatusUpdateRequest(BaseModel):
    status: Literal["submitted", "draft"]


class EvidenceReviewRequest(BaseModel):
    decision: Literal["verified", "rejected"]
    reviewer_note: str = Field(min_length=5, max_length=2000)


class PassportShareCreateRequest(BaseModel):
    label: str = Field(default="Professional AI Skill Passport", min_length=3, max_length=120)
    expires_in_days: int = Field(default=90, ge=1, le=365)
    include_unverified: bool = False


class PassportShareRecord(BaseModel):
    id: str
    token_hash: str
    token_preview: str
    user_id: str
    label: str
    include_unverified: bool = False
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None


class LabSubmissionRequest(BaseModel):
    response: str = Field(min_length=40, max_length=12000)
    completed_checklist: list[str] = Field(default_factory=list, max_length=30)
    reflection: str = Field(default="", max_length=3000)
    privacy_confirmed: bool

    @model_validator(mode="after")
    def require_lab_privacy(self) -> "LabSubmissionRequest":
        if not self.privacy_confirmed:
            raise ValueError("Confirm that the lab submission uses only synthetic or public information.")
        return self


class LabAttemptRecord(BaseModel):
    id: str
    user_id: str
    lab_id: str
    track_id: str
    response: str
    completed_checklist: list[str]
    reflection: str = ""
    score: int = Field(ge=0, le=100)
    passed: bool
    feedback: list[str] = Field(default_factory=list)
    status: Literal["submitted", "completed"] = "submitted"
    created_at: datetime
    updated_at: datetime


class ConsultantApplicationRequest(BaseModel):
    headline: str = Field(min_length=10, max_length=180)
    bio: str = Field(min_length=80, max_length=3000)
    qualifications: list[str] = Field(min_length=1, max_length=12)
    track_ids: list[str] = Field(min_length=1, max_length=20)
    languages: list[str] = Field(default_factory=lambda: ["English"], max_length=10)
    years_experience: int = Field(ge=1, le=60)
    meeting_url: str | None = Field(default=None, max_length=1000)
    conflict_statement: str = Field(min_length=10, max_length=1000)


class ConsultantProfileRecord(ConsultantApplicationRequest):
    id: str
    user_id: str
    display_name: str
    status: Literal["pending", "approved", "suspended"] = "pending"
    accepting_bookings: bool = True
    created_at: datetime
    updated_at: datetime
    approved_at: datetime | None = None
    approved_by: str | None = None


class BookingCreateRequest(BaseModel):
    consultant_id: str = Field(min_length=3, max_length=100)
    assessment_id: str | None = Field(default=None, max_length=80)
    topic: str = Field(min_length=10, max_length=500)
    requested_times: list[str] = Field(min_length=1, max_length=5)
    notes: str = Field(default="", max_length=1500)
    consent_share_report: bool = False


class BookingRecord(BookingCreateRequest):
    id: str
    user_id: str
    consultant_user_id: str
    status: Literal["requested", "accepted", "declined", "completed", "cancelled"] = "requested"
    scheduled_time: str | None = None
    meeting_url: str | None = None
    consultant_note: str = ""
    created_at: datetime
    updated_at: datetime


class BookingStatusUpdateRequest(BaseModel):
    status: Literal["accepted", "declined", "completed", "cancelled"]
    scheduled_time: str | None = Field(default=None, max_length=120)
    meeting_url: str | None = Field(default=None, max_length=1000)
    consultant_note: str = Field(default="", max_length=1500)


class EndorsementCreateRequest(BaseModel):
    evidence_id: str = Field(min_length=3, max_length=100)
    statement: str = Field(min_length=20, max_length=1500)
    skills_confirmed: list[str] = Field(min_length=1, max_length=12)


class EndorsementRecord(EndorsementCreateRequest):
    id: str
    user_id: str
    consultant_id: str
    consultant_name: str
    created_at: datetime


class OrganizationPolicy(BaseModel):
    approved_tools: list[str] = Field(default_factory=list, max_length=100)
    prohibited_data: list[str] = Field(
        default_factory=lambda: [
            "Credentials and secrets",
            "Personal identifiers",
            "Client or customer confidential data",
            "Student, patient, employee or legal records",
            "Unpublished source code or research",
        ],
        max_length=50,
    )
    human_review_required: bool = True
    external_ai_allowed: bool = False
    policy_statement: str = Field(
        default="Use approved tools only, keep sensitive information out of prompts, and require accountable human review before professional use.",
        max_length=4000,
    )
    version: str = "1.0"


class OrganizationCreateRequest(BaseModel):
    name: str = Field(min_length=3, max_length=160)
    organization_type: Literal[
        "company", "college", "university", "employment_agency", "government", "association", "nonprofit", "other"
    ] = "company"
    description: str = Field(default="", max_length=2000)

    @field_validator("name")
    @classmethod
    def clean_org_name(cls, value: str) -> str:
        return " ".join(value.strip().split())


class OrganizationRecord(OrganizationCreateRequest):
    id: str
    slug: str
    owner_user_id: str
    invite_code_hash: str
    invite_code_preview: str
    policy: OrganizationPolicy = Field(default_factory=OrganizationPolicy)
    status: Literal["active", "suspended"] = "active"
    created_at: datetime
    updated_at: datetime


class OrganizationMembership(BaseModel):
    id: str
    organization_id: str
    user_id: str
    role: Literal["owner", "admin", "reviewer", "member"] = "member"
    display_name: str
    email: EmailStr
    joined_at: datetime
    status: Literal["active", "removed"] = "active"


class JoinOrganizationRequest(BaseModel):
    invite_code: str = Field(min_length=8, max_length=200)


class OrganizationPolicyUpdateRequest(BaseModel):
    policy: OrganizationPolicy


class OrganizationAssignmentCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(default="", max_length=2000)
    lab_ids: list[str] = Field(default_factory=list, max_length=30)
    track_ids: list[str] = Field(default_factory=list, max_length=30)
    due_date: str | None = Field(default=None, max_length=40)


class OrganizationAssignmentRecord(OrganizationAssignmentCreateRequest):
    id: str
    organization_id: str
    created_by: str
    created_at: datetime
    updated_at: datetime
    status: Literal["active", "archived"] = "active"


class IntelligenceItemInput(BaseModel):
    title: str = Field(min_length=8, max_length=220)
    summary: str = Field(min_length=20, max_length=3000)
    implications: list[str] = Field(min_length=1, max_length=8)
    recommended_actions: list[str] = Field(min_length=1, max_length=8)
    source_name: str = Field(min_length=2, max_length=160)
    source_url: str = Field(min_length=10, max_length=1000)
    published_at: str = Field(min_length=10, max_length=10)
    reviewed_at: str = Field(min_length=10, max_length=10)
    expires_at: str | None = Field(default=None, min_length=10, max_length=10)
    track_ids: list[str] = Field(default_factory=lambda: ["*"], max_length=40)
    category_ids: list[str] = Field(default_factory=list, max_length=20)
    tags: list[str] = Field(default_factory=list, max_length=20)
    confidence: Literal["high", "medium", "low"] = "high"

    @field_validator("published_at", "reviewed_at", "expires_at")
    @classmethod
    def validate_iso_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            parsed = date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Use an ISO date in YYYY-MM-DD format.") from exc
        return parsed.isoformat()

    @model_validator(mode="after")
    def validate_intelligence_dates(self) -> "IntelligenceItemInput":
        published = date.fromisoformat(self.published_at)
        reviewed = date.fromisoformat(self.reviewed_at)
        if reviewed < published:
            raise ValueError("The review date cannot be earlier than the publication date.")
        if self.expires_at and date.fromisoformat(self.expires_at) < reviewed:
            raise ValueError("The expiry date cannot be earlier than the review date.")
        return self


class IntelligenceItemRecord(IntelligenceItemInput):
    id: str
    status: Literal["draft", "published", "expired", "archived"] = "published"
    created_by: str = "seed"
    created_at: datetime
    updated_at: datetime


class IntelligenceStatusUpdateRequest(BaseModel):
    status: Literal["draft", "published", "expired", "archived"]


class ContentOverrideRequest(BaseModel):
    content_type: Literal["track", "tool", "resource", "lab"]
    content_id: str = Field(min_length=2, max_length=100)
    payload: dict[str, Any]
    status: Literal["published", "archived"] = "published"
    review_due_at: str | None = Field(default=None, max_length=40)


class ContentOverrideRecord(ContentOverrideRequest):
    id: str
    updated_by: str
    created_at: datetime
    updated_at: datetime


class UsageSnapshot(BaseModel):
    period: str
    assessment: int = 0
    consult: int = 0
    realtime_session: int = 0
    limits: dict[str, int] = Field(default_factory=dict)


class ConsultantStatusUpdateRequest(BaseModel):
    status: Literal["pending", "approved", "suspended"]
    accepting_bookings: bool | None = None
    admin_note: str = Field(default="", max_length=1500)


class OrganizationMembershipUpdateRequest(BaseModel):
    role: Literal["admin", "reviewer", "member"]
    status: Literal["active", "removed"] = "active"


class UserStatusUpdateRequest(BaseModel):
    status: Literal["active", "disabled"]


class AdminCalibrationNoteRequest(BaseModel):
    title: str = Field(min_length=5, max_length=180)
    finding: str = Field(min_length=20, max_length=3000)
    action: str = Field(min_length=10, max_length=2000)
    status: Literal["open", "monitoring", "resolved"] = "open"
