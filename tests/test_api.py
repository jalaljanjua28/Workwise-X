from __future__ import annotations

from fastapi.testclient import TestClient


def write_headers(csrf: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf}


def register_user(
    client: TestClient,
    csrf: str,
    *,
    name: str = "Test Professional",
    email: str = "professional@example.com",
) -> str:
    registration = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "StrongPass!23"},
        headers=write_headers(csrf),
    )
    assert registration.status_code == 201, registration.text
    return client.get("/api/session").json()["csrf_token"]


def test_health_catalog_and_security_headers(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    payload = health.json()
    assert payload == {
        "ok": True,
        "app": "WorkWise-X",
        "version": "3.0.4",
        "environment": "test",
        "storage": "local",
        "ai_mode": "fallback",
        "realtime": False,
        "password_reset_enabled": True,
        "email_delivery_mode": "console",
        "presentation_pdf": True,
        "public_base_url_configured": False,
    }
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert health.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in health.headers["Content-Security-Policy"]


    readiness = client.get("/readyz")
    assert readiness.status_code == 200
    assert readiness.json()["ok"] is True
    assert readiness.json()["storage"] == "local"

    presentation = client.get("/presentation.pdf")
    assert presentation.status_code == 200
    assert presentation.headers["content-type"].startswith("application/pdf")
    assert presentation.content.startswith(b"%PDF")
    assert len(presentation.content) > 10_000

    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert "Sitemap: https://workwise-x.com/sitemap.xml" in robots.text

    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert sitemap.headers["content-type"].startswith("application/xml")
    assert "https://workwise-x.com/" in sitemap.text

    catalog = client.get("/api/catalog")
    assert catalog.status_code == 200
    payload = catalog.json()
    assert len(payload["tracks"]) == 28
    assert len(payload["categories"]) == 6
    assert len(payload["tools"]) >= 35
    assert len(payload["resources"]) >= 50
    assert payload["catalog_reviewed"] == "2026-07-28"
    assert {item["category"] for item in payload["tracks"]} == {
        item["id"] for item in payload["categories"]
    }
    assert catalog.headers["Cache-Control"] == "no-store"


def test_csrf_is_required(client: TestClient, profile_payload: dict) -> None:
    response = client.post("/api/assessments", json=profile_payload)
    assert response.status_code == 403


def test_guest_assessment_returns_complete_v2_fallback_report(
    client: TestClient,
    csrf: str,
    profile_payload: dict,
) -> None:
    response = client.post(
        "/api/assessments",
        json=profile_payload,
        headers=write_headers(csrf),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["generated_by"] == "deterministic_fallback"
    assert payload["saved"] is False
    report = payload["report"]
    assert len(report["task_map"]) >= 4
    assert {item["category"] for item in report["task_map"]} == {
        "automate",
        "accelerate",
        "human_led",
        "develop",
    }
    assert len(report["roadmap"]) == 3
    assert [phase["period"] for phase in report["roadmap"]] == [
        "Days 1–30",
        "Days 31–60",
        "Days 61–90",
    ]
    assert all(3 <= len(phase["actions"]) <= 7 for phase in report["roadmap"])
    assert len(report["tool_recommendations"]) >= 3
    assert len(report["resource_recommendations"]) >= 3
    assert len(report["privacy_rules"]) >= 4
    assert len(report["productivity_experiments"]) == 3
    assert 2 <= len(report["career_pathways"]) <= 3
    assert len(report["workplace_conversation"]["approval_questions"]) >= 3
    assert len(report["progress_metrics"]) >= 3
    estimate = report["productivity_estimate"]
    assert estimate["baseline_repetitive_hours_per_week"] == 8
    assert 0 <= estimate["conservative_savings_rate_percent"] <= 60
    assert estimate["estimated_hours_reclaimed_per_year"] >= 0
    assert 0 <= report["scores"]["overall_readiness"] <= 100


def test_cross_profession_assessment_is_not_software_generic(
    client: TestClient,
    csrf: str,
    profile_payload: dict,
) -> None:
    profile_payload.update(
        {
            "track_id": "teacher-educator",
            "role_title": "Grade 8 teacher",
            "industry": "Public education",
            "languages_frameworks": ["Google Classroom", "Ontario curriculum"],
            "daily_tasks": [
                "Plan differentiated lessons for mixed reading levels",
                "Create quizzes and marking rubrics",
                "Give students individual feedback",
                "Handle safeguarding and parent communication",
            ],
            "tools_currently_used": ["Google Classroom"],
            "responsibilities": [
                "teaching_training",
                "writing_documentation",
                "decision_making",
                "confidential_data",
            ],
            "career_goal": "Use AI to reduce preparation time while improving differentiated instruction and student support.",
            "biggest_concern": "Generated lessons may weaken teacher judgment or expose student information.",
        }
    )
    response = client.post(
        "/api/assessments", json=profile_payload, headers=write_headers(csrf)
    )
    assert response.status_code == 200, response.text
    report = response.json()["report"]
    combined = " ".join(
        [
            report["role_transition"],
            report["portfolio_project"]["title"],
            *report["progress_metrics"],
            *(item["task"] for item in report["task_map"]),
        ]
    ).lower()
    assert "teacher" in combined or "learning" in combined or "student" in combined
    assert "full-stack" not in combined
    assert "github" not in combined


def test_unknown_track_is_rejected(
    client: TestClient,
    csrf: str,
    profile_payload: dict,
) -> None:
    profile_payload["track_id"] = "imaginary-profession"
    response = client.post(
        "/api/assessments",
        json=profile_payload,
        headers=write_headers(csrf),
    )
    assert response.status_code == 422
    assert "supported professional track" in response.json()["detail"]


def test_register_save_history_progress_logout_and_login(
    client: TestClient,
    csrf: str,
    profile_payload: dict,
) -> None:
    csrf = register_user(
        client,
        csrf,
        name="Test Developer",
        email="developer@example.com",
    )
    assert client.get("/api/session").json()["user"]["name"] == "Test Developer"

    assessment = client.post(
        "/api/assessments",
        json=profile_payload,
        headers=write_headers(csrf),
    )
    assert assessment.status_code == 200, assessment.text
    result = assessment.json()
    assert result["saved"] is True
    assessment_id = result["assessment_id"]

    history = client.get("/api/assessments")
    assert history.status_code == 200
    assert len(history.json()["items"]) == 1
    assert history.json()["items"][0]["id"] == assessment_id

    detail = client.get(f"/api/assessments/{assessment_id}")
    assert detail.status_code == 200
    assert detail.json()["profile"]["role_title"] == profile_payload["role_title"]

    initial_progress = client.get(f"/api/assessments/{assessment_id}/progress")
    assert initial_progress.status_code == 200
    assert initial_progress.json()["progress"] is None
    available_ids = initial_progress.json()["available_action_ids"]
    expected_count = sum(len(phase["actions"]) for phase in result["report"]["roadmap"])
    assert len(available_ids) == expected_count
    assert len(available_ids) == len(set(available_ids))

    progress_payload = {
        "completed_action_ids": available_ids[:3],
        "evidence_notes": "Baseline recorded and policy owner identified.",
        "weekly_hours_logged": 3.5,
        "current_focus": "Complete the first low-risk experiment.",
    }
    update = client.put(
        f"/api/assessments/{assessment_id}/progress",
        json=progress_payload,
        headers=write_headers(csrf),
    )
    assert update.status_code == 200, update.text
    stored = update.json()["progress"]
    assert stored["completed_action_ids"] == available_ids[:3]
    assert stored["weekly_hours_logged"] == 3.5
    assert stored["assessment_id"] == assessment_id

    reloaded = client.get(f"/api/assessments/{assessment_id}/progress")
    assert reloaded.status_code == 200
    assert reloaded.json()["progress"]["evidence_notes"] == progress_payload["evidence_notes"]

    invalid = client.put(
        f"/api/assessments/{assessment_id}/progress",
        json={"completed_action_ids": ["phase-0-action-6"]},
        headers=write_headers(csrf),
    )
    assert invalid.status_code == 422
    assert "do not belong" in invalid.json()["detail"]

    logout = client.post("/api/auth/logout", json={}, headers=write_headers(csrf))
    assert logout.status_code == 200
    assert client.get("/api/assessments").status_code == 401
    assert client.get(f"/api/assessments/{assessment_id}/progress").status_code == 401

    session = client.get("/api/session")
    csrf = session.json()["csrf_token"]
    login = client.post(
        "/api/auth/login",
        json={"email": "developer@example.com", "password": "StrongPass!23"},
        headers=write_headers(csrf),
    )
    assert login.status_code == 200
    assert client.get("/api/assessments").status_code == 200
    assert (
        client.get(f"/api/assessments/{assessment_id}/progress")
        .json()["progress"]["completed_action_ids"]
        == available_ids[:3]
    )


def test_progress_cannot_be_read_by_another_account(
    client: TestClient,
    csrf: str,
    profile_payload: dict,
) -> None:
    csrf = register_user(client, csrf, name="Owner", email="owner@example.com")
    assessment = client.post(
        "/api/assessments", json=profile_payload, headers=write_headers(csrf)
    ).json()
    assessment_id = assessment["assessment_id"]
    client.post("/api/auth/logout", json={}, headers=write_headers(csrf))

    csrf = client.get("/api/session").json()["csrf_token"]
    register_user(client, csrf, name="Other User", email="other@example.com")
    assert client.get(f"/api/assessments/{assessment_id}").status_code == 404
    assert client.get(f"/api/assessments/{assessment_id}/progress").status_code == 404


def test_duplicate_account_and_bad_password(
    client: TestClient,
    csrf: str,
) -> None:
    payload = {
        "name": "Test Person",
        "email": "person@example.com",
        "password": "StrongPass!23",
    }
    first = client.post("/api/auth/register", json=payload, headers=write_headers(csrf))
    assert first.status_code == 201
    session = client.get("/api/session")
    csrf = session.json()["csrf_token"]
    client.post("/api/auth/logout", json={}, headers=write_headers(csrf))
    session = client.get("/api/session")
    csrf = session.json()["csrf_token"]

    duplicate = client.post("/api/auth/register", json=payload, headers=write_headers(csrf))
    assert duplicate.status_code == 409
    bad_login = client.post(
        "/api/auth/login",
        json={"email": payload["email"], "password": "WrongPassword!9"},
        headers=write_headers(csrf),
    )
    assert bad_login.status_code == 401


def test_follow_up_consultation_and_feedback(
    client: TestClient,
    csrf: str,
    profile_payload: dict,
) -> None:
    assessment = client.post(
        "/api/assessments",
        json=profile_payload,
        headers=write_headers(csrf),
    ).json()
    consultation = client.post(
        "/api/consult",
        json={
            "message": "Which tool should I learn first?",
            "report_context": assessment["report"],
        },
        headers=write_headers(csrf),
    )
    assert consultation.status_code == 200
    assert consultation.json()["generated_by"] == "deterministic_fallback"
    assert len(consultation.json()["answer"]) > 50

    feedback = client.post(
        "/api/feedback",
        json={
            "assessment_id": assessment["assessment_id"],
            "helpful": True,
            "note": "The task map was useful.",
        },
        headers=write_headers(csrf),
    )
    assert feedback.status_code == 200
    assert feedback.json()["ok"] is True


def test_realtime_disabled_returns_clear_error(client: TestClient, csrf: str) -> None:
    response = client.post(
        "/api/realtime/session",
        content="v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\n",
        headers={"Content-Type": "application/sdp", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]


def test_oversized_request_is_rejected_before_route_processing(
    client: TestClient,
    csrf: str,
) -> None:
    response = client.post(
        "/api/realtime/session",
        content=b"x" * 1_000_001,
        headers={"Content-Type": "application/sdp", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 413
    assert response.json()["detail"] == "Request body is too large."
    assert response.headers["X-Content-Type-Options"] == "nosniff"
