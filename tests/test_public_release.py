from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.email_service import EmailService


def csrf(client: TestClient) -> str:
    response = client.get("/api/session")
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def write_headers(token: str) -> dict[str, str]:
    return {"X-CSRF-Token": token}


def register(client: TestClient, *, email: str = "release@example.com") -> str:
    token = csrf(client)
    response = client.post(
        "/api/auth/register",
        json={"name": "Public Release User", "email": email, "password": "StrongPass!23"},
        headers=write_headers(token),
    )
    assert response.status_code == 201, response.text
    return csrf(client)


def reset_token_from(response) -> str:
    assert response.status_code == 200, response.text
    url = response.json()["delivery"]["debug_url"]
    parsed = urlparse(url)
    assert parsed.query == ""
    values = parse_qs(parsed.fragment)
    assert set(values) == {"reset_password"}
    return values["reset_password"][0]


def test_password_reset_revokes_sessions_and_all_other_reset_links(client: TestClient) -> None:
    token = register(client)
    original_cookie = client.cookies.get("__session")
    assert original_cookie

    first = client.post(
        "/api/auth/password-reset/request",
        json={"email": "release@example.com"},
        headers=write_headers(token),
    )
    second = client.post(
        "/api/auth/password-reset/request",
        json={"email": "release@example.com"},
        headers=write_headers(token),
    )
    first_token = reset_token_from(first)
    second_token = reset_token_from(second)
    assert first_token != second_token

    confirmed = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": first_token, "new_password": "NewStrong!45"},
        headers=write_headers(token),
    )
    assert confirmed.status_code == 200, confirmed.text

    # The browser still holds the signed cookie, but its server-side session was revoked.
    assert client.cookies.get("__session") == original_cookie
    post_reset_session = client.get("/api/session")
    assert post_reset_session.status_code == 200
    assert post_reset_session.json()["user"] is None

    guest_csrf = post_reset_session.json()["csrf_token"]
    invalidated = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": second_token, "new_password": "AnotherStrong!67"},
        headers=write_headers(guest_csrf),
    )
    assert invalidated.status_code == 400

    old_password = client.post(
        "/api/auth/login",
        json={"email": "release@example.com", "password": "StrongPass!23"},
        headers=write_headers(guest_csrf),
    )
    assert old_password.status_code == 401

    fresh_csrf = csrf(client)
    new_password = client.post(
        "/api/auth/login",
        json={"email": "release@example.com", "password": "NewStrong!45"},
        headers=write_headers(fresh_csrf),
    )
    assert new_password.status_code == 200, new_password.text


def test_smtp_failure_is_recorded_without_account_disclosure(
    tmp_path: Path,
    monkeypatch,
) -> None:
    def fail_send(self, recipient: str, subject: str, text: str) -> None:
        raise OSError("simulated SMTP outage")

    monkeypatch.setattr(EmailService, "_send_smtp", fail_send)
    settings = Settings(
        environment="production",
        storage_backend="local",
        local_db_path=str(tmp_path / "smtp.sqlite3"),
        public_base_url="https://workwise-x.com",
        session_secret="production-session-secret-long-enough-for-tests",
        ai_enabled=False,
        realtime_enabled=False,
        enable_api_docs=False,
        auth_rate_limit=100,
        email_delivery_mode="smtp",
        email_from="WorkWise-X <sender@example.com>",
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_username="sender@example.com",
        smtp_password="app-password-for-test-only",
    )
    app = create_app(settings)

    with TestClient(app, base_url="https://workwise-x.com") as client:
        token = register(client, email="smtp-user@example.com")
        existing = client.post(
            "/api/auth/password-reset/request",
            json={"email": "smtp-user@example.com"},
            headers=write_headers(token),
        )
        missing = client.post(
            "/api/auth/password-reset/request",
            json={"email": "missing@example.com"},
            headers=write_headers(token),
        )

        expected = {
            "ok": True,
            "message": "If an active account exists, a one-time reset link has been sent.",
        }
        assert existing.status_code == 200
        assert missing.status_code == 200
        assert existing.json() == expected
        assert missing.json() == expected

        outbox = app.state.storage.list_entities("email_outbox")
        assert len(outbox) == 1
        assert outbox[0]["recipient"] == "smtp-user@example.com"
        assert outbox[0]["status"] == "failed"
        assert outbox[0]["error_type"] == "OSError"
        assert "url" not in outbox[0]


def test_public_origin_validation_and_local_token_expiry(tmp_path: Path) -> None:
    from datetime import datetime, timedelta, timezone

    import pytest
    from pydantic import ValidationError

    from app.auth import hash_token, make_user
    from app.models import AuthTokenRecord
    from app.storage.local import LocalStorage

    with pytest.raises(ValidationError):
        Settings(public_base_url="https://workwise-x.com/application", _env_file=None)
    with pytest.raises(ValidationError):
        Settings(email_from="not-an-email", _env_file=None)

    storage = LocalStorage(str(tmp_path / "token-expiry.sqlite3"))
    storage.initialize()
    user = make_user("Token Test User", "token-test@example.com", "StrongPass!23")
    storage.create_user(user)
    now = datetime.now(timezone.utc)
    expired_raw = "expired-token-value-for-release-test"
    valid_raw = "valid-token-value-for-release-test"
    storage.save_auth_token(
        AuthTokenRecord(
            id="expired",
            user_id=user.id,
            purpose="reset_password",
            token_hash=hash_token(expired_raw),
            created_at=now - timedelta(hours=2),
            expires_at=now - timedelta(seconds=1),
        )
    )
    storage.save_auth_token(
        AuthTokenRecord(
            id="valid",
            user_id=user.id,
            purpose="reset_password",
            token_hash=hash_token(valid_raw),
            created_at=now,
            expires_at=now + timedelta(hours=1),
        )
    )
    assert storage.claim_auth_token(hash_token(expired_raw), "reset_password") is None
    assert storage.claim_auth_token(hash_token(valid_raw), "reset_password") is not None
