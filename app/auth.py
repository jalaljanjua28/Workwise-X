from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import Settings
from app.models import PublicUser, SessionRecord, UserRecord
from app.security import is_canonical_urlsafe_token
from app.storage.base import Storage

_password_hasher = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)


def normalize_email(email: str) -> str:
    return email.strip().casefold()


def user_id_from_email(email: str) -> str:
    return hashlib.sha256(normalize_email(email).encode("utf-8")).hexdigest()[:40]


def safety_identifier(raw_identifier: str) -> str:
    return hashlib.sha256(raw_identifier.encode("utf-8")).hexdigest()


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def effective_role(user: UserRecord, settings: Settings | None = None) -> str:
    # ADMIN_EMAILS is the production source of truth. Persisting the derived role
    # improves observability, but removing an address from configuration must
    # revoke administrator access on the next authenticated request.
    if settings is not None:
        return (
            "platform_admin"
            if normalize_email(str(user.email)) in settings.admin_email_set
            else "user"
        )
    return user.role


def make_user(
    name: str,
    email: str,
    password: str,
    settings: Settings | None = None,
) -> UserRecord:
    normalized_email = normalize_email(email)
    now = datetime.now(timezone.utc)
    role = "platform_admin" if settings and normalized_email in settings.admin_email_set else "user"
    return UserRecord(
        id=user_id_from_email(normalized_email),
        name=name,
        email=normalized_email,
        password_hash=hash_password(password),
        created_at=now,
        updated_at=now,
        role=role,
        email_verified=False,
        status="active",
        consent_version=settings.consent_version if settings else "legacy",
        privacy_version=settings.privacy_version if settings else "legacy",
        auth_generation=1,
    )


class SessionManager:
    """Signed browser cookies backed by revocable server-side session records.

    V1/V2 stateless cookies remain readable for migration continuity, but every
    V3 registration or login creates a tracked session that users can revoke.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.serializer = URLSafeTimedSerializer(
            settings.session_secret,
            salt="ai-advantage-session-v3",
        )
        self.legacy_serializer = URLSafeTimedSerializer(
            settings.session_secret,
            salt="ai-advantage-session-v1",
        )

    def create_token(self, user_id: str, session_id: str) -> str:
        return self.serializer.dumps({"uid": user_id, "sid": session_id, "v": 3})

    def decode_payload(self, token: str) -> dict[str, str] | None:
        if not is_canonical_urlsafe_token(token):
            return None
        try:
            payload: dict[str, Any] = self.serializer.loads(
                token,
                max_age=self.settings.session_max_age_seconds,
            )
            uid = str(payload.get("uid") or "")
            sid = str(payload.get("sid") or "")
            if uid and sid:
                return {"uid": uid, "sid": sid, "version": "3"}
        except (BadSignature, SignatureExpired):
            pass
        try:
            payload = self.legacy_serializer.loads(
                token,
                max_age=self.settings.session_max_age_seconds,
            )
            uid = str(payload.get("uid") or "")
            if uid:
                return {"uid": uid, "sid": "", "version": "legacy"}
        except (BadSignature, SignatureExpired):
            return None
        return None

    def _ip_hash(self, request: Request) -> str:
        host = request.client.host if request.client else "unknown"
        forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
        raw = forwarded or host
        return hashlib.sha256(f"{self.settings.session_secret}:{raw}".encode("utf-8")).hexdigest()

    def create_session(self, request: Request, storage: Storage, user_id: str) -> SessionRecord:
        now = datetime.now(timezone.utc)
        record = SessionRecord(
            id=secrets.token_urlsafe(24),
            user_id=user_id,
            created_at=now,
            expires_at=now + timedelta(seconds=self.settings.session_max_age_seconds),
            last_seen_at=now,
            user_agent=request.headers.get("user-agent", "Unknown browser")[:300],
            ip_hash=self._ip_hash(request),
        )
        storage.save_session(record)
        return record

    def set_session_cookie(
        self,
        response: Response,
        user_id: str,
        request: Request,
        storage: Storage,
    ) -> SessionRecord:
        record = self.create_session(request, storage, user_id)
        response.set_cookie(
            key=self.settings.session_cookie_name,
            value=self.create_token(user_id, record.id),
            max_age=self.settings.session_max_age_seconds,
            httponly=True,
            secure=self.settings.secure_cookies,
            samesite="lax",
            path="/",
        )
        return record

    def _request_token(self, request: Request) -> str | None:
        return request.cookies.get(self.settings.session_cookie_name) or request.cookies.get(
            self.settings.legacy_session_cookie_name
        )

    def clear_session_cookie(self, response: Response) -> None:
        cookie_names = {
            self.settings.session_cookie_name,
            self.settings.legacy_session_cookie_name,
        }
        for cookie_name in cookie_names:
            response.delete_cookie(
                key=cookie_name,
                path="/",
                secure=self.settings.secure_cookies,
                samesite="lax",
            )

    def current_session(self, request: Request, storage: Storage) -> SessionRecord | None:
        token = self._request_token(request)
        if not token:
            return None
        payload = self.decode_payload(token)
        if not payload or not payload.get("sid"):
            return None
        record = storage.get_session(payload["sid"])
        now = datetime.now(timezone.utc)
        if (
            not record
            or record.user_id != payload["uid"]
            or record.revoked_at is not None
            or record.expires_at <= now
        ):
            return None
        if (now - record.last_seen_at).total_seconds() >= 3600:
            record = record.model_copy(update={"last_seen_at": now})
            storage.save_session(record)
        return record

    def current_user(self, request: Request, storage: Storage) -> UserRecord | None:
        token = self._request_token(request)
        if not token:
            return None
        payload = self.decode_payload(token)
        if not payload:
            return None
        if payload.get("sid"):
            session = self.current_session(request, storage)
            if not session:
                return None
        user = storage.get_user_by_id(payload["uid"])
        if not user or user.status != "active":
            return None
        # Legacy V1/V2 cookies are accepted only until the account completes its
        # first V3 password-authenticated login or changes its password. This
        # preserves upgrade continuity without allowing an old stateless cookie
        # to survive a security-sensitive credential event.
        if payload.get("version") == "legacy" and user.auth_generation > 0:
            return None
        role = effective_role(user, self.settings)
        if role != user.role:
            user = user.model_copy(update={"role": role, "updated_at": datetime.now(timezone.utc)})
            storage.update_user(user)
        return user

    def revoke_current(self, request: Request, storage: Storage) -> None:
        token = self._request_token(request)
        if not token:
            return
        payload = self.decode_payload(token)
        if payload and payload.get("sid"):
            storage.revoke_session(payload["uid"], payload["sid"])

    def require_user(self, request: Request, storage: Storage) -> UserRecord:
        user = self.current_user(request, storage)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Sign in to access this feature.",
            )
        return user


def public_user(user: UserRecord, settings: Settings | None = None) -> PublicUser:
    return PublicUser(
        id=user.id,
        name=user.name,
        email=user.email,
        created_at=user.created_at,
        role=effective_role(user, settings),
        email_verified=user.email_verified,
        status=user.status,
        consent_version=user.consent_version,
        privacy_version=user.privacy_version,
    )
