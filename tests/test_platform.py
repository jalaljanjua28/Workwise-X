from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient


def headers(csrf: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf}


def session_csrf(client: TestClient) -> str:
    response = client.get("/api/session")
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def register(client: TestClient, name: str, email: str, password: str = "StrongPass!23") -> str:
    csrf = session_csrf(client)
    response = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": password},
        headers=headers(csrf),
    )
    assert response.status_code == 201, response.text
    return session_csrf(client)


def logout(client: TestClient) -> None:
    csrf = session_csrf(client)
    response = client.post("/api/auth/logout", headers=headers(csrf))
    assert response.status_code == 200, response.text


def login(client: TestClient, email: str, password: str = "StrongPass!23") -> str:
    csrf = session_csrf(client)
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers=headers(csrf),
    )
    assert response.status_code == 200, response.text
    return session_csrf(client)


def submit_evidence(client: TestClient, csrf: str, *, title: str = "Verified workflow") -> str:
    response = client.post(
        "/api/passport/evidence",
        json={
            "title": title,
            "track_id": "software-developer",
            "evidence_type": "workflow_project",
            "problem": "A repetitive fictional release-note workflow needed better accuracy.",
            "ai_contribution": "AI produced a first draft from synthetic change notes.",
            "human_contribution": "I checked scope, rewrote ambiguous statements and approved the final version.",
            "verification_performed": "I compared every statement with the fictional source notes and recorded corrections.",
            "result": "The reviewed workflow produced a clearer document with measurable time saved.",
            "baseline_minutes": 60,
            "final_minutes": 35,
            "corrections_count": 4,
            "skills": ["Verification", "Workflow design"],
            "privacy_confirmed": True,
        },
        headers=headers(csrf),
    )
    assert response.status_code == 201, response.text
    evidence_id = response.json()["evidence"]["id"]
    submitted = client.patch(
        f"/api/passport/evidence/{evidence_id}/status",
        json={"status": "submitted"},
        headers=headers(csrf),
    )
    assert submitted.status_code == 200, submitted.text
    return evidence_id


def test_platform_catalogs_and_home(client: TestClient) -> None:
    home = client.get("/api/platform")
    assert home.status_code == 200
    payload = home.json()
    assert payload["version"] == "3.0.4"
    assert payload["catalog_counts"]["career_tracks"] == 28
    assert payload["catalog_counts"]["labs"] >= 15
    assert payload["catalog_counts"]["intelligence_items"] >= 8
    assert any(item["id"] == "passport" for item in payload["modules"])

    labs = client.get("/api/labs", params={"track_id": "teacher-educator"})
    assert labs.status_code == 200
    assert any("Teacher" in item["title"] or "Differentiated" in item["title"] for item in labs.json()["items"])
    assert all("scoring_keywords" not in item for item in labs.json()["items"])

    intelligence = client.get("/api/intelligence", params={"track_id": "software-developer"})
    assert intelligence.status_code == 200
    assert all(item["source_url"].startswith("https://") for item in intelligence.json()["items"])
    assert all("created_by" not in item and "updated_by" not in item for item in intelligence.json()["items"])

    consultants = client.get("/api/consultants")
    assert consultants.status_code == 200
    assert all("user_id" not in item for item in consultants.json()["items"])


