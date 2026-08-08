from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.auth import hash_password, make_user, user_id_from_email
from app.config import Settings
from app.main import create_app


def get_csrf(client: TestClient) -> str:
    response = client.get("/api/session")
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def csrf_headers(token: str) -> dict[str, str]:
    return {"X-CSRF-Token": token}


def register(client: TestClient, email: str, *, name: str = "Stability User") -> str:
    token = get_csrf(client)
    response = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "StrongPass!23"},
        headers=csrf_headers(token),
    )
    assert response.status_code == 201, response.text
    return get_csrf(client)


def test_permanent_account_deletion_revokes_login_and_removes_owned_data(
    client: TestClient,
    settings: Settings,
    profile_payload: dict,
) -> None:
    token = register(client, "delete-me@example.com")
    assessment = client.post(
        "/api/assessments",
        json=profile_payload,
        headers=csrf_headers(token),
    )
    assert assessment.status_code == 200, assessment.text
    evidence = client.post(
        "/api/passport/evidence",
        json={
            "title": "Synthetic deletion test evidence",
            "track_id": "software-developer",
            "evidence_type": "workflow_project",
            "problem": "A fictional repetitive workflow needed a safer review process.",
            "ai_contribution": "AI drafted a synthetic first version.",
            "human_contribution": "I reviewed every statement and retained final responsibility.",
            "verification_performed": "I compared the draft with fictional source notes and recorded corrections.",
            "result": "The final synthetic output passed the documented checks.",
            "baseline_minutes": 45,
            "final_minutes": 30,
            "corrections_count": 3,
            "skills": ["Verification"],
            "privacy_confirmed": True,
        },
        headers=csrf_headers(token),
    )
    assert evidence.status_code == 201, evidence.text

    deleted = client.post(
        "/api/account/delete",
        json={"password": "StrongPass!23", "confirmation": "DELETE MY ACCOUNT"},
        headers=csrf_headers(token),
    )
    assert deleted.status_code == 200, deleted.text
    assert client.get("/api/session").json()["user"] is None

    token = get_csrf(client)
    login = client.post(
        "/api/auth/login",
        json={"email": "delete-me@example.com", "password": "StrongPass!23"},
        headers=csrf_headers(token),
    )
    assert login.status_code == 401

    with closing(sqlite3.connect(settings.local_db_path)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM assessments").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM entities").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_durable_monthly_assessment_quota_is_enforced(
    settings: Settings,
    profile_payload: dict,
    tmp_path: Path,
) -> None:
    low_quota = settings.model_copy(
        update={
            "local_db_path": str(tmp_path / "quota.sqlite3"),
            "monthly_assessment_quota": 1,
            "assessment_rate_limit": 100,
        }
    )
    app = create_app(low_quota)
    with TestClient(app) as client:
        token = get_csrf(client)
        first = client.post(
            "/api/assessments",
            json=profile_payload,
            headers=csrf_headers(token),
        )
        assert first.status_code == 200, first.text
        second = client.post(
            "/api/assessments",
            json=profile_payload,
            headers=csrf_headers(token),
        )
        assert second.status_code == 429, second.text
        assert "usage ceiling" in second.json()["detail"]


def test_admin_cron_expiry_requires_csrf_and_expires_due_intelligence(
    client: TestClient,
) -> None:
    token = register(client, "admin@example.com", name="Platform Admin")
    invalid_dates = client.post(
        "/api/admin/intelligence",
        json={
            "title": "Invalid date ordering must be rejected by the intelligence API",
            "summary": "This synthetic record verifies strict ISO date ordering before any intelligence item is published.",
            "implications": ["Malformed dates could break sorting and scheduled expiry."],
            "recommended_actions": ["Reject the record before persistence."],
            "source_name": "Example Primary Source",
            "source_url": "https://example.com/date-validation",
            "published_at": "2026-07-26",
            "reviewed_at": "2026-07-25",
            "expires_at": "2026-07-24",
            "track_ids": ["software-developer"],
            "category_ids": ["technology-data"],
            "tags": ["date-validation"],
            "confidence": "high",
        },
        headers=csrf_headers(token),
    )
    assert invalid_dates.status_code == 422

    created = client.post(
        "/api/admin/intelligence",
        json={
            "title": "Expired test intelligence item for workflow validation",
            "summary": "This synthetic sourced record verifies that the scheduled expiry route changes due material from published to expired.",
            "implications": ["Expired guidance must not remain in the default public feed."],
            "recommended_actions": ["Review and republish only after a new source check."],
            "source_name": "Example Primary Source",
            "source_url": "https://example.com/primary-source",
            "published_at": "2025-01-01",
            "reviewed_at": "2025-01-02",
            "expires_at": "2025-01-03",
            "track_ids": ["software-developer"],
            "category_ids": ["technology-data"],
            "tags": ["expiry-test"],
            "confidence": "high",
        },
        headers=csrf_headers(token),
    )
    assert created.status_code == 201, created.text
    item_id = created.json()["item"]["id"]

    missing_csrf = client.post("/api/cron/intelligence/expire")
    assert missing_csrf.status_code == 403
    assert "CSRF" in missing_csrf.json()["detail"]

    expired = client.post(
        "/api/cron/intelligence/expire",
        headers=csrf_headers(token),
    )
    assert expired.status_code == 200, expired.text
    assert item_id in expired.json()["expired"]

    listing = client.get("/api/intelligence", params={"include_expired": "true"})
    assert listing.status_code == 200, listing.text
    stored = next(item for item in listing.json()["items"] if item["id"] == item_id)
    assert stored["status"] == "expired"


