from __future__ import annotations

import hashlib
import json
import logging
import secrets
import uuid
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from functools import partial
from typing import Any, Awaitable, Callable
from urllib.parse import quote

from fastapi import FastAPI, Header, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app.auth import (
    SessionManager,
    effective_role,
    hash_password,
    hash_token,
    public_user,
    verify_password,
)
from app.config import Settings
from app.models import (
    AccountDeleteRequest,
    AccountProfileUpdateRequest,
    AdminCalibrationNoteRequest,
    AuthTokenRecord,
    BookingCreateRequest,
    BookingRecord,
    BookingStatusUpdateRequest,
    ChangePasswordRequest,
    ConsultantApplicationRequest,
    ConsultantProfileRecord,
    ConsultantStatusUpdateRequest,
    ContentOverrideRecord,
    ContentOverrideRequest,
    EmailRequest,
    EndorsementCreateRequest,
    EndorsementRecord,
    EvidenceReviewRequest,
    EvidenceStatus,
    EvidenceStatusUpdateRequest,
    IntelligenceItemInput,
    IntelligenceItemRecord,
    IntelligenceStatusUpdateRequest,
    JoinOrganizationRequest,
    LabAttemptRecord,
    LabSubmissionRequest,
    OrganizationAssignmentCreateRequest,
    OrganizationAssignmentRecord,
    OrganizationCreateRequest,
    OrganizationMembership,
    OrganizationMembershipUpdateRequest,
    OrganizationPolicyUpdateRequest,
    OrganizationRecord,
    PassportEvidenceCreate,
    PassportEvidenceRecord,
    PassportShareCreateRequest,
    PassportShareRecord,
    PasswordResetConfirmRequest,
    TokenConfirmRequest,
    UserRecord,
    UserStatusUpdateRequest,
)
from app.rate_limit import FixedWindowRateLimiter
from app.security import request_identity, verify_csrf
from app.services.catalog import CatalogService
from app.services.email_service import EmailService
from app.services.platform_catalog import PlatformCatalogService
from app.services.quota import QuotaService
from app.storage.base import Storage

logger = logging.getLogger(__name__)


