#!/usr/bin/env python3
from __future__ import annotations

import argparse
import http.cookiejar
import json
import secrets
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from email.message import Message
from typing import Any


class SmokeFailure(RuntimeError):
    pass


@dataclass
class Result:
    status: int
    payload: Any
    headers: Message


def build_opener() -> tuple[urllib.request.OpenerDirector, http.cookiejar.CookieJar]:
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.addheaders = [("User-Agent", "WorkWise-X-Firebase-Cookie-Smoke/1.0")]
    return opener, jar


def request(
    opener: urllib.request.OpenerDirector,
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    csrf: str | None = None,
    timeout: float = 30.0,
) -> Result:
    body = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if csrf:
        headers["X-CSRF-Token"] = csrf

    req = urllib.request.Request(
        f"{base_url}{path}",
        data=body,
        headers=headers,
        method=method,
    )
    try:
        with opener.open(req, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            content_type = response.headers.get("Content-Type", "")
            parsed: Any = json.loads(raw) if "application/json" in content_type and raw else raw
            return Result(response.status, parsed, response.headers)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = raw
        raise SmokeFailure(f"{method} {path} returned HTTP {exc.code}: {parsed}") from exc
    except urllib.error.URLError as exc:
        raise SmokeFailure(f"{method} {path} could not be reached: {exc.reason}") from exc


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeFailure(message)


def session(opener: urllib.request.OpenerDirector, base_url: str) -> tuple[dict[str, Any], str]:
    result = request(opener, base_url, "/api/session")
    require(result.status == 200, "/api/session did not return HTTP 200")
    require(isinstance(result.payload, dict), "/api/session did not return JSON")
    csrf = str(result.payload.get("csrf_token") or "")
    require(bool(csrf), "/api/session returned no signed CSRF token")
    return result.payload, csrf


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify Firebase Hosting -> Cloud Run auth and the single __session cookie contract."
    )
    parser.add_argument("base_url", help="Firebase or custom-domain base URL")
    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")
    require(base_url.startswith(("https://", "http://")), "Base URL must include http:// or https://")

    opener, jar = build_opener()
    unique = f"{int(time.time())}-{secrets.token_hex(4)}"
    email = f"firebase-smoke-{unique}@example.com"
    password = f"Smoke!{secrets.token_urlsafe(18)}9a"
    registered = False
    cleaned = False

    try:
        health = request(opener, base_url, "/api/health")
        require(health.status == 200 and health.payload.get("ok") is True, "/api/health failed")

        initial, guest_csrf = session(opener, base_url)
        require(initial.get("user") is None, "Smoke browser unexpectedly began with an authenticated user")
        require(not any(cookie.name == "ai_advantage_csrf" for cookie in jar), "Legacy CSRF cookie was stored")

        registration = request(
            opener,
            base_url,
            "/api/auth/register",
            method="POST",
            csrf=guest_csrf,
            payload={
                "name": "Firebase Cookie Smoke",
                "email": email,
                "password": password,
                "accept_terms": True,
                "consent_professional_data": True,
            },
        )
        registered = True
        require(registration.status == 201, "Registration did not return HTTP 201")

        cookie_names = {cookie.name for cookie in jar}
        require("__session" in cookie_names, "Firebase-safe __session cookie was not stored")
        require("ai_advantage_session" not in cookie_names, "Obsolete session cookie was stored")
        require("ai_advantage_csrf" not in cookie_names, "Obsolete CSRF cookie was stored")

        set_cookie_values = registration.headers.get_all("Set-Cookie", [])
        session_headers = [value for value in set_cookie_values if value.startswith("__session=")]
        require(bool(session_headers), "Registration response did not set __session")
        combined = " ".join(session_headers).lower()
        require("httponly" in combined, "__session is missing HttpOnly")
        require("samesite=lax" in combined, "__session is missing SameSite=Lax")
        if base_url.startswith("https://"):
            require("secure" in combined, "HTTPS deployment returned a non-Secure __session cookie")

        authenticated, user_csrf = session(opener, base_url)
        user = authenticated.get("user") or {}
        require(user.get("email") == email, "__session did not survive the Firebase rewrite")

        deletion = request(
            opener,
            base_url,
            "/api/account/delete",
            method="POST",
            csrf=user_csrf,
            payload={"password": password, "confirmation": "DELETE MY ACCOUNT"},
        )
        require(deletion.status == 200, "Temporary smoke account could not be deleted")
        cleaned = True

        final, _ = session(opener, base_url)
        require(final.get("user") is None, "Session remained authenticated after account deletion")
        print(
            "Firebase cookie smoke passed: health, registration, __session persistence, "
            "signed CSRF, authentication, logout-by-deletion, and cleanup are working."
        )
        return 0
    except SmokeFailure as exc:
        print(f"Firebase cookie smoke failed: {exc}", file=sys.stderr)
        if registered and not cleaned:
            print(
                f"Temporary account may require cleanup: {email}",
                file=sys.stderr,
            )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