def test_v2_style_sqlite_user_is_additively_migrated_and_can_log_in(
    settings: Settings,
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "v2.sqlite3"
    email = "legacy-v2@example.com"
    created_at = datetime.now(timezone.utc).isoformat()
    with closing(sqlite3.connect(db_path)) as connection:
        connection.executescript(
            """
            CREATE TABLE users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT,
                assessment_id TEXT,
                helpful INTEGER NOT NULL,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        connection.execute(
            "INSERT INTO users(id, name, email, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            (
                user_id_from_email(email),
                "Legacy V2 User",
                email,
                hash_password("StrongPass!23"),
                created_at,
            ),
        )
        connection.commit()

    migrated_settings = settings.model_copy(update={"local_db_path": str(db_path)})
    app = create_app(migrated_settings)
    with TestClient(app) as client:
        token = get_csrf(client)
        logged_in = client.post(
            "/api/auth/login",
            json={"email": email, "password": "StrongPass!23"},
            headers=csrf_headers(token),
        )
        assert logged_in.status_code == 200, logged_in.text
        user = logged_in.json()["user"]
        assert user["email"] == email
        assert user["role"] == "user"
        assert user["status"] == "active"

    with closing(sqlite3.connect(db_path)) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(users)")}
    assert {"role", "email_verified", "status", "consent_version", "privacy_version", "auth_generation"}.issubset(columns)


def test_legacy_cookie_is_invalidated_after_first_v3_password_login(
    client: TestClient,
    settings: Settings,
) -> None:
    user = make_user(
        "Legacy Cookie User",
        "legacy-cookie@example.com",
        "StrongPass!23",
        settings,
    ).model_copy(update={"auth_generation": 0})
    client.app.state.storage.create_user(user)
    legacy_token = client.app.state.sessions.legacy_serializer.dumps({"uid": user.id})

    client.cookies.set(settings.session_cookie_name, legacy_token)
    legacy_session = client.get("/api/session")
    assert legacy_session.status_code == 200, legacy_session.text
    assert legacy_session.json()["user"]["email"] == "legacy-cookie@example.com"

    client.cookies.clear()
    token = get_csrf(client)
    login = client.post(
        "/api/auth/login",
        json={"email": "legacy-cookie@example.com", "password": "StrongPass!23"},
        headers=csrf_headers(token),
    )
    assert login.status_code == 200, login.text
    migrated = client.app.state.storage.get_user_by_id(user.id)
    assert migrated is not None
    assert migrated.auth_generation == 1

    client.cookies.clear()
    client.cookies.set(settings.session_cookie_name, legacy_token)
    rejected = client.get("/api/session")
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["user"] is None


def test_removing_admin_email_from_configuration_revokes_admin_access(
    settings: Settings,
    tmp_path: Path,
) -> None:
    db_path = str(tmp_path / "admin-role.sqlite3")
    initial_settings = settings.model_copy(
        update={"local_db_path": db_path, "admin_emails": "admin@example.com"}
    )
    with TestClient(create_app(initial_settings)) as initial_client:
        token = register(initial_client, "admin@example.com", name="Configured Admin")
        assert initial_client.get("/api/admin/overview").status_code == 200
        persisted = initial_client.app.state.storage.get_user_by_email("admin@example.com")
        assert persisted is not None and persisted.role == "platform_admin"

    demoted_settings = initial_settings.model_copy(update={"admin_emails": ""})
    with TestClient(create_app(demoted_settings)) as demoted_client:
        token = get_csrf(demoted_client)
        login = demoted_client.post(
            "/api/auth/login",
            json={"email": "admin@example.com", "password": "StrongPass!23"},
            headers=csrf_headers(token),
        )
        assert login.status_code == 200, login.text
        assert login.json()["user"]["role"] == "user"
        denied = demoted_client.get("/api/admin/overview")
        assert denied.status_code == 403
        persisted = demoted_client.app.state.storage.get_user_by_email("admin@example.com")
        assert persisted is not None and persisted.role == "user"


def test_global_and_identity_quota_counters_are_consumed_atomically(
    settings: Settings,
    profile_payload: dict,
    tmp_path: Path,
) -> None:
    atomic_settings = settings.model_copy(
        update={
            "local_db_path": str(tmp_path / "atomic-quota.sqlite3"),
            "monthly_assessment_quota": 5,
            "daily_global_ai_operation_limit": 1,
            "assessment_rate_limit": 100,
        }
    )
    with TestClient(create_app(atomic_settings)) as client:
        token = get_csrf(client)
        identity = client.app.state.quota_service
        first = client.post(
            "/api/assessments",
            json=profile_payload,
            headers=csrf_headers(token),
        )
        assert first.status_code == 200, first.text
        before = client.get("/api/usage").json()
        assert before["assessment"] == 1

        second = client.post(
            "/api/assessments",
            json=profile_payload,
            headers=csrf_headers(token),
        )
        assert second.status_code == 429, second.text
        after = client.get("/api/usage").json()
        assert after["assessment"] == 1
        assert identity.storage.quota_usage("global:ai-operations", identity._day()) == 1