def test_account_verification_sessions_reset_and_export(client: TestClient) -> None:
    csrf = register(client, "Account User", "account@example.com")
    request = client.post("/api/auth/verification/request", headers=headers(csrf))
    assert request.status_code == 200, request.text
    url = request.json()["delivery"]["debug_url"]
    token = parse_qs(urlparse(url).fragment)["verify_email"][0]
    confirmed = client.post(
        "/api/auth/verification/confirm",
        json={"token": token},
        headers=headers(csrf),
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["user"]["email_verified"] is True

    sessions = client.get("/api/account/sessions")
    assert sessions.status_code == 200
    assert any(item["current"] for item in sessions.json()["items"])

    profile = client.put(
        "/api/account/profile",
        json={"name": "Updated Account User", "consent_professional_data": True},
        headers=headers(csrf),
    )
    assert profile.status_code == 200
    assert profile.json()["user"]["name"] == "Updated Account User"

    exported = client.get("/api/account/export")
    assert exported.status_code == 200
    assert exported.json()["user"]["email"] == "account@example.com"
    assert exported.json()["sessions"]
    assert "password_hash" not in exported.text
    assert "ip_hash" not in exported.text
    assert "token_hash" not in exported.text

    logout(client)
    csrf = session_csrf(client)
    reset = client.post(
        "/api/auth/password-reset/request",
        json={"email": "account@example.com"},
        headers=headers(csrf),
    )
    assert reset.status_code == 200
    reset_url = reset.json()["delivery"]["debug_url"]
    reset_token = parse_qs(urlparse(reset_url).fragment)["reset_password"][0]
    confirmed_reset = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": reset_token, "new_password": "NewStrong!45"},
        headers=headers(csrf),
    )
    assert confirmed_reset.status_code == 200, confirmed_reset.text
    login(client, "account@example.com", "NewStrong!45")


def test_guided_lab_creates_submitted_passport_evidence_and_share(client: TestClient) -> None:
    csrf = register(client, "Lab Learner", "lab@example.com")
    lab = client.get("/api/labs/lab-developer-secure-feature").json()["lab"]
    response_text = (
        "I wrote acceptance criteria, reviewed every dependency, added unit and failure-path test coverage, "
        "performed a security review, documented each correction, and can explain the generated implementation. "
        "The sandbox contains no secrets or production code. Human review controls the final decision."
    ) * 3
    submission = client.post(
        "/api/labs/lab-developer-secure-feature/submit",
        params={"track_id": "software-developer"},
        json={
            "response": response_text,
            "completed_checklist": lab["checklist"],
            "reflection": "The AI missed a failure path and selected an unnecessary dependency. I corrected both, reran tests and retained human responsibility for security and deployment.",
            "privacy_confirmed": True,
        },
        headers=headers(csrf),
    )
    assert submission.status_code == 201, submission.text
    assert submission.json()["attempt"]["passed"] is True
    evidence_id = submission.json()["passport_evidence_id"]
    assert evidence_id

    passport = client.get("/api/passport")
    assert passport.status_code == 200
    assert any(item["id"] == evidence_id and item["status"] == "submitted" for item in passport.json()["evidence"])

    shared = client.post(
        "/api/passport/shares",
        json={"label": "Lab evidence", "expires_in_days": 30, "include_unverified": True},
        headers=headers(csrf),
    )
    assert shared.status_code == 201, shared.text
    raw_token = shared.json()["share_url"].rsplit("/", 1)[-1]
    public = client.get(f"/api/public/passport/{raw_token}")
    assert public.status_code == 200, public.text
    assert any(item["id"] == evidence_id for item in public.json()["evidence"])
    assert "email" not in public.json()["owner"]


