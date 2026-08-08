from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        environment="test",
        storage_backend="local",
        local_db_path=str(tmp_path / "test.sqlite3"),
        session_secret="test-session-secret-that-is-long-and-random-enough",
        ai_enabled=False,
        realtime_enabled=False,
        enable_api_docs=True,
        assessment_rate_limit=100,
        consult_rate_limit=100,
        auth_rate_limit=100,
        monthly_assessment_quota=500,
        monthly_consult_quota=500,
        monthly_realtime_session_quota=500,
        daily_global_ai_operation_limit=5000,
        minimum_org_aggregate_members=2,
        admin_emails="admin@example.com",
        email_delivery_mode="console",
    )


@pytest.fixture()
def client(settings: Settings):
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def csrf(client: TestClient) -> str:
    response = client.get("/api/session")
    assert response.status_code == 200
    token = response.json()["csrf_token"]
    assert token
    assert client.cookies.get("ai_advantage_csrf") is None
    assert client.cookies.get("__session") is None
    return token


@pytest.fixture()
def profile_payload() -> dict:
    return {
        "track_id": "web-app-developer",
        "role_title": "Junior full-stack developer",
        "industry": "Software products",
        "work_setting": "employee",
        "seniority": "junior",
        "years_experience": 2,
        "education": "Computer science diploma and practical project work",
        "languages_frameworks": ["Python", "FastAPI", "JavaScript"],
        "daily_tasks": [
            "Build responsive user interfaces",
            "Debug application defects",
            "Translate client requests into acceptance criteria",
            "Write and review automated tests",
        ],
        "tools_currently_used": ["VS Code", "GitHub", "Docker"],
        "responsibilities": [
            "requirements",
            "implementation",
            "testing",
            "deployment",
        ],
        "ai_usage": "tried",
        "ai_comfort": 2,
        "concern_level": 4,
        "learning_hours_per_week": 5,
        "repetitive_hours_per_week": 8,
        "ai_policy_status": "limited",
        "career_goal": "Become an AI-assisted full-stack engineer who can ship secure applications end to end.",
        "biggest_concern": "Routine app development may become less valuable before I gain deeper system skills.",
        "consent_professional_data": True,
    }
