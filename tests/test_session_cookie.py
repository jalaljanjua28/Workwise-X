from __future__ import annotations

import base64
import string

from fastapi.testclient import TestClient


def noncanonical_equivalent(token: str) -> str:
    alphabet = string.ascii_letters + string.digits + "-_"
    segments = token.split(".")
    for index in range(len(segments) - 1, -1, -1):
        segment = segments[index]
        if not segment:
            continue
        padded = segment + "=" * (-len(segment) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
        for replacement in alphabet:
            if replacement == segment[-1]:
                continue
            changed = segment[:-1] + replacement
            try:
                changed_decoded = base64.urlsafe_b64decode(
                    (changed + "=" * (-len(changed) % 4)).encode("ascii")
                )
            except Exception:
                continue
            if changed_decoded == decoded:
                segments[index] = changed
                return ".".join(segments)
    raise AssertionError("Could not construct a non-canonical equivalent token")


def headers(token: str) -> dict[str, str]:
    return {"X-CSRF-Token": token}


def test_uses_only_the_canonical_session_cookie(
    client: TestClient,
    profile_payload: dict,
) -> None:
    guest_session = client.get("/api/session")
    assert guest_session.status_code == 200
    guest_csrf = guest_session.json()["csrf_token"]
    assert guest_csrf
    assert client.cookies.get("__session") is None
    assert client.cookies.get("ai_advantage_csrf") is None

    registration = client.post(
        "/api/auth/register",
        json={
            "name": "Session Cookie User",
            "email": "session-cookie@example.com",
            "password": "StrongPass!23",
        },
        headers=headers(guest_csrf),
    )
    assert registration.status_code == 201, registration.text

    set_cookie_headers = registration.headers.get_list("set-cookie")
    assert any(value.startswith("__session=") for value in set_cookie_headers)
    assert any("httponly" in value.lower() for value in set_cookie_headers)
    assert any("samesite=lax" in value.lower() for value in set_cookie_headers)
    assert all("ai_advantage_session=" not in value for value in set_cookie_headers)
    assert all("ai_advantage_csrf=" not in value for value in set_cookie_headers)
    assert client.cookies.get("__session")

    valid_session_cookie = client.cookies.get("__session")
    assert valid_session_cookie
    client.cookies.set("__session", noncanonical_equivalent(valid_session_cookie))
    rejected_session = client.get("/api/session")
    assert rejected_session.status_code == 200
    assert rejected_session.json()["user"] is None
    client.cookies.set("__session", valid_session_cookie)

    # Keep only the canonical authenticated browser session cookie.
    for cookie_name in list(client.cookies.keys()):
        if cookie_name != "__session":
            del client.cookies[cookie_name]

    signed_in_session = client.get("/api/session")
    assert signed_in_session.status_code == 200
    assert signed_in_session.json()["user"]["email"] == "session-cookie@example.com"
    signed_in_csrf = signed_in_session.json()["csrf_token"]

    assessment = client.post(
        "/api/assessments",
        json=profile_payload,
        headers=headers(signed_in_csrf),
    )
    assert assessment.status_code == 200, assessment.text
    assert assessment.json()["saved"] is True


def test_signed_csrf_token_is_bound_to_the_current_session_cookie(
    client: TestClient,
    profile_payload: dict,
) -> None:
    guest_csrf = client.get("/api/session").json()["csrf_token"]

    # A token issued before the browser's session identity changes must not be
    # accepted after that change.
    client.cookies.set("__session", "tampered-session-value")
    changed_binding = client.post(
        "/api/assessments",
        json=profile_payload,
        headers=headers(guest_csrf),
    )
    assert changed_binding.status_code == 403

    del client.cookies["__session"]
    valid_guest_csrf = client.get("/api/session").json()["csrf_token"]
    tampered_token = noncanonical_equivalent(valid_guest_csrf)
    tampered = client.post(
        "/api/assessments",
        json=profile_payload,
        headers=headers(tampered_token),
    )
    assert tampered.status_code == 403


def test_production_cookie_has_secure_browser_flags(settings) -> None:
    from app.main import create_app

    production = settings.model_copy(
        update={
            "environment": "production",
            "email_delivery_mode": "disabled",
        }
    )
    with TestClient(create_app(production), base_url="https://workwise-x.com") as secure_client:
        csrf = secure_client.get("/api/session").json()["csrf_token"]
        response = secure_client.post(
            "/api/auth/register",
            json={
                "name": "Secure Cookie User",
                "email": "secure-cookie@example.com",
                "password": "StrongPass!23",
            },
            headers=headers(csrf),
        )

    assert response.status_code == 201, response.text
    cookie_headers = response.headers.get_list("set-cookie")
    session_header = next(value for value in cookie_headers if value.startswith("__session="))
    lowered = session_header.lower()
    assert "secure" in lowered
    assert "httponly" in lowered
    assert "samesite=lax" in lowered
    assert "path=/" in lowered