def test_consultant_approval_booking_and_endorsement(client: TestClient) -> None:
    consultant_csrf = register(client, "Human Consultant", "consultant@example.com")
    application = client.post(
        "/api/consultants/apply",
        json={
            "headline": "Software delivery and responsible AI workflow consultant",
            "bio": "I help professionals design bounded AI-assisted software workflows with requirements, testing, security, measurement and accountable human review.",
            "qualifications": ["Software architecture", "Responsible AI governance"],
            "track_ids": ["software-developer", "qa-test-engineer"],
            "languages": ["English"],
            "years_experience": 12,
            "conflict_statement": "No vendor or course sponsorships; material referrals will be disclosed.",
        },
        headers=headers(consultant_csrf),
    )
    assert application.status_code == 201, application.text
    consultant_id = application.json()["profile"]["id"]
    logout(client)

    admin_csrf = register(client, "Platform Admin", "admin@example.com")
    approved = client.patch(
        f"/api/admin/consultants/{consultant_id}",
        json={"status": "approved", "accepting_bookings": True, "admin_note": "Identity and qualifications reviewed for test."},
        headers=headers(admin_csrf),
    )
    assert approved.status_code == 200, approved.text
    logout(client)

    learner_csrf = register(client, "Evidence Learner", "learner@example.com")
    evidence_id = submit_evidence(client, learner_csrf)
    logout(client)

    consultant_csrf = login(client, "consultant@example.com")
    unbooked_endorsement = client.post(
        "/api/consultants/endorsements",
        json={
            "evidence_id": evidence_id,
            "statement": "This should not be accepted without a governed review relationship.",
            "skills_confirmed": ["Verification"],
        },
        headers=headers(consultant_csrf),
    )
    assert unbooked_endorsement.status_code == 403
    assert "booking" in unbooked_endorsement.json()["detail"].lower()
    logout(client)

    learner_csrf = login(client, "learner@example.com")
    booking = client.post(
        "/api/bookings",
        json={
            "consultant_id": consultant_id,
            "topic": "Review my AI-assisted software evidence and verification controls.",
            "requested_times": ["2026-08-01T14:00:00-04:00"],
            "notes": "Synthetic evidence only.",
            "consent_share_report": False,
        },
        headers=headers(learner_csrf),
    )
    assert booking.status_code == 201, booking.text
    booking_id = booking.json()["booking"]["id"]
    logout(client)

    consultant_csrf = login(client, "consultant@example.com")
    incoming = client.get("/api/bookings")
    assert any(item["id"] == booking_id for item in incoming.json()["items"])
    consultant_export = client.get("/api/account/export")
    assert any(
        item["id"] == booking_id
        for item in consultant_export.json()["platform_records"]["bookings"]
    )
    accepted = client.patch(
        f"/api/bookings/{booking_id}",
        json={
            "status": "accepted",
            "scheduled_time": "2026-08-01T14:00:00-04:00",
            "meeting_url": "https://meet.example.com/test-room",
            "consultant_note": "Bring the synthetic source notes and correction log.",
        },
        headers=headers(consultant_csrf),
    )
    assert accepted.status_code == 200, accepted.text

    invalid_transition = client.patch(
        f"/api/bookings/{booking_id}",
        json={
            "status": "declined",
            "consultant_note": "Accepted bookings cannot later be marked declined.",
        },
        headers=headers(consultant_csrf),
    )
    assert invalid_transition.status_code == 409

    endorsed = client.post(
        "/api/consultants/endorsements",
        json={
            "evidence_id": evidence_id,
            "statement": "The learner demonstrated a reproducible workflow, documented human corrections and retained final responsibility.",
            "skills_confirmed": ["Verification", "Workflow design"],
        },
        headers=headers(consultant_csrf),
    )
    assert endorsed.status_code == 201, endorsed.text
    assert endorsed.json()["evidence"]["status"] == "verified"