def register_platform_routes(
    app: FastAPI,
    *,
    settings: Settings,
    storage: Storage,
    catalog: CatalogService,
    platform_catalog: PlatformCatalogService,
    sessions: SessionManager,
    limiter: FixedWindowRateLimiter,
    email_service: EmailService,
    quota_service: QuotaService,
) -> None:
    """Register the V3 platform modules on the same application and data layer.

    The route set is deliberately registered before the SPA fallback. Every
    state-changing endpoint uses the same CSRF, authentication, audit and
    persistence conventions as the retained V2 assessment workspace.
    """

    async def call(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        return await run_in_threadpool(partial(func, *args, **kwargs))

    def now() -> datetime:
        return datetime.now(timezone.utc)

    def iso(value: datetime | None = None) -> str:
        return (value or now()).isoformat()

    async def current_user(request: Request) -> UserRecord | None:
        return await call(sessions.current_user, request, storage)

    async def require_authenticated(request: Request) -> UserRecord:
        user = await current_user(request)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Sign in to access this platform feature.",
            )
        return user

    async def require_user(request: Request) -> UserRecord:
        user = await require_authenticated(request)
        if settings.require_email_verification and not user.email_verified:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Verify your email before using this feature.",
            )
        return user

    async def require_admin(request: Request) -> UserRecord:
        user = await require_user(request)
        if effective_role(user, settings) != "platform_admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Platform administrator access is required.",
            )
        return user

    def csrf(request: Request) -> None:
        verify_csrf(request, settings)

    def stable_slug(value: str) -> str:
        cleaned = "-".join(
            part for part in "".join(c.lower() if c.isalnum() else " " for c in value).split() if part
        )
        return (cleaned[:55] or "organization") + "-" + secrets.token_hex(3)

    def safe_external_url(value: str | None, *, allow_internal: bool = False) -> str | None:
        if not value:
            return None
        cleaned = value.strip()
        if allow_internal and cleaned.startswith("internal://"):
            return cleaned
        if not (cleaned.startswith("https://") or cleaned.startswith("http://localhost")):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Links must use HTTPS.",
            )
        return cleaned

    async def audit(
        actor: UserRecord | None,
        action: str,
        object_type: str,
        object_id: str,
        *,
        organization_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        event_id = str(uuid.uuid4())
        payload = {
            "id": event_id,
            "user_id": actor.id if actor else None,
            "actor_email": str(actor.email) if actor else "system",
            "action": action,
            "object_type": object_type,
            "object_id": object_id,
            "organization_id": organization_id,
            "details": details or {},
            "status": "recorded",
            "created_at": iso(),
            "updated_at": iso(),
        }
        await call(storage.save_entity, "audit_events", event_id, payload)

    def current_session_id(request: Request) -> str | None:
        token = request.cookies.get(settings.session_cookie_name)
        payload = sessions.decode_payload(token) if token else None
        return payload.get("sid") if payload else None

    async def issue_account_token(
        request: Request,
        user: UserRecord,
        purpose: str,
    ) -> dict[str, Any]:
        raw = secrets.token_urlsafe(40)
        created = now()
        ttl = (
            settings.email_verification_ttl_seconds
            if purpose == "verify_email"
            else settings.auth_token_ttl_seconds
        )
        record = AuthTokenRecord(
            id=str(uuid.uuid4()),
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(raw),
            created_at=created,
            expires_at=created + timedelta(seconds=ttl),
        )
        await call(storage.save_auth_token, record)
        base = (settings.public_base_url or str(request.base_url)).rstrip("/")
        parameter = "verify_email" if purpose == "verify_email" else "reset_password"
        url = f"{base}/#{parameter}={quote(raw)}"
        result = await call(
            email_service.send_account_link,
            user=user,
            purpose=purpose,
            url=url,
        )
        await audit(user, f"account.{purpose}.requested", "user", user.id)
        return result

    async def claim_valid_auth_token(raw: str, purpose: str) -> AuthTokenRecord:
        record = await call(storage.claim_auth_token, hash_token(raw), purpose)
        if not record:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This account link is invalid or has expired.",
            )
        return record

    async def approved_consultant_for_user(user_id: str) -> dict[str, Any] | None:
        items = await call(
            storage.list_entities,
            "consultants",
            filters={"user_id": user_id},
            limit=10,
        )
        return next((item for item in items if item.get("status") == "approved"), None)

    async def require_consultant_review_relationship(
        consultant: dict[str, Any],
        evidence: dict[str, Any],
    ) -> None:
        track_id = str(evidence.get("track_id") or "")
        supported_tracks = {str(item) for item in consultant.get("track_ids", [])}
        if "*" not in supported_tracks and track_id not in supported_tracks:
            raise HTTPException(
                status_code=403,
                detail="This evidence is outside the consultant's approved professional tracks.",
            )
        owner_id = str(evidence.get("user_id") or "")
        bookings = await call(
            storage.list_entities,
            "bookings",
            filters={"user_id": owner_id},
            limit=1000,
        )
        has_relationship = any(
            str(item.get("consultant_id")) == str(consultant.get("id"))
            and item.get("status") in {"accepted", "completed"}
            for item in bookings
        )
        if not has_relationship:
            raise HTTPException(
                status_code=403,
                detail="An accepted or completed platform booking with the evidence owner is required before review or endorsement.",
            )

    async def membership_for(user_id: str, organization_id: str) -> dict[str, Any] | None:
        items = await call(
            storage.list_entities,
            "memberships",
            filters={"user_id": user_id},
            limit=500,
        )
        return next(
            (
                item
                for item in items
                if item.get("organization_id") == organization_id
                and item.get("status", "active") == "active"
            ),
            None,
        )

    async def require_org_member(
        request: Request,
        organization_id: str,
    ) -> tuple[UserRecord, dict[str, Any], dict[str, Any]]:
        user = await require_user(request)
        organization = await call(storage.get_entity, "organizations", organization_id)
        if not organization or organization.get("status") != "active":
            raise HTTPException(status_code=404, detail="Organization not found.")
        membership = await membership_for(user.id, organization_id)
        if not membership:
            raise HTTPException(status_code=403, detail="You are not an active member of this organization.")
        return user, organization, membership

    async def require_org_role(
        request: Request,
        organization_id: str,
        allowed: set[str],
    ) -> tuple[UserRecord, dict[str, Any], dict[str, Any]]:
        user, organization, membership = await require_org_member(request, organization_id)
        if membership.get("role") not in allowed and effective_role(user, settings) != "platform_admin":
            raise HTTPException(status_code=403, detail="Organization administrator access is required.")
        return user, organization, membership

    # ------------------------------------------------------------------
    # Platform home and usage controls
    # ------------------------------------------------------------------

    @app.get("/api/platform")
    async def platform_home(request: Request) -> dict[str, Any]:
        user = await current_user(request)
        passport_count = 0
        organization_count = 0
        attempt_count = 0
        if user:
            passport_count = len(
                await call(storage.list_entities, "passport_evidence", filters={"user_id": user.id}, limit=1000)
            )
            organization_count = len(
                [
                    item
                    for item in await call(
                        storage.list_entities,
                        "memberships",
                        filters={"user_id": user.id},
                        limit=1000,
                    )
                    if item.get("status", "active") == "active"
                ]
            )
            attempt_count = len(
                await call(storage.list_entities, "lab_attempts", filters={"user_id": user.id}, limit=1000)
            )
        return {
            "version": settings.app_version,
            "modules": [
                {"id": "readiness", "name": "AI readiness and 90-day workspace", "retained_from_v2": True},
                {"id": "account", "name": "Trust, accounts and administration"},
                {"id": "passport", "name": "Professional AI Skill Passport"},
                {"id": "labs", "name": "Guided professional labs"},
                {"id": "marketplace", "name": "Human consultant marketplace"},
                {"id": "organizations", "name": "Company and institution workspace"},
                {"id": "intelligence", "name": "Dated career-intelligence feed"},
            ],
            "catalog_counts": {
                "career_tracks": len(catalog.tracks),
                "tools": len(catalog.tools),
                "resources": len(catalog.resources),
                "labs": len(platform_catalog.labs()),
                "consultants": len(platform_catalog.consultants()),
                "intelligence_items": len(platform_catalog.intelligence()),
            },
            "user_workspace": {
                "passport_evidence": passport_count,
                "lab_attempts": attempt_count,
                "organizations": organization_count,
            }
            if user
            else None,
        }

    @app.get("/api/usage")
    async def usage(request: Request) -> dict[str, Any]:
        user = await current_user(request)
        identity = request_identity(request, user.id if user else None)
        snapshot = await call(quota_service.snapshot, identity)
        return snapshot.model_dump(mode="json")

    # ------------------------------------------------------------------
    # Phase 1: account lifecycle, sessions, data rights and administration
    # ------------------------------------------------------------------

    @app.post("/api/auth/verification/request")
    async def request_verification(request: Request) -> dict[str, Any]:
        csrf(request)
        user = await require_authenticated(request)
        limiter.check(f"verify:{user.id}", limit=5, window_seconds=3600)
        if user.email_verified:
            return {"ok": True, "already_verified": True}
        delivery = await issue_account_token(request, user, "verify_email")
        return {"ok": True, "already_verified": False, "delivery": delivery}

    @app.post("/api/auth/verification/confirm")
    async def confirm_verification(request: Request, payload: TokenConfirmRequest) -> dict[str, Any]:
        csrf(request)
        record = await claim_valid_auth_token(payload.token, "verify_email")
        user = await call(storage.get_user_by_id, record.user_id)
        if not user or user.status != "active":
            raise HTTPException(status_code=400, detail="This account link is invalid or has expired.")
        verified_at = now()
        updated = user.model_copy(
            update={
                "email_verified": True,
                "email_verified_at": verified_at,
                "updated_at": verified_at,
            }
        )
        await call(storage.update_user, updated)
        await audit(updated, "account.email.verified", "user", updated.id)
        return {"ok": True, "user": public_user(updated, settings).model_dump(mode="json")}

    @app.post("/api/auth/password-reset/request")
    async def request_password_reset(request: Request, payload: EmailRequest) -> dict[str, Any]:
        csrf(request)
        identity = request_identity(request)
        limiter.check(f"password-reset:{identity}", limit=5, window_seconds=3600)
        user = await call(storage.get_user_by_email, str(payload.email))
        result: dict[str, Any] | None = None
        if user and user.status == "active":
            result = await issue_account_token(request, user, "reset_password")
        response = {
            "ok": True,
            "message": "If an active account exists, a one-time reset link has been sent.",
        }
        if result and settings.environment != "production":
            response["delivery"] = result
        return response

    @app.post("/api/auth/password-reset/confirm")
    async def confirm_password_reset(
        request: Request,
        payload: PasswordResetConfirmRequest,
    ) -> dict[str, Any]:
        csrf(request)
        record = await claim_valid_auth_token(payload.token, "reset_password")
        user = await call(storage.get_user_by_id, record.user_id)
        if not user or user.status != "active":
            raise HTTPException(status_code=400, detail="This account link is invalid or has expired.")
        changed_at = now()
        updated = user.model_copy(
            update={
                "password_hash": await call(hash_password, payload.new_password),
                "updated_at": changed_at,
                "auth_generation": user.auth_generation + 1,
            }
        )
        await call(storage.update_user, updated)
        await call(storage.consume_user_auth_tokens, user.id, "reset_password")
        await call(storage.revoke_user_sessions, user.id)
        await audit(updated, "account.password.reset", "user", updated.id)
        return {"ok": True, "message": "Password changed. Sign in again on your devices."}

    @app.get("/api/account/profile")
    async def account_profile(request: Request) -> dict[str, Any]:
        user = await require_authenticated(request)
        return {"user": public_user(user, settings).model_dump(mode="json")}

    @app.put("/api/account/profile")
    async def update_account_profile(
        request: Request,
        payload: AccountProfileUpdateRequest,
    ) -> dict[str, Any]:
        csrf(request)
        user = await require_authenticated(request)
        if not payload.consent_professional_data:
            raise HTTPException(
                status_code=422,
                detail="Professional-data consent is required for active assessments. You may delete your account and data from Account settings.",
            )
        updated = user.model_copy(
            update={
                "name": payload.name,
                "consent_version": settings.consent_version,
                "privacy_version": settings.privacy_version,
                "updated_at": now(),
            }
        )
        await call(storage.update_user, updated)
        await audit(updated, "account.profile.updated", "user", updated.id)
        return {"user": public_user(updated, settings).model_dump(mode="json")}

    @app.post("/api/account/change-password")
    async def change_password(request: Request, payload: ChangePasswordRequest) -> dict[str, Any]:
        csrf(request)
        user = await require_authenticated(request)
        valid = await call(verify_password, user.password_hash, payload.current_password)
        if not valid:
            raise HTTPException(status_code=401, detail="Current password is incorrect.")
        if payload.current_password == payload.new_password:
            raise HTTPException(status_code=422, detail="Choose a different password.")
        updated = user.model_copy(
            update={
                "password_hash": await call(hash_password, payload.new_password),
                "updated_at": now(),
                "auth_generation": user.auth_generation + 1,
            }
        )
        await call(storage.update_user, updated)
        active_session = current_session_id(request)
        await call(storage.revoke_user_sessions, user.id, active_session)
        await audit(updated, "account.password.changed", "user", updated.id)
        return {"ok": True, "other_sessions_revoked": True}

    @app.get("/api/account/sessions")
    async def account_sessions(request: Request) -> dict[str, Any]:
        user = await require_authenticated(request)
        active_id = current_session_id(request)
        records = await call(storage.list_sessions, user.id)
        return {
            "items": [
                {
                    "id": item.id,
                    "created_at": item.created_at.isoformat(),
                    "expires_at": item.expires_at.isoformat(),
                    "last_seen_at": item.last_seen_at.isoformat(),
                    "user_agent": item.user_agent,
                    "revoked_at": item.revoked_at.isoformat() if item.revoked_at else None,
                    "current": item.id == active_id,
                }
                for item in records
            ]
        }

    @app.delete("/api/account/sessions/{session_id}")
    async def revoke_account_session(request: Request, session_id: str) -> JSONResponse:
        csrf(request)
        user = await require_authenticated(request)
        record = await call(storage.get_session, session_id)
        if not record or record.user_id != user.id:
            raise HTTPException(status_code=404, detail="Session not found.")
        await call(storage.revoke_session, user.id, session_id)
        await audit(user, "account.session.revoked", "session", session_id)
        response = JSONResponse({"ok": True, "signed_out_current_device": session_id == current_session_id(request)})
        if session_id == current_session_id(request):
            sessions.clear_session_cookie(response)
        return response

    @app.get("/api/account/export")
    async def export_account(request: Request) -> JSONResponse:
        user = await require_authenticated(request)
        assessments = await call(storage.list_assessments, user.id, 1000)
        progress = []
        for assessment in assessments:
            item = await call(storage.get_progress, user.id, assessment.id)
            if item:
                progress.append(item.model_dump(mode="json"))

        evidence = await call(
            storage.list_entities,
            "passport_evidence",
            filters={"user_id": user.id},
            limit=1000,
        )
        shares = await call(
            storage.list_entities,
            "passport_shares",
            filters={"user_id": user.id},
            limit=1000,
        )
        shares = [
            {key: value for key, value in item.items() if key != "token_hash"}
            for item in shares
        ]
        attempts = await call(
            storage.list_entities,
            "lab_attempts",
            filters={"user_id": user.id},
            limit=1000,
        )
        consultant_profiles = await call(
            storage.list_entities,
            "consultants",
            filters={"user_id": user.id},
            limit=1000,
        )
        consultant_ids = {str(item.get("id")) for item in consultant_profiles}

        all_bookings = await call(storage.list_entities, "bookings", limit=1000)
        bookings = [
            item
            for item in all_bookings
            if item.get("user_id") == user.id or item.get("consultant_user_id") == user.id
        ]
        all_endorsements = await call(storage.list_entities, "endorsements", limit=1000)
        endorsements = [
            item
            for item in all_endorsements
            if item.get("user_id") == user.id
            or str(item.get("consultant_id")) in consultant_ids
        ]

        memberships = await call(
            storage.list_entities,
            "memberships",
            filters={"user_id": user.id},
            limit=1000,
        )
        organization_ids = {
            str(item.get("organization_id"))
            for item in memberships
            if item.get("organization_id")
        }
        organizations = await call(
            storage.list_entities,
            "organizations",
            filters={"owner_user_id": user.id},
            limit=1000,
        )
        organization_ids.update(
            str(item.get("id")) for item in organizations if item.get("id")
        )
        all_assignments = await call(storage.list_entities, "assignments", limit=1000)
        assignments = [
            item
            for item in all_assignments
            if item.get("created_by") == user.id
            or str(item.get("organization_id")) in organization_ids
        ]
        audit_events = await call(
            storage.list_entities,
            "audit_events",
            filters={"user_id": user.id},
            limit=1000,
        )
        all_feedback = await call(storage.list_feedback, 5000)
        feedback = [item for item in all_feedback if item.get("user_id") == user.id]
        session_records = await call(storage.list_sessions, user.id)
        exported_sessions = [
            {
                "id": item.id,
                "created_at": item.created_at.isoformat(),
                "expires_at": item.expires_at.isoformat(),
                "last_seen_at": item.last_seen_at.isoformat(),
                "user_agent": item.user_agent,
                "revoked_at": item.revoked_at.isoformat() if item.revoked_at else None,
            }
            for item in session_records
        ]

        entities: dict[str, list[dict[str, Any]]] = {
            "passport_evidence": evidence,
            "passport_shares": shares,
            "lab_attempts": attempts,
            "consultants": consultant_profiles,
            "bookings": bookings,
            "endorsements": endorsements,
            "memberships": memberships,
            "organizations": organizations,
            "assignments": assignments,
            "audit_events": audit_events,
        }
        payload = {
            "exported_at": iso(),
            "platform_version": settings.app_version,
            "user": public_user(user, settings).model_dump(mode="json"),
            "assessments": [item.model_dump(mode="json") for item in assessments],
            "progress": progress,
            "sessions": exported_sessions,
            "feedback": feedback,
            "platform_records": entities,
            "export_note": (
                "Secret tokens, password hashes, session IP hashes and public-share token hashes "
                "are intentionally excluded from this portable account export."
            ),
        }
        response = JSONResponse(payload)
        response.headers["Content-Disposition"] = 'attachment; filename="ai-advantage-account-export.json"'
        return response

    @app.post("/api/account/delete")
    async def delete_account(request: Request, payload: AccountDeleteRequest) -> JSONResponse:
        csrf(request)
        user = await require_authenticated(request)
        if not await call(verify_password, user.password_hash, payload.password):
            raise HTTPException(status_code=401, detail="Password is incorrect.")

        owned_orgs = await call(
            storage.list_entities,
            "organizations",
            filters={"owner_user_id": user.id},
            limit=1000,
        )
        for organization in owned_orgs:
            organization_id = str(organization.get("id"))
            invite_digest = str(organization.get("invite_code_hash", ""))
            if invite_digest:
                await call(
                    storage.delete_entity,
                    "organization_invites",
                    f"invite-{invite_digest}",
                )
            for kind in ("memberships", "assignments"):
                linked = await call(
                    storage.list_entities,
                    kind,
                    filters={"organization_id": organization_id},
                    limit=1000,
                )
                for item in linked:
                    await call(storage.delete_entity, kind, str(item.get("id")))
            await call(storage.delete_entity, "organizations", organization_id)

        consultant_profiles = await call(
            storage.list_entities,
            "consultants",
            filters={"user_id": user.id},
            limit=20,
        )
        consultant_ids = {str(item.get("id")) for item in consultant_profiles}
        if consultant_ids:
            endorsements = await call(storage.list_entities, "endorsements", limit=2000)
            for item in endorsements:
                if str(item.get("consultant_id")) in consultant_ids:
                    await call(storage.delete_entity, "endorsements", str(item.get("id")))
            bookings = await call(storage.list_entities, "bookings", limit=2000)
            for item in bookings:
                if str(item.get("consultant_id")) in consultant_ids:
                    updated_booking = dict(item)
                    updated_booking["status"] = "cancelled"
                    updated_booking["consultant_user_id"] = "deleted"
                    updated_booking["consultant_note"] = "Consultant account deleted."
                    updated_booking["updated_at"] = iso()
                    await call(storage.save_entity, "bookings", str(item.get("id")), updated_booking)

        await audit(user, "account.deleted", "user", user.id)
        await call(storage.revoke_user_sessions, user.id)
        await call(storage.delete_user, user.id)
        response = JSONResponse({"ok": True, "message": "Your account and owned platform records were deleted."})
        sessions.clear_session_cookie(response)
        return response

    # ------------------------------------------------------------------
    # Phase 2: evidence-based Professional AI Skill Passport
    # ------------------------------------------------------------------

    @app.get("/api/passport")
    async def get_passport(request: Request) -> dict[str, Any]:
        user = await require_user(request)
        evidence = await call(
            storage.list_entities,
            "passport_evidence",
            filters={"user_id": user.id},
            limit=1000,
        )
        endorsements = await call(
            storage.list_entities,
            "endorsements",
            filters={"user_id": user.id},
            limit=1000,
        )
        status_counts = Counter(str(item.get("status", "draft")) for item in evidence)
        skills = Counter(
            skill
            for item in evidence
            if item.get("status") == "verified"
            for skill in item.get("skills", [])
        )
        time_savings = [
            max(0.0, float(item["baseline_minutes"]) - float(item["final_minutes"]))
            for item in evidence
            if item.get("baseline_minutes") is not None and item.get("final_minutes") is not None
        ]
        return {
            "owner": public_user(user, settings).model_dump(mode="json"),
            "summary": {
                "total": len(evidence),
                "draft": status_counts.get("draft", 0),
                "submitted": status_counts.get("submitted", 0),
                "verified": status_counts.get("verified", 0),
                "rejected": status_counts.get("rejected", 0),
                "endorsements": len(endorsements),
                "documented_minutes_reclaimed": round(sum(time_savings), 1),
                "verified_skills": [name for name, _ in skills.most_common(12)],
            },
            "evidence": evidence,
            "endorsements": endorsements,
        }

    @app.post("/api/passport/evidence", status_code=201)
    async def create_evidence(
        request: Request,
        payload: PassportEvidenceCreate,
    ) -> dict[str, Any]:
        csrf(request)
        user = await require_user(request)
        if not catalog.has_track(payload.track_id):
            raise HTTPException(status_code=422, detail="Select a supported professional track.")
        safe_external_url(payload.evidence_url, allow_internal=True)
        created = now()
        record = PassportEvidenceRecord(
            **payload.model_dump(),
            id=str(uuid.uuid4()),
            user_id=user.id,
            status=EvidenceStatus.draft,
            created_at=created,
            updated_at=created,
        )
        await call(storage.save_entity, "passport_evidence", record.id, record.model_dump(mode="json"))
        await audit(user, "passport.evidence.created", "passport_evidence", record.id)
        return {"evidence": record.model_dump(mode="json")}

    @app.put("/api/passport/evidence/{evidence_id}")
    async def update_evidence(
        request: Request,
        evidence_id: str,
        payload: PassportEvidenceCreate,
    ) -> dict[str, Any]:
        csrf(request)
        user = await require_user(request)
        existing = await call(storage.get_entity, "passport_evidence", evidence_id)
        if not existing or existing.get("user_id") != user.id:
            raise HTTPException(status_code=404, detail="Evidence not found.")
        if existing.get("status") == "verified":
            raise HTTPException(status_code=409, detail="Verified evidence is locked. Create a new revision instead.")
        if not catalog.has_track(payload.track_id):
            raise HTTPException(status_code=422, detail="Select a supported professional track.")
        safe_external_url(payload.evidence_url, allow_internal=True)
        updated = PassportEvidenceRecord(
            **payload.model_dump(),
            id=evidence_id,
            user_id=user.id,
            status=EvidenceStatus.draft,
            reviewer_id=None,
            reviewer_note="",
            created_at=existing.get("created_at", iso()),
            updated_at=now(),
            verified_at=None,
        )
        await call(storage.save_entity, "passport_evidence", evidence_id, updated.model_dump(mode="json"))
        await audit(user, "passport.evidence.updated", "passport_evidence", evidence_id)
        return {"evidence": updated.model_dump(mode="json")}

    @app.patch("/api/passport/evidence/{evidence_id}/status")
    async def update_evidence_status(
        request: Request,
        evidence_id: str,
        payload: EvidenceStatusUpdateRequest,
    ) -> dict[str, Any]:
        csrf(request)
        user = await require_user(request)
        existing = await call(storage.get_entity, "passport_evidence", evidence_id)
        if not existing or existing.get("user_id") != user.id:
            raise HTTPException(status_code=404, detail="Evidence not found.")
        if existing.get("status") == "verified":
            raise HTTPException(status_code=409, detail="Verified evidence is locked.")
        existing["status"] = payload.status
        existing["reviewer_id"] = None
        existing["reviewer_note"] = ""
        existing["verified_at"] = None
        existing["updated_at"] = iso()
        await call(storage.save_entity, "passport_evidence", evidence_id, existing)
        await audit(user, f"passport.evidence.{payload.status}", "passport_evidence", evidence_id)
        return {"evidence": existing}

    @app.delete("/api/passport/evidence/{evidence_id}")
    async def delete_evidence(request: Request, evidence_id: str) -> dict[str, Any]:
        csrf(request)
        user = await require_user(request)
        existing = await call(storage.get_entity, "passport_evidence", evidence_id)
        if not existing or existing.get("user_id") != user.id:
            raise HTTPException(status_code=404, detail="Evidence not found.")
        await call(storage.delete_entity, "passport_evidence", evidence_id)
        endorsements = await call(storage.list_entities, "endorsements", limit=2000)
        for item in endorsements:
            if item.get("evidence_id") == evidence_id:
                await call(storage.delete_entity, "endorsements", str(item.get("id")))
        await audit(user, "passport.evidence.deleted", "passport_evidence", evidence_id)
        return {"ok": True}

    @app.post("/api/passport/evidence/{evidence_id}/review")
    async def review_evidence(
        request: Request,
        evidence_id: str,
        payload: EvidenceReviewRequest,
    ) -> dict[str, Any]:
        csrf(request)
        reviewer = await require_user(request)
        is_admin = effective_role(reviewer, settings) == "platform_admin"
        consultant = await approved_consultant_for_user(reviewer.id)
        if not is_admin and not consultant:
            raise HTTPException(status_code=403, detail="An approved consultant or platform administrator is required.")
        evidence = await call(storage.get_entity, "passport_evidence", evidence_id)
        if not evidence:
            raise HTTPException(status_code=404, detail="Evidence not found.")
        if evidence.get("user_id") == reviewer.id:
            raise HTTPException(status_code=409, detail="You cannot independently verify your own evidence.")
        if evidence.get("status") != "submitted":
            raise HTTPException(status_code=409, detail="Evidence must be submitted before review.")
        if consultant and not is_admin:
            await require_consultant_review_relationship(consultant, evidence)
        decision = payload.decision
        evidence["status"] = decision
        evidence["reviewer_id"] = reviewer.id
        evidence["reviewer_note"] = payload.reviewer_note
        evidence["verified_at"] = iso() if decision == "verified" else None
        evidence["updated_at"] = iso()
        await call(storage.save_entity, "passport_evidence", evidence_id, evidence)
        await audit(reviewer, f"passport.evidence.{decision}", "passport_evidence", evidence_id)
        return {"evidence": evidence}

    @app.get("/api/passport/shares")
    async def list_passport_shares(request: Request) -> dict[str, Any]:
        user = await require_user(request)
        items = await call(
            storage.list_entities,
            "passport_shares",
            filters={"user_id": user.id},
            limit=200,
        )
        return {
            "items": [
                {key: value for key, value in item.items() if key != "token_hash"}
                for item in items
            ]
        }

    @app.post("/api/passport/shares", status_code=201)
    async def create_passport_share(
        request: Request,
        payload: PassportShareCreateRequest,
    ) -> dict[str, Any]:
        csrf(request)
        user = await require_user(request)
        if not settings.public_passport_enabled:
            raise HTTPException(status_code=404, detail="Public passport sharing is disabled.")
        raw_token = secrets.token_urlsafe(40)
        token_digest = hash_token(raw_token)
        created = now()
        record = PassportShareRecord(
            # Hash-addressed records make public-token lookup constant-time in
            # both Firestore and SQLite. The stored identifier reveals no raw token.
            id=f"share-{token_digest}",
            token_hash=token_digest,
            token_preview=raw_token[:6] + "…" + raw_token[-4:],
            user_id=user.id,
            label=payload.label,
            include_unverified=payload.include_unverified,
            created_at=created,
            expires_at=created + timedelta(days=payload.expires_in_days),
        )
        await call(storage.save_entity, "passport_shares", record.id, record.model_dump(mode="json"))
        base = (settings.public_base_url or str(request.base_url)).rstrip("/")
        share_url = f"{base}/passport/{quote(raw_token)}"
        await audit(user, "passport.share.created", "passport_share", record.id)
        return {
            "share": {key: value for key, value in record.model_dump(mode="json").items() if key != "token_hash"},
            "share_url": share_url,
            "notice": "This URL is shown once. Anyone with it can view the selected passport evidence until expiry or revocation.",
        }

    @app.delete("/api/passport/shares/{share_id}")
    async def revoke_passport_share(request: Request, share_id: str) -> dict[str, Any]:
        csrf(request)
        user = await require_user(request)
        item = await call(storage.get_entity, "passport_shares", share_id)
        if not item or item.get("user_id") != user.id:
            raise HTTPException(status_code=404, detail="Share not found.")
        item["revoked_at"] = iso()
        item["updated_at"] = iso()
        await call(storage.save_entity, "passport_shares", share_id, item)
        await audit(user, "passport.share.revoked", "passport_share", share_id)
        return {"ok": True}

    @app.get("/api/public/passport/{raw_token}")
    async def public_passport(raw_token: str) -> dict[str, Any]:
        if not settings.public_passport_enabled:
            raise HTTPException(status_code=404, detail="Not found.")
        token_digest = hash_token(raw_token)
        share = await call(storage.get_entity, "passport_shares", f"share-{token_digest}")
        if not share:
            # Migration fallback for UUID-addressed V3 preview shares created by
            # an earlier build. New shares never require a collection scan.
            shares = await call(storage.list_entities, "passport_shares", limit=1000)
            share = next(
                (
                    item
                    for item in shares
                    if secrets.compare_digest(str(item.get("token_hash", "")), token_digest)
                ),
                None,
            )
        if (
            not share
            or share.get("revoked_at")
            or datetime.fromisoformat(str(share.get("expires_at")).replace("Z", "+00:00")) <= now()
        ):
            raise HTTPException(status_code=404, detail="This passport link is invalid or has expired.")
        owner = await call(storage.get_user_by_id, str(share.get("user_id")))
        if not owner or owner.status != "active":
            raise HTTPException(status_code=404, detail="This passport is unavailable.")
        evidence = await call(
            storage.list_entities,
            "passport_evidence",
            filters={"user_id": owner.id},
            limit=1000,
        )
        if not share.get("include_unverified"):
            evidence = [item for item in evidence if item.get("status") == "verified"]
        public_items = []
        for item in evidence:
            cleaned = {
                key: value
                for key, value in item.items()
                if key not in {"user_id", "reviewer_id", "reviewer_note", "privacy_confirmed"}
            }
            if catalog.has_track(str(item.get("track_id"))):
                cleaned["track_name"] = catalog.track(str(item.get("track_id"))).get("name")
            public_items.append(cleaned)
        endorsements = await call(
            storage.list_entities,
            "endorsements",
            filters={"user_id": owner.id},
            limit=1000,
        )
        allowed_evidence = {str(item.get("id")) for item in evidence}
        endorsements = [item for item in endorsements if str(item.get("evidence_id")) in allowed_evidence]
        public_endorsements = [
            {
                key: value
                for key, value in item.items()
                if key not in {"user_id", "consultant_id"}
            }
            for item in endorsements
        ]
        return {
            "label": share.get("label"),
            "owner": {"name": owner.name},
            "generated_at": iso(),
            "expires_at": share.get("expires_at"),
            "evidence": public_items,
            "endorsements": public_endorsements,
            "disclaimer": "Evidence is user-submitted. Verified status records a platform review, not a professional licence or guarantee of future performance.",
        }

    # ------------------------------------------------------------------
    # Phase 3: guided professional labs
    # ------------------------------------------------------------------

    @app.get("/api/labs")
    async def list_labs(track_id: str | None = Query(default=None, max_length=80)) -> dict[str, Any]:
        if track_id and not catalog.has_track(track_id):
            raise HTTPException(status_code=422, detail="Unknown professional track.")
        return {"items": [platform_catalog.public_lab(item) for item in platform_catalog.labs(track_id)]}

    @app.get("/api/labs/{lab_id}")
    async def get_lab(lab_id: str) -> dict[str, Any]:
        item = platform_catalog.lab(lab_id)
        if not item:
            raise HTTPException(status_code=404, detail="Lab not found.")
        return {"lab": platform_catalog.public_lab(item)}

    @app.get("/api/lab-attempts")
    async def list_lab_attempts(request: Request) -> dict[str, Any]:
        user = await require_user(request)
        items = await call(
            storage.list_entities,
            "lab_attempts",
            filters={"user_id": user.id},
            limit=1000,
        )
        return {"items": items}

    @app.post("/api/labs/{lab_id}/submit", status_code=201)
    async def submit_lab(
        request: Request,
        lab_id: str,
        payload: LabSubmissionRequest,
        track_id: str = Query(..., min_length=2, max_length=80),
    ) -> dict[str, Any]:
        csrf(request)
        user = await require_user(request)
        if not catalog.has_track(track_id):
            raise HTTPException(status_code=422, detail="Select a supported professional track.")
        matching = {item["id"]: item for item in platform_catalog.labs(track_id)}
        lab = matching.get(lab_id)
        if not lab:
            raise HTTPException(status_code=422, detail="This lab is not assigned to the selected professional track.")
        limiter.check(f"lab:{user.id}", limit=30, window_seconds=3600)

        text = f"{payload.response}\n{payload.reflection}".casefold()
        keywords = [str(item).casefold() for item in lab.get("scoring_keywords", [])]
        keyword_hits = [item for item in keywords if item in text]
        checklist = [str(item) for item in lab.get("checklist", [])]
        completed = {item.strip().casefold() for item in payload.completed_checklist}
        checklist_hits = [item for item in checklist if item.casefold() in completed]
        keyword_score = round(45 * (len(keyword_hits) / max(1, len(keywords))))
        checklist_score = round(25 * (len(checklist_hits) / max(1, len(checklist))))
        depth_score = min(15, round(len(payload.response.strip()) / 90))
        reflection_score = 15 if len(payload.reflection.strip()) >= 80 else (8 if payload.reflection.strip() else 0)
        score = min(100, keyword_score + checklist_score + depth_score + reflection_score)
        pass_score = int(lab.get("pass_score", 70))
        passed = score >= pass_score
        feedback: list[str] = []
        missing_keywords = [item for item in keywords if item not in keyword_hits]
        if missing_keywords:
            feedback.append("Strengthen the submission by addressing: " + ", ".join(missing_keywords[:4]) + ".")
        if len(checklist_hits) < len(checklist):
            feedback.append("Complete and explain the remaining human-review checklist items.")
        if len(payload.reflection.strip()) < 80:
            feedback.append("Add a reflection describing what the AI missed, what you corrected and what remains risky.")
        if passed:
            feedback.insert(0, "The submission meets the automated completion threshold and is ready for independent evidence review.")
        else:
            feedback.insert(0, f"The current score is {score}; revise toward the {pass_score}-point completion threshold.")

        created = now()
        attempt = LabAttemptRecord(
            id=str(uuid.uuid4()),
            user_id=user.id,
            lab_id=lab_id,
            track_id=track_id,
            response=payload.response,
            completed_checklist=payload.completed_checklist,
            reflection=payload.reflection,
            score=score,
            passed=passed,
            feedback=feedback,
            status="completed" if passed else "submitted",
            created_at=created,
            updated_at=created,
        )
        await call(storage.save_entity, "lab_attempts", attempt.id, attempt.model_dump(mode="json"))
        evidence_id: str | None = None
        if passed:
            evidence_id = str(uuid.uuid4())
            evidence = PassportEvidenceRecord(
                id=evidence_id,
                user_id=user.id,
                title=str(lab.get("title")),
                track_id=track_id,
                evidence_type="guided_lab",
                problem=str(lab.get("synthetic_brief", "Completed a synthetic professional workflow lab."))[:2000],
                ai_contribution="Used AI or an AI-assisted planning process only within the bounded synthetic lab workflow.",
                human_contribution=(
                    "The learner produced the submission, selected the completed controls and documented professional judgment. "
                    + payload.response.strip()
                )[:2000],
                verification_performed=(
                    "Completed review controls: " + "; ".join(payload.completed_checklist)
                )[:2000],
                result=f"Automated lab score {score}/100. Independent review is still required before verification.",
                corrections_count=max(0, len(checklist) - len(checklist_hits)),
                evidence_url=f"internal://lab-attempt/{attempt.id}",
                skills=[str(item)[:80] for item in lab.get("objectives", [])[:20]],
                privacy_confirmed=True,
                status=EvidenceStatus.submitted,
                created_at=created,
                updated_at=created,
            )
            await call(storage.save_entity, "passport_evidence", evidence.id, evidence.model_dump(mode="json"))
        await audit(user, "lab.submitted", "lab_attempt", attempt.id, details={"lab_id": lab_id, "score": score})
        return {"attempt": attempt.model_dump(mode="json"), "passport_evidence_id": evidence_id}

    # ------------------------------------------------------------------
    # Phase 4: human consultant marketplace and endorsements
    # ------------------------------------------------------------------

    @app.get("/api/consultants")
    async def list_consultants(
        track_id: str | None = Query(default=None, max_length=80),
    ) -> dict[str, Any]:
        items = platform_catalog.consultants()
        if track_id:
            if not catalog.has_track(track_id):
                raise HTTPException(status_code=422, detail="Unknown professional track.")
            items = [item for item in items if track_id in item.get("track_ids", []) or "*" in item.get("track_ids", [])]
        return {
            "items": [
                {
                    key: value
                    for key, value in item.items()
                    if key not in {"user_id", "meeting_url", "approved_by", "admin_note"}
                }
                for item in items
            ],
            "notice": "Qualifications and conflicts must be independently verified. Marketplace participation is not a guarantee of advice quality.",
        }

    @app.get("/api/consultants/me")
    async def my_consultant_profile(request: Request) -> dict[str, Any]:
        user = await require_user(request)
        items = await call(storage.list_entities, "consultants", filters={"user_id": user.id}, limit=20)
        return {"profile": items[0] if items else None}

    @app.post("/api/consultants/apply", status_code=201)
    async def apply_as_consultant(
        request: Request,
        payload: ConsultantApplicationRequest,
    ) -> dict[str, Any]:
        csrf(request)
        user = await require_user(request)
        unknown = [track_id for track_id in payload.track_ids if not catalog.has_track(track_id)]
        if unknown:
            raise HTTPException(status_code=422, detail="One or more professional tracks are unsupported.")
        safe_external_url(payload.meeting_url)
        existing = await call(storage.list_entities, "consultants", filters={"user_id": user.id}, limit=20)
        created = now()
        record_id = str(existing[0].get("id")) if existing else f"consultant-{user.id}"
        record = ConsultantProfileRecord(
            **payload.model_dump(),
            id=record_id,
            user_id=user.id,
            display_name=user.name,
            status="pending",
            accepting_bookings=False,
            created_at=existing[0].get("created_at", created) if existing else created,
            updated_at=created,
        )
        await call(storage.save_entity, "consultants", record.id, record.model_dump(mode="json"))
        await audit(user, "consultant.application.submitted", "consultant", record.id)
        return {"profile": record.model_dump(mode="json")}

    @app.post("/api/bookings", status_code=201)
    async def create_booking(request: Request, payload: BookingCreateRequest) -> dict[str, Any]:
        csrf(request)
        user = await require_user(request)
        consultant = platform_catalog.consultant(payload.consultant_id)
        if not consultant or not consultant.get("accepting_bookings") or not consultant.get("user_id"):
            raise HTTPException(status_code=409, detail="This consultant is not currently accepting platform bookings.")
        if consultant.get("user_id") == user.id:
            raise HTTPException(status_code=409, detail="You cannot book your own consultant profile.")
        if payload.assessment_id:
            assessment = await call(storage.get_assessment, user.id, payload.assessment_id)
            if not assessment:
                raise HTTPException(status_code=404, detail="Assessment not found.")
        created = now()
        record = BookingRecord(
            **payload.model_dump(),
            id=str(uuid.uuid4()),
            user_id=user.id,
            consultant_user_id=str(consultant.get("user_id")),
            status="requested",
            created_at=created,
            updated_at=created,
        )
        await call(storage.save_entity, "bookings", record.id, record.model_dump(mode="json"))
        await audit(user, "booking.requested", "booking", record.id)
        return {"booking": record.model_dump(mode="json")}

    @app.get("/api/bookings")
    async def list_bookings(request: Request) -> dict[str, Any]:
        user = await require_user(request)
        outgoing = await call(storage.list_entities, "bookings", filters={"user_id": user.id}, limit=1000)
        all_bookings = await call(storage.list_entities, "bookings", limit=2000)
        incoming = [item for item in all_bookings if item.get("consultant_user_id") == user.id]
        by_id = {str(item.get("id")): item for item in outgoing + incoming}
        return {"items": list(by_id.values())}

    @app.patch("/api/bookings/{booking_id}")
    async def update_booking(
        request: Request,
        booking_id: str,
        payload: BookingStatusUpdateRequest,
    ) -> dict[str, Any]:
        csrf(request)
        user = await require_user(request)
        booking = await call(storage.get_entity, "bookings", booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found.")
        is_client = booking.get("user_id") == user.id
        is_consultant = booking.get("consultant_user_id") == user.id
        is_admin = effective_role(user, settings) == "platform_admin"
        if not is_client and not is_consultant and not is_admin:
            raise HTTPException(status_code=403, detail="You cannot update this booking.")
        current_status = str(booking.get("status", "requested"))
        if payload.status == current_status:
            return {"booking": booking}
        if is_client and not is_consultant and not is_admin:
            if payload.status != "cancelled" or current_status not in {"requested", "accepted"}:
                raise HTTPException(status_code=403, detail="Clients may cancel only requested or accepted bookings.")
        elif not is_admin:
            allowed_transitions = {
                "requested": {"accepted", "declined", "cancelled"},
                "accepted": {"completed", "cancelled"},
                "declined": set(),
                "completed": set(),
                "cancelled": set(),
            }
            if payload.status not in allowed_transitions.get(current_status, set()):
                raise HTTPException(
                    status_code=409,
                    detail=f"Booking cannot move from {current_status} to {payload.status}.",
                )
        safe_external_url(payload.meeting_url)
        booking.update(payload.model_dump())
        booking["updated_at"] = iso()
        await call(storage.save_entity, "bookings", booking_id, booking)
        await audit(user, f"booking.{payload.status}", "booking", booking_id)
        return {"booking": booking}

    @app.post("/api/consultants/endorsements", status_code=201)
    async def create_endorsement(
        request: Request,
        payload: EndorsementCreateRequest,
    ) -> dict[str, Any]:
        csrf(request)
        user = await require_user(request)
        consultant = await approved_consultant_for_user(user.id)
        if not consultant:
            raise HTTPException(status_code=403, detail="An approved consultant profile is required.")
        evidence = await call(storage.get_entity, "passport_evidence", payload.evidence_id)
        if not evidence:
            raise HTTPException(status_code=404, detail="Evidence not found.")
        if evidence.get("user_id") == user.id:
            raise HTTPException(status_code=409, detail="You cannot endorse your own evidence.")
        if evidence.get("status") not in {"submitted", "verified"}:
            raise HTTPException(status_code=409, detail="Evidence must be submitted for review.")
        await require_consultant_review_relationship(consultant, evidence)
        existing = await call(storage.list_entities, "endorsements", filters={"user_id": evidence.get("user_id")}, limit=1000)
        if any(
            item.get("evidence_id") == payload.evidence_id
            and item.get("consultant_id") == consultant.get("id")
            for item in existing
        ):
            raise HTTPException(status_code=409, detail="You already endorsed this evidence.")
        record = EndorsementRecord(
            **payload.model_dump(),
            id=str(uuid.uuid4()),
            user_id=str(evidence.get("user_id")),
            consultant_id=str(consultant.get("id")),
            consultant_name=str(consultant.get("display_name", user.name)),
            created_at=now(),
        )
        await call(storage.save_entity, "endorsements", record.id, record.model_dump(mode="json"))
        evidence["status"] = "verified"
        evidence["reviewer_id"] = user.id
        evidence["reviewer_note"] = payload.statement
        evidence["verified_at"] = iso()
        evidence["updated_at"] = iso()
        await call(storage.save_entity, "passport_evidence", payload.evidence_id, evidence)
        await audit(user, "passport.evidence.endorsed", "passport_evidence", payload.evidence_id)
        return {"endorsement": record.model_dump(mode="json"), "evidence": evidence}

    # ------------------------------------------------------------------
    # Phase 5: companies, institutions, policies, assignments and aggregates
    # ------------------------------------------------------------------

    @app.get("/api/organizations")
    async def list_organizations(request: Request) -> dict[str, Any]:
        user = await require_user(request)
        memberships = await call(
            storage.list_entities,
            "memberships",
            filters={"user_id": user.id},
            limit=1000,
        )
        active = [item for item in memberships if item.get("status", "active") == "active"]
        organizations = []
        for membership in active:
            organization = await call(storage.get_entity, "organizations", str(membership.get("organization_id")))
            if organization and organization.get("status") == "active":
                cleaned = {key: value for key, value in organization.items() if key != "invite_code_hash"}
                cleaned["membership_role"] = membership.get("role")
                organizations.append(cleaned)
        return {"items": organizations}

    @app.post("/api/organizations", status_code=201)
    async def create_organization(
        request: Request,
        payload: OrganizationCreateRequest,
    ) -> dict[str, Any]:
        csrf(request)
        user = await require_user(request)
        limiter.check(f"organization-create:{user.id}", limit=5, window_seconds=86400)
        raw_invite = secrets.token_urlsafe(24)
        invite_digest = hash_token(raw_invite)
        created = now()
        record = OrganizationRecord(
            **payload.model_dump(),
            id=str(uuid.uuid4()),
            slug=stable_slug(payload.name),
            owner_user_id=user.id,
            invite_code_hash=invite_digest,
            invite_code_preview=raw_invite[:5] + "…" + raw_invite[-4:],
            created_at=created,
            updated_at=created,
        )
        membership = OrganizationMembership(
            id=str(uuid.uuid4()),
            organization_id=record.id,
            user_id=user.id,
            role="owner",
            display_name=user.name,
            email=user.email,
            joined_at=created,
            status="active",
        )
        invite_index = {
            "id": f"invite-{invite_digest}",
            "organization_id": record.id,
            "user_id": user.id,
            "created_at": created.isoformat(),
            "updated_at": created.isoformat(),
        }
        await call(storage.save_entity, "organizations", record.id, record.model_dump(mode="json"))
        await call(storage.save_entity, "memberships", membership.id, membership.model_dump(mode="json"))
        await call(storage.save_entity, "organization_invites", invite_index["id"], invite_index)
        await audit(user, "organization.created", "organization", record.id, organization_id=record.id)
        public_org = {key: value for key, value in record.model_dump(mode="json").items() if key != "invite_code_hash"}
        return {
            "organization": public_org,
            "invite_code": raw_invite,
            "notice": "The invite code is shown once. Rotate it immediately if it is exposed.",
        }

    @app.post("/api/organizations/join")
    async def join_organization(
        request: Request,
        payload: JoinOrganizationRequest,
    ) -> dict[str, Any]:
        csrf(request)
        user = await require_user(request)
        digest = hash_token(payload.invite_code)
        invite_index = await call(storage.get_entity, "organization_invites", f"invite-{digest}")
        organization = None
        if invite_index:
            organization = await call(
                storage.get_entity,
                "organizations",
                str(invite_index.get("organization_id")),
            )
            if (
                not organization
                or organization.get("status") != "active"
                or not secrets.compare_digest(str(organization.get("invite_code_hash", "")), digest)
            ):
                organization = None
        if not organization:
            # Migration fallback for V3 preview organizations created before the
            # constant-time invite index existed. A successful match is backfilled.
            organizations = await call(
                storage.list_entities,
                "organizations",
                filters={"status": "active"},
                limit=1000,
            )
            organization = next(
                (
                    item
                    for item in organizations
                    if secrets.compare_digest(str(item.get("invite_code_hash", "")), digest)
                ),
                None,
            )
            if organization:
                index_payload = {
                    "id": f"invite-{digest}",
                    "organization_id": str(organization.get("id")),
                    "user_id": str(organization.get("owner_user_id")),
                    "created_at": iso(),
                    "updated_at": iso(),
                }
                await call(
                    storage.save_entity,
                    "organization_invites",
                    index_payload["id"],
                    index_payload,
                )
        if not organization:
            raise HTTPException(status_code=404, detail="Invite code is invalid.")
        existing = await membership_for(user.id, str(organization.get("id")))
        if existing:
            return {"organization_id": organization.get("id"), "already_member": True}
        created = now()
        membership = OrganizationMembership(
            id=str(uuid.uuid4()),
            organization_id=str(organization.get("id")),
            user_id=user.id,
            role="member",
            display_name=user.name,
            email=user.email,
            joined_at=created,
            status="active",
        )
        await call(storage.save_entity, "memberships", membership.id, membership.model_dump(mode="json"))
        await audit(
            user,
            "organization.joined",
            "membership",
            membership.id,
            organization_id=membership.organization_id,
        )
        return {"organization_id": membership.organization_id, "already_member": False}

    @app.get("/api/organizations/{organization_id}")
    async def get_organization(request: Request, organization_id: str) -> dict[str, Any]:
        user, organization, membership = await require_org_member(request, organization_id)
        members = await call(
            storage.list_entities,
            "memberships",
            filters={"organization_id": organization_id},
            limit=1000,
        )
        active_members = [item for item in members if item.get("status", "active") == "active"]
        assignments = await call(
            storage.list_entities,
            "assignments",
            filters={"organization_id": organization_id},
            limit=1000,
        )
        cleaned = {key: value for key, value in organization.items() if key != "invite_code_hash"}
        result: dict[str, Any] = {
            "organization": cleaned,
            "membership": membership,
            "member_count": len(active_members),
            "assignments": assignments,
        }
        if membership.get("role") in {"owner", "admin"} or effective_role(user, settings) == "platform_admin":
            result["members"] = active_members
        return result

    @app.post("/api/organizations/{organization_id}/invite/rotate")
    async def rotate_organization_invite(request: Request, organization_id: str) -> dict[str, Any]:
        csrf(request)
        user, organization, _ = await require_org_role(request, organization_id, {"owner", "admin"})
        raw = secrets.token_urlsafe(24)
        old_digest = str(organization.get("invite_code_hash", ""))
        new_digest = hash_token(raw)
        organization["invite_code_hash"] = new_digest
        organization["invite_code_preview"] = raw[:5] + "…" + raw[-4:]
        organization["updated_at"] = iso()
        invite_index = {
            "id": f"invite-{new_digest}",
            "organization_id": organization_id,
            "user_id": str(organization.get("owner_user_id")),
            "created_at": iso(),
            "updated_at": iso(),
        }
        await call(storage.save_entity, "organizations", organization_id, organization)
        await call(storage.save_entity, "organization_invites", invite_index["id"], invite_index)
        if old_digest and old_digest != new_digest:
            await call(storage.delete_entity, "organization_invites", f"invite-{old_digest}")
        await audit(user, "organization.invite.rotated", "organization", organization_id, organization_id=organization_id)
        return {"invite_code": raw, "invite_code_preview": organization["invite_code_preview"]}

    @app.put("/api/organizations/{organization_id}/policy")
    async def update_organization_policy(
        request: Request,
        organization_id: str,
        payload: OrganizationPolicyUpdateRequest,
    ) -> dict[str, Any]:
        csrf(request)
        user, organization, _ = await require_org_role(request, organization_id, {"owner", "admin"})
        unknown_tools = [tool_id for tool_id in payload.policy.approved_tools if tool_id not in catalog.tool_ids]
        if unknown_tools:
            raise HTTPException(status_code=422, detail="One or more approved tool IDs are not in the reviewed catalog.")
        organization["policy"] = payload.policy.model_dump(mode="json")
        organization["updated_at"] = iso()
        await call(storage.save_entity, "organizations", organization_id, organization)
        await audit(user, "organization.policy.updated", "organization", organization_id, organization_id=organization_id)
        return {"policy": organization["policy"]}

    @app.patch("/api/organizations/{organization_id}/members/{membership_id}")
    async def update_organization_member(
        request: Request,
        organization_id: str,
        membership_id: str,
        payload: OrganizationMembershipUpdateRequest,
    ) -> dict[str, Any]:
        csrf(request)
        user, _, actor_membership = await require_org_role(request, organization_id, {"owner", "admin"})
        target = await call(storage.get_entity, "memberships", membership_id)
        if not target or target.get("organization_id") != organization_id:
            raise HTTPException(status_code=404, detail="Member not found.")
        if target.get("role") == "owner":
            raise HTTPException(status_code=409, detail="The organization owner cannot be removed or reassigned here.")
        if actor_membership.get("role") == "admin" and payload.role == "admin":
            raise HTTPException(status_code=403, detail="Only the owner can appoint another organization administrator.")
        target["role"] = payload.role
        target["status"] = payload.status
        target["updated_at"] = iso()
        await call(storage.save_entity, "memberships", membership_id, target)
        await audit(user, "organization.member.updated", "membership", membership_id, organization_id=organization_id)
        return {"membership": target}

    @app.get("/api/organizations/{organization_id}/assignments")
    async def list_organization_assignments(request: Request, organization_id: str) -> dict[str, Any]:
        await require_org_member(request, organization_id)
        items = await call(
            storage.list_entities,
            "assignments",
            filters={"organization_id": organization_id},
            limit=1000,
        )
        return {"items": items}

    @app.post("/api/organizations/{organization_id}/assignments", status_code=201)
    async def create_organization_assignment(
        request: Request,
        organization_id: str,
        payload: OrganizationAssignmentCreateRequest,
    ) -> dict[str, Any]:
        csrf(request)
        user, _, _ = await require_org_role(request, organization_id, {"owner", "admin", "reviewer"})
        unknown_labs = [lab_id for lab_id in payload.lab_ids if not platform_catalog.lab(lab_id)]
        unknown_tracks = [track_id for track_id in payload.track_ids if not catalog.has_track(track_id)]
        if unknown_labs or unknown_tracks:
            raise HTTPException(status_code=422, detail="One or more lab or track IDs are unsupported.")
        created = now()
        record = OrganizationAssignmentRecord(
            **payload.model_dump(),
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            created_by=user.id,
            created_at=created,
            updated_at=created,
        )
        await call(storage.save_entity, "assignments", record.id, record.model_dump(mode="json"))
        await audit(user, "organization.assignment.created", "assignment", record.id, organization_id=organization_id)
        return {"assignment": record.model_dump(mode="json")}

    @app.get("/api/organizations/{organization_id}/dashboard")
    async def organization_dashboard(request: Request, organization_id: str) -> dict[str, Any]:
        _, organization, _ = await require_org_role(
            request,
            organization_id,
            {"owner", "admin", "reviewer"},
        )
        memberships = await call(
            storage.list_entities,
            "memberships",
            filters={"organization_id": organization_id},
            limit=1000,
        )
        active = [item for item in memberships if item.get("status", "active") == "active"]
        member_ids = [str(item.get("user_id")) for item in active]
        minimum = settings.minimum_org_aggregate_members
        if len(member_ids) < minimum:
            return {
                "organization_id": organization_id,
                "member_count": len(member_ids),
                "minimum_aggregate_members": minimum,
                "suppressed": True,
                "message": "Aggregate readiness metrics are hidden until the privacy threshold is met.",
                "policy": organization.get("policy", {}),
            }
        score_totals: Counter[str] = Counter()
        score_count = 0
        track_counts: Counter[str] = Counter()
        assessment_count = 0
        for member_id in member_ids:
            records = await call(storage.list_assessments, member_id, 100)
            assessment_count += len(records)
            if records:
                latest = records[0]
                track_counts[latest.profile.track_id] += 1
                score_data = latest.report.scores.model_dump()
                for key, value in score_data.items():
                    score_totals[key] += int(value)
                score_count += 1
        attempts = await call(storage.list_entities, "lab_attempts", limit=5000)
        member_attempts = [item for item in attempts if str(item.get("user_id")) in set(member_ids)]
        averages = {
            key: round(value / score_count, 1)
            for key, value in score_totals.items()
        } if score_count else {}
        return {
            "organization_id": organization_id,
            "member_count": len(member_ids),
            "minimum_aggregate_members": minimum,
            "suppressed": False,
            "assessment_count": assessment_count,
            "members_with_assessment": score_count,
            "track_distribution": dict(track_counts),
            "average_scores": averages,
            "lab_attempts": len(member_attempts),
            "labs_passed": sum(1 for item in member_attempts if item.get("passed")),
            "policy": organization.get("policy", {}),
            "privacy_note": "Only aggregated metrics are returned; individual concerns, reports and evidence are excluded.",
        }

    # ------------------------------------------------------------------
    # Phase 6: sourced, dated career intelligence
    # ------------------------------------------------------------------

    def public_intelligence_item(item: dict[str, Any]) -> dict[str, Any]:
        return {
            key: value
            for key, value in item.items()
            if key not in {"created_by", "updated_by"}
        }

    @app.get("/api/intelligence")
    async def list_intelligence(
        request: Request,
        track_id: str | None = Query(default=None, max_length=80),
        include_expired: bool = Query(default=False),
    ) -> dict[str, Any]:
        if track_id and not catalog.has_track(track_id):
            raise HTTPException(status_code=422, detail="Unknown professional track.")
        allow_expired = False
        if include_expired:
            user = await current_user(request)
            allow_expired = bool(user and effective_role(user, settings) == "platform_admin")
        items = platform_catalog.intelligence(track_id=track_id, include_expired=allow_expired)
        return {
            "items": [public_intelligence_item(item) for item in items],
            "notice": "Career intelligence is dated source material, not a guarantee about an individual job or investment outcome.",
        }

    @app.get("/api/intelligence/{item_id}")
    async def get_intelligence_item(item_id: str) -> dict[str, Any]:
        item = next((entry for entry in platform_catalog.intelligence() if entry.get("id") == item_id), None)
        if not item:
            raise HTTPException(status_code=404, detail="Intelligence item not found or expired.")
        return {"item": public_intelligence_item(item)}

    @app.post("/api/cron/intelligence/expire")
    async def expire_intelligence(
        request: Request,
        x_cron_secret: str | None = Header(default=None),
    ) -> dict[str, Any]:
        cron_authorized = False
        if settings.cron_secret and x_cron_secret:
            cron_authorized = secrets.compare_digest(settings.cron_secret, x_cron_secret)
        if not cron_authorized:
            user = await current_user(request)
            if not user or effective_role(user, settings) != "platform_admin":
                raise HTTPException(status_code=403, detail="Cron or administrator authorization is required.")
            csrf(request)
        today = date.today().isoformat()
        expired_ids: list[str] = []
        for item in platform_catalog.intelligence(include_expired=True):
            if item.get("status", "published") == "published" and item.get("expires_at") and str(item["expires_at"]) < today:
                item["status"] = "expired"
                item["updated_at"] = iso()
                item["updated_by"] = "cron"
                await call(storage.save_entity, "intelligence", str(item.get("id")), item)
                expired_ids.append(str(item.get("id")))
        return {"ok": True, "expired": expired_ids}

    # ------------------------------------------------------------------
    # Administrative console: content, consultants, users and calibration
    # ------------------------------------------------------------------

    @app.get("/api/admin/overview")
    async def admin_overview(request: Request) -> dict[str, Any]:
        await require_admin(request)
        users = await call(storage.list_users, 1000)
        assessments = []
        for user in users:
            assessments.extend(await call(storage.list_assessments, user.id, 200))
        feedback = await call(storage.list_feedback, 5000)
        evidence = await call(storage.list_entities, "passport_evidence", limit=5000)
        attempts = await call(storage.list_entities, "lab_attempts", limit=5000)
        organizations = await call(storage.list_entities, "organizations", limit=1000)
        consultants = await call(storage.list_entities, "consultants", limit=1000)
        return {
            "counts": {
                "users": len(users),
                "verified_users": sum(1 for user in users if user.email_verified),
                "assessments": len(assessments),
                "feedback": len(feedback),
                "passport_evidence": len(evidence),
                "verified_evidence": sum(1 for item in evidence if item.get("status") == "verified"),
                "lab_attempts": len(attempts),
                "labs_passed": sum(1 for item in attempts if item.get("passed")),
                "organizations": len([item for item in organizations if item.get("status") == "active"]),
                "pending_consultants": len([item for item in consultants if item.get("status") == "pending"]),
            },
            "ai_mode": "openai" if settings.effective_ai_enabled else "fallback",
            "catalog_reviewed": catalog.CATALOG_REVIEWED,
            "platform_version": settings.app_version,
        }

    @app.get("/api/admin/users")
    async def admin_users(request: Request, limit: int = Query(default=200, ge=1, le=1000)) -> dict[str, Any]:
        await require_admin(request)
        users = await call(storage.list_users, limit)
        return {"items": [public_user(user, settings).model_dump(mode="json") for user in users]}

    @app.patch("/api/admin/users/{user_id}/status")
    async def admin_update_user_status(
        request: Request,
        user_id: str,
        payload: UserStatusUpdateRequest,
    ) -> dict[str, Any]:
        csrf(request)
        admin = await require_admin(request)
        target = await call(storage.get_user_by_id, user_id)
        if not target:
            raise HTTPException(status_code=404, detail="User not found.")
        if target.id == admin.id and payload.status == "disabled":
            raise HTTPException(status_code=409, detail="You cannot disable your own administrator account.")
        updated = target.model_copy(update={"status": payload.status, "updated_at": now()})
        await call(storage.update_user, updated)
        if payload.status == "disabled":
            await call(storage.revoke_user_sessions, target.id)
        await audit(admin, f"admin.user.{payload.status}", "user", target.id)
        return {"user": public_user(updated, settings).model_dump(mode="json")}

    @app.get("/api/admin/consultants")
    async def admin_consultants(request: Request) -> dict[str, Any]:
        await require_admin(request)
        return {"items": await call(storage.list_entities, "consultants", limit=1000)}

    @app.patch("/api/admin/consultants/{consultant_id}")
    async def admin_update_consultant(
        request: Request,
        consultant_id: str,
        payload: ConsultantStatusUpdateRequest,
    ) -> dict[str, Any]:
        csrf(request)
        admin = await require_admin(request)
        consultant = await call(storage.get_entity, "consultants", consultant_id)
        if not consultant:
            raise HTTPException(status_code=404, detail="Consultant application not found.")
        consultant["status"] = payload.status
        consultant["accepting_bookings"] = (
            payload.accepting_bookings
            if payload.accepting_bookings is not None
            else payload.status == "approved"
        )
        consultant["admin_note"] = payload.admin_note
        consultant["approved_at"] = iso() if payload.status == "approved" else consultant.get("approved_at")
        consultant["approved_by"] = admin.id if payload.status == "approved" else consultant.get("approved_by")
        consultant["updated_at"] = iso()
        await call(storage.save_entity, "consultants", consultant_id, consultant)
        await audit(admin, f"admin.consultant.{payload.status}", "consultant", consultant_id)
        return {"consultant": consultant}

    def validate_override(payload: ContentOverrideRequest) -> None:
        serialized = json.dumps(payload.payload, ensure_ascii=False)
        if len(serialized) > 100_000:
            raise HTTPException(status_code=413, detail="Content payload is too large.")
        required = {
            "track": {"name", "category"},
            "tool": {"name", "kind"},
            "resource": {"title", "provider", "url"},
            "lab": {"title", "track_ids", "synthetic_brief", "checklist"},
        }[payload.content_type]
        missing = sorted(required - set(payload.payload))
        if missing:
            raise HTTPException(status_code=422, detail="Content payload is missing: " + ", ".join(missing))
        for key in ("url", "source_url"):
            if payload.payload.get(key):
                safe_external_url(str(payload.payload[key]))

    @app.get("/api/admin/content")
    async def admin_content(request: Request) -> dict[str, Any]:
        await require_admin(request)
        overrides = await call(storage.list_entities, "content_overrides", limit=2000)
        return {
            "overrides": overrides,
            "base_counts": {
                "tracks": len(catalog._base_tracks),
                "tools": len(catalog._base_tools),
                "resources": len(catalog._base_resources),
                "labs": len(platform_catalog._base_labs),
            },
        }

    @app.post("/api/admin/content", status_code=201)
    async def create_content_override(
        request: Request,
        payload: ContentOverrideRequest,
    ) -> dict[str, Any]:
        csrf(request)
        admin = await require_admin(request)
        validate_override(payload)
        existing = await call(storage.list_entities, "content_overrides", limit=2000)
        duplicate = next(
            (
                item
                for item in existing
                if item.get("content_type") == payload.content_type
                and item.get("content_id") == payload.content_id
            ),
            None,
        )
        created = now()
        record = ContentOverrideRecord(
            **payload.model_dump(),
            id=str(duplicate.get("id")) if duplicate else str(uuid.uuid4()),
            updated_by=admin.id,
            created_at=duplicate.get("created_at", created) if duplicate else created,
            updated_at=created,
        )
        await call(storage.save_entity, "content_overrides", record.id, record.model_dump(mode="json"))
        await call(catalog.reload)
        await audit(admin, "admin.content.published", "content_override", record.id)
        return {"override": record.model_dump(mode="json")}

    @app.delete("/api/admin/content/{override_id}")
    async def delete_content_override(request: Request, override_id: str) -> dict[str, Any]:
        csrf(request)
        admin = await require_admin(request)
        existing = await call(storage.get_entity, "content_overrides", override_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Content override not found.")
        await call(storage.delete_entity, "content_overrides", override_id)
        await call(catalog.reload)
        await audit(admin, "admin.content.deleted", "content_override", override_id)
        return {"ok": True}

    @app.get("/api/admin/intelligence")
    async def admin_intelligence(request: Request) -> dict[str, Any]:
        await require_admin(request)
        return {"items": platform_catalog.intelligence(include_expired=True)}

    @app.post("/api/admin/intelligence", status_code=201)
    async def create_intelligence(
        request: Request,
        payload: IntelligenceItemInput,
    ) -> dict[str, Any]:
        csrf(request)
        admin = await require_admin(request)
        safe_external_url(payload.source_url)
        unknown = [track_id for track_id in payload.track_ids if track_id != "*" and not catalog.has_track(track_id)]
        if unknown:
            raise HTTPException(status_code=422, detail="One or more professional tracks are unsupported.")
        created = now()
        record = IntelligenceItemRecord(
            **payload.model_dump(),
            id=str(uuid.uuid4()),
            status="published",
            created_by=admin.id,
            created_at=created,
            updated_at=created,
        )
        stored = record.model_dump(mode="json")
        stored["updated_by"] = admin.id
        await call(storage.save_entity, "intelligence", record.id, stored)
        await audit(admin, "admin.intelligence.created", "intelligence", record.id)
        return {"item": stored}

    @app.put("/api/admin/intelligence/{item_id}")
    async def update_intelligence(
        request: Request,
        item_id: str,
        payload: IntelligenceItemInput,
    ) -> dict[str, Any]:
        csrf(request)
        admin = await require_admin(request)
        safe_external_url(payload.source_url)
        existing = next(
            (item for item in platform_catalog.intelligence(include_expired=True) if item.get("id") == item_id),
            None,
        )
        if not existing:
            raise HTTPException(status_code=404, detail="Intelligence item not found.")
        record = IntelligenceItemRecord(
            **payload.model_dump(),
            id=item_id,
            status=str(existing.get("status", "published")),
            created_by=str(existing.get("created_by", admin.id)),
            created_at=existing.get("created_at", now()),
            updated_at=now(),
        )
        stored = record.model_dump(mode="json")
        stored["updated_by"] = admin.id
        await call(storage.save_entity, "intelligence", item_id, stored)
        await audit(admin, "admin.intelligence.updated", "intelligence", item_id)
        return {"item": stored}

    @app.patch("/api/admin/intelligence/{item_id}/status")
    async def update_intelligence_status(
        request: Request,
        item_id: str,
        payload: IntelligenceStatusUpdateRequest,
    ) -> dict[str, Any]:
        csrf(request)
        admin = await require_admin(request)
        item = next(
            (entry for entry in platform_catalog.intelligence(include_expired=True) if entry.get("id") == item_id),
            None,
        )
        if not item:
            raise HTTPException(status_code=404, detail="Intelligence item not found.")
        item["status"] = payload.status
        item["updated_at"] = iso()
        item["updated_by"] = admin.id
        await call(storage.save_entity, "intelligence", item_id, item)
        await audit(admin, f"admin.intelligence.{payload.status}", "intelligence", item_id)
        return {"item": item}

    @app.get("/api/admin/calibration")
    async def admin_calibration(request: Request) -> dict[str, Any]:
        await require_admin(request)
        feedback = await call(storage.list_feedback, 5000)
        rating_fields = ("relevance", "accuracy", "actionability", "tone")
        averages: dict[str, float | None] = {}
        for field in rating_fields:
            values = [int(item[field]) for item in feedback if item.get(field) is not None]
            averages[field] = round(sum(values) / len(values), 2) if values else None
        notes = await call(storage.list_entities, "calibration_notes", limit=1000)
        return {
            "feedback_count": len(feedback),
            "helpful_rate": (
                round(100 * sum(1 for item in feedback if item.get("helpful")) / len(feedback), 1)
                if feedback
                else None
            ),
            "average_ratings": averages,
            "recent_feedback": feedback[:100],
            "notes": notes,
            "guidance": "Use real professional review and outcome evidence to calibrate wording; do not reinterpret readiness scores as job-loss probabilities.",
        }

    @app.post("/api/admin/calibration/notes", status_code=201)
    async def create_calibration_note(
        request: Request,
        payload: AdminCalibrationNoteRequest,
    ) -> dict[str, Any]:
        csrf(request)
        admin = await require_admin(request)
        note_id = str(uuid.uuid4())
        item = {
            "id": note_id,
            "user_id": admin.id,
            **payload.model_dump(),
            "created_at": iso(),
            "updated_at": iso(),
        }
        await call(storage.save_entity, "calibration_notes", note_id, item)
        await audit(admin, "admin.calibration.note.created", "calibration_note", note_id)
        return {"note": item}

    @app.get("/api/admin/audit")
    async def admin_audit(
        request: Request,
        limit: int = Query(default=200, ge=1, le=1000),
    ) -> dict[str, Any]:
        await require_admin(request)
        return {"items": await call(storage.list_entities, "audit_events", limit=limit)}
