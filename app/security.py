from __future__ import annotations

import base64
import binascii
import hashlib
import re
import secrets
import uuid
from collections.abc import Awaitable, Callable

from fastapi import HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import Settings


class RequestSizeLimitMiddleware:
    """Buffer and enforce the request-body ceiling before endpoint parsing.

    Application request bodies are small JSON documents or WebRTC SDP offers. Buffering at
    most the configured ceiling gives a reliable limit even when Content-Length
    is absent, while rejecting an oversized declared length before reading it.
    """

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.max_bytes = settings.max_request_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        raw_length = headers.get(b"content-length")
        if raw_length is not None:
            try:
                declared_length = int(raw_length.decode("ascii"))
            except (UnicodeDecodeError, ValueError):
                await JSONResponse(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    content={"detail": "Invalid Content-Length header."},
                )(scope, receive, send)
                return
            if declared_length < 0:
                await JSONResponse(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    content={"detail": "Invalid Content-Length header."},
                )(scope, receive, send)
                return
            if declared_length > self.max_bytes:
                await JSONResponse(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    content={"detail": "Request body is too large."},
                )(scope, receive, send)
                return

        if scope.get("method", "GET").upper() in {"GET", "HEAD", "OPTIONS"}:
            await self.app(scope, receive, send)
            return

        buffered: list[Message] = []
        received_bytes = 0
        while True:
            message = await receive()
            buffered.append(message)
            if message["type"] == "http.disconnect":
                break
            if message["type"] != "http.request":
                continue
            received_bytes += len(message.get("body", b""))
            if received_bytes > self.max_bytes:
                await JSONResponse(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    content={"detail": "Request body is too large."},
                )(scope, receive, send)
                return
            if not message.get("more_body", False):
                break

        index = 0

        async def replay_receive() -> Message:
            nonlocal index
            if index < len(buffered):
                message = buffered[index]
                index += 1
                return message
            return await receive()

        await self.app(scope, replay_receive, send)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: Callable[..., Awaitable[Response]], settings: Settings) -> None:
        super().__init__(app)
        self.settings = settings

    async def dispatch(self, request: Request, call_next: Callable[..., Awaitable[Response]]) -> Response:
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))[:128]
        request.state.request_id = request_id

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = (
            "camera=(), geolocation=(), payment=(), usb=(), microphone=(self)"
        )
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "font-src 'self'; "
            "connect-src 'self' https://api.openai.com wss://api.openai.com; "
            "media-src 'self' blob:; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'none'"
        )
        if self.settings.environment == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.url.path.startswith("/api/") or request.url.path == "/readyz":
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path == "/" or response.headers.get("content-type", "").startswith("text/html"):
            response.headers["Cache-Control"] = "no-cache"
        elif request.url.path == "/presentation.pdf":
            response.headers["Cache-Control"] = "public, max-age=300"
        return response


_CSRF_SALT = "ai-advantage-csrf-v2"
_URLSAFE_SEGMENT = re.compile(r"^[A-Za-z0-9_-]+$")


def is_canonical_urlsafe_token(token: str) -> bool:
    """Reject alternate Base64 spellings before verifying a signed URL-safe token.

    URL-safe Base64 can have multiple textual encodings for the same byte string
    when unused trailing bits are ignored. A cryptographic signature may therefore
    verify after the last character has been changed to a non-canonical equivalent.
    Re-encoding every segment closes that ambiguity for CSRF and session tokens.
    """

    if not token or len(token) > 8192:
        return False
    segments = token.split(".")
    if len(segments) < 2:
        return False
    for index, segment in enumerate(segments):
        # itsdangerous prefixes compressed payloads with a dot, creating one empty
        # first segment. Empty segments anywhere else are invalid.
        if not segment:
            if index == 0:
                continue
            return False
        if not _URLSAFE_SEGMENT.fullmatch(segment):
            return False
        try:
            padded = segment + ("=" * (-len(segment) % 4))
            decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
        except (ValueError, UnicodeEncodeError, binascii.Error):
            return False
        canonical = base64.urlsafe_b64encode(decoded).decode("ascii").rstrip("=")
        if not secrets.compare_digest(canonical, segment):
            return False
    return True


def _csrf_binding(request: Request, settings: Settings) -> str:
    """Bind the readable CSRF token to the browser's Firebase-safe session cookie."""

    raw_session = request.cookies.get(settings.session_cookie_name) or request.cookies.get(
        settings.legacy_session_cookie_name
    )
    if not raw_session:
        return "guest"
    return hashlib.sha256(raw_session.encode("utf-8")).hexdigest()


def create_csrf_token(request: Request, settings: Settings) -> str:
    """Return a signed CSRF token without creating a second browser cookie.

    Firebase Hosting strips every incoming cookie except ``__session`` before a
    request reaches Cloud Run. A signed custom-header token preserves CSRF
    protection while keeping authentication compatible with that proxy.
    """

    serializer = URLSafeTimedSerializer(settings.session_secret, salt=_CSRF_SALT)
    return serializer.dumps(
        {
            "binding": _csrf_binding(request, settings),
            "nonce": secrets.token_urlsafe(24),
        }
    )


def clear_legacy_csrf_cookie(response: Response, settings: Settings) -> None:
    """Remove the obsolete V3.0.2 double-submit cookie during migration."""

    response.delete_cookie(
        key=settings.csrf_cookie_name,
        path="/",
        secure=settings.secure_cookies,
        samesite="lax",
    )


def verify_csrf(request: Request, settings: Settings) -> None:
    header_token = request.headers.get("X-CSRF-Token")
    if not header_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token. Refresh the page and try again.",
        )

    if not is_canonical_urlsafe_token(header_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token. Refresh the page and try again.",
        )

    serializer = URLSafeTimedSerializer(settings.session_secret, salt=_CSRF_SALT)
    try:
        payload = serializer.loads(
            header_token,
            max_age=settings.session_max_age_seconds,
        )
    except (BadSignature, SignatureExpired):
        payload = None

    received_binding = str(payload.get("binding") or "") if isinstance(payload, dict) else ""
    expected_binding = _csrf_binding(request, settings)
    if not received_binding or not secrets.compare_digest(received_binding, expected_binding):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token. Refresh the page and try again.",
        )


def request_identity(request: Request, user_id: str | None = None) -> str:
    if user_id:
        return f"user:{user_id}"
    forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
    client_host = forwarded or (request.client.host if request.client else "unknown")
    return f"ip:{client_host[:128]}"