def test_organization_policy_assignment_and_private_aggregate(client: TestClient, profile_payload: dict) -> None:
    owner_csrf = register(client, "Organization Owner", "owner@example.com")
    created = client.post(
        "/api/organizations",
        json={"name": "Responsible AI Learning Group", "organization_type": "company", "description": "Controlled professional upskilling pilot."},
        headers=headers(owner_csrf),
    )
    assert created.status_code == 201, created.text
    organization_id = created.json()["organization"]["id"]
    invite = created.json()["invite_code"]
    policy = client.put(
        f"/api/organizations/{organization_id}/policy",
        json={
            "policy": {
                "approved_tools": ["chatgpt"],
                "prohibited_data": ["Credentials", "Customer records"],
                "human_review_required": True,
                "external_ai_allowed": False,
                "policy_statement": "Synthetic information only during the pilot; human approval is required.",
                "version": "1.1",
            }
        },
        headers=headers(owner_csrf),
    )
    assert policy.status_code == 200, policy.text
    assignment = client.post(
        f"/api/organizations/{organization_id}/assignments",
        json={
            "title": "Complete baseline lab",
            "description": "Measure one safe workflow.",
            "lab_ids": ["lab-ai-workflow-baseline"],
            "track_ids": ["software-developer"],
            "due_date": "2026-08-31",
        },
        headers=headers(owner_csrf),
    )
    assert assignment.status_code == 201, assignment.text
    owner_assessment = client.post("/api/assessments", json=profile_payload, headers=headers(owner_csrf))
    assert owner_assessment.status_code == 200
    logout(client)

    member_csrf = register(client, "Organization Member", "member@example.com")
    joined = client.post(
        "/api/organizations/join",
        json={"invite_code": invite},
        headers=headers(member_csrf),
    )
    assert joined.status_code == 200, joined.text
    member_assessment = client.post("/api/assessments", json=profile_payload, headers=headers(member_csrf))
    assert member_assessment.status_code == 200
    logout(client)

    owner_csrf = login(client, "owner@example.com")
    exported = client.get("/api/account/export")
    exported_records = exported.json()["platform_records"]
    assert any(item["id"] == organization_id for item in exported_records["organizations"])
    assert any(
        item["organization_id"] == organization_id
        for item in exported_records["assignments"]
    )
    dashboard = client.get(f"/api/organizations/{organization_id}/dashboard")
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()["suppressed"] is False
    assert dashboard.json()["member_count"] == 2
    assert dashboard.json()["members_with_assessment"] == 2
    assert "owner@example.com" not in dashboard.text
    assert "member@example.com" not in dashboard.text
    assert "Organization Member" not in dashboard.text


def test_admin_content_intelligence_calibration_and_user_controls(client: TestClient) -> None:
    user_csrf = register(client, "Feedback User", "feedback@example.com")
    feedback = client.post(
        "/api/feedback",
        json={
            "helpful": True,
            "note": "Useful and actionable.",
            "relevance": 5,
            "accuracy": 4,
            "actionability": 5,
            "tone": 5,
        },
        headers=headers(user_csrf),
    )
    assert feedback.status_code == 200
    user_id = client.get("/api/session").json()["user"]["id"]
    logout(client)

    admin_csrf = register(client, "Platform Admin", "admin@example.com")
    overview = client.get("/api/admin/overview")
    assert overview.status_code == 200, overview.text
    assert overview.json()["counts"]["users"] >= 2

    calibration = client.get("/api/admin/calibration")
    assert calibration.status_code == 200
    assert calibration.json()["average_ratings"]["relevance"] == 5.0

    intelligence = client.post(
        "/api/admin/intelligence",
        json={
            "title": "Test sourced career update for software professionals",
            "summary": "A test-only sourced update used to verify the administrative publication and expiry workflow.",
            "implications": ["Review workflow assumptions."],
            "recommended_actions": ["Run a measured pilot."],
            "source_name": "Example Primary Source",
            "source_url": "https://example.com/source",
            "published_at": "2026-07-26",
            "reviewed_at": "2026-07-26",
            "expires_at": "2027-01-01",
            "track_ids": ["software-developer"],
            "category_ids": ["technology-data"],
            "tags": ["test"],
            "confidence": "high",
        },
        headers=headers(admin_csrf),
    )
    assert intelligence.status_code == 201, intelligence.text

    override = client.post(
        "/api/admin/content",
        json={
            "content_type": "lab",
            "content_id": "lab-admin-test",
            "status": "published",
            "payload": {
                "title": "Administrative Test Lab",
                "summary": "A test lab.",
                "track_ids": ["software-developer"],
                "category_ids": [],
                "level": "beginner",
                "synthetic_brief": "Use fictional information to validate the content console.",
                "checklist": ["Used synthetic information"],
                "scoring_keywords": ["synthetic"],
                "pass_score": 50,
            },
        },
        headers=headers(admin_csrf),
    )
    assert override.status_code == 201, override.text
    assert client.get("/api/labs/lab-admin-test").status_code == 200

    disabled = client.patch(
        f"/api/admin/users/{user_id}/status",
        json={"status": "disabled"},
        headers=headers(admin_csrf),
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["user"]["status"] == "disabled"
