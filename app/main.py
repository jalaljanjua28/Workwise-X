from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app.auth import (
    SessionManager,
    make_user,
    public_user,
    safety_identifier,
    verify_password,
)
from app.config import Settings, configure_logging
from app.models import (
    AssessmentInput,
    AssessmentRecord,
    AssessmentResponse,
    AuthResponse,
    CareerReport,
    ConsultRequest,
    ConsultResponse,
    FeedbackRequest,
    LoginRequest,
    ProgressRecord,
    ProgressUpdateRequest,
    RegisterRequest,
)
from app.rate_limit import FixedWindowRateLimiter
from app.security import (
    RequestSizeLimitMiddleware,
    SecurityHeadersMiddleware,
    clear_legacy_csrf_cookie,
    create_csrf_token,
    request_identity,
    verify_csrf,
)
from app.platform_routes import register_platform_routes
from app.services.catalog import CatalogService
from app.services.email_service import EmailService
from app.services.fallback import DeterministicCareerPlanner
from app.services.openai_service import CareerAIService
from app.services.platform_catalog import PlatformCatalogService
from app.services.quota import QuotaService
from app.services.realtime import RealtimeVoiceService
from app.storage import Storage, build_storage

logger = logging.getLogger(__name__)


def create_app(settings_override: Settings | None = None) -> FastAPI:
    settings = settings_override or Settings()
    configure_logging(settings)
    settings.validate_for_startup()

    storage = build_storage(settings)
    catalog = CatalogService(settings, storage)
    fallback = DeterministicCareerPlanner(catalog)
    ai_service = CareerAIService(settings, catalog, fallback)
    realtime_service = RealtimeVoiceService(settings)
    sessions = SessionManager(settings)
    limiter = FixedWindowRateLimiter()
    email_service = EmailService(settings, storage)
    quota_service = QuotaService(settings, storage)
    platform_catalog = PlatformCatalogService(settings, storage, catalog)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await run_in_threadpool(storage.initialize)
        await run_in_threadpool(catalog.reload)
        logger.info(
            "Starting %s version=%s environment=%s storage=%s ai=%s realtime=%s",
            settings.app_name,
            settings.app_version,
            settings.environment,
            settings.storage_backend,
            settings.effective_ai_enabled,
            settings.effective_realtime_enabled,
        )
        yield

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/docs" if settings.enable_api_docs else None,
        redoc_url="/redoc" if settings.enable_api_docs else None,
        openapi_url="/openapi.json" if settings.enable_api_docs else None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.storage = storage
    app.state.catalog = catalog
    app.state.fallback = fallback
    app.state.ai_service = ai_service
    app.state.realtime_service = realtime_service
    app.state.sessions = sessions
    app.state.limiter = limiter
    app.state.email_service = email_service
    app.state.quota_service = quota_service
    app.state.platform_catalog = platform_catalog

    app.add_middleware(RequestSizeLimitMiddleware, settings=settings)
    app.add_middleware(SecurityHeadersMiddleware, settings=settings)

    static_dir = settings.static_dir
    static_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        logger.info("Validation error request_id=%s errors=%s", getattr(request.state, "request_id", ""), exc.errors())
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "detail": "Please correct the highlighted information.",
                "errors": _safe_validation_errors(exc.errors()),
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled request error path=%s request_id=%s",
            request.url.path,
            getattr(request.state, "request_id", ""),
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An unexpected error occurred. Please try again."},
        )

    async def current_user(request: Request):
        return await run_in_threadpool(sessions.current_user, request, storage)

    async def require_user(request: Request):
        user = await current_user(request)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Sign in to access saved assessments.",
            )
        return user

    async def load_report(
        request: Request,
        assessment_id: str | None,
        report_context: dict[str, Any] | None = None,
    ) -> CareerReport | None:
        if assessment_id:
            user = await current_user(request)
            if not user:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Sign in to use a saved assessment.",
                )
            record = await run_in_threadpool(
                storage.get_assessment,
                user.id,
                assessment_id,
            )
            if not record:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Assessment not found.",
                )
            return record.report
        if report_context:
            try:
                return CareerReport.model_validate(report_context)
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="The report context is invalid. Reopen the assessment and try again.",
                ) from exc
        return None

    @app.get("/api/health")
    async def healthz() -> dict[str, Any]:
        storage_status = await run_in_threadpool(storage.health)
        ok = bool(storage_status.get("ok"))
        if not ok:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Storage is unavailable.",
            )
        presentation_path = settings.static_dir / "presentation.pdf"
        return {
            "ok": True,
            "app": settings.app_name,
            "version": settings.app_version,
            "environment": settings.environment,
            "storage": storage_status.get("backend"),
            "ai_mode": "openai" if settings.effective_ai_enabled else "fallback",
            "realtime": settings.effective_realtime_enabled,
            "password_reset_enabled": settings.password_reset_enabled,
            "email_delivery_mode": settings.effective_email_delivery_mode,
            "presentation_pdf": presentation_path.is_file(),
            "public_base_url_configured": bool(settings.public_base_url),
        }

    @app.get("/readyz", include_in_schema=False)
    async def readyz() -> dict[str, Any]:
        storage_status = await run_in_threadpool(storage.health)
        if not storage_status.get("ok"):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Storage is unavailable.",
            )
        return {
            "ok": True,
            "storage": storage_status.get("backend"),
            "detail": storage_status.get("project") or storage_status.get("path") or storage_status.get("backend"),
        }

    @app.get("/api/session")
    async def get_session(request: Request) -> JSONResponse:
        user = await current_user(request)
        csrf_token = create_csrf_token(request, settings)
        response = JSONResponse(
            {
                "user": public_user(user, settings).model_dump(mode="json") if user else None,
                "csrf_token": csrf_token,
                "config": {
                    "app_name": settings.app_name,
                    "version": settings.app_version,
                    "ai_mode": "openai" if settings.effective_ai_enabled else "fallback",
                    "realtime_enabled": settings.effective_realtime_enabled,
                    "voice": settings.realtime_voice if settings.effective_realtime_enabled else None,
                    "guest_reports_saved": False,
                    "email_verification_required": settings.require_email_verification,
                    "public_passport_enabled": settings.public_passport_enabled,
                    "consent_version": settings.consent_version,
                    "privacy_version": settings.privacy_version,
                    "platform_modules": ["passport", "labs", "marketplace", "organizations", "intelligence"],
                    "password_reset_enabled": settings.password_reset_enabled,
                    "email_delivery_mode": settings.effective_email_delivery_mode,
                    "presentation_url": "/presentation.pdf",
                },
            }
        )
        clear_legacy_csrf_cookie(response, settings)
        return response

    @app.get("/api/catalog")
    async def get_catalog() -> dict[str, Any]:
        return catalog.public_catalog()

    @app.post("/api/auth/register", response_model=AuthResponse)
    async def register(request: Request, payload: RegisterRequest) -> JSONResponse:
        verify_csrf(request, settings)
        identity = request_identity(request)
        limiter.check(
            f"register:{identity}",
            limit=settings.auth_rate_limit,
            window_seconds=settings.auth_rate_window_seconds,
        )
        existing = await run_in_threadpool(storage.get_user_by_email, str(payload.email))
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account already exists for this email.",
            )
        user = await run_in_threadpool(
            make_user,
            payload.name,
            str(payload.email),
            payload.password,
            settings,
        )
        try:
            await run_in_threadpool(storage.create_user, user)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc
        response = JSONResponse(
            AuthResponse(user=public_user(user, settings)).model_dump(mode="json"),
            status_code=status.HTTP_201_CREATED,
        )
        await run_in_threadpool(sessions.set_session_cookie, response, user.id, request, storage)
        return response

    @app.post("/api/auth/login", response_model=AuthResponse)
    async def login(request: Request, payload: LoginRequest) -> JSONResponse:
        verify_csrf(request, settings)
        identity = request_identity(request)
        limiter.check(
            f"login:{identity}",
            limit=settings.auth_rate_limit,
            window_seconds=settings.auth_rate_window_seconds,
        )
        user = await run_in_threadpool(storage.get_user_by_email, str(payload.email))
        valid = bool(
            user
            and await run_in_threadpool(
                verify_password,
                user.password_hash,
                payload.password,
            )
        )
        if not valid or not user or user.status != "active":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Email or password is incorrect.",
            )
        login_at = datetime.now(timezone.utc)
        user = user.model_copy(
            update={
                "last_login_at": login_at,
                "updated_at": login_at,
                "auth_generation": max(1, user.auth_generation),
            }
        )
        await run_in_threadpool(storage.update_user, user)
        response = JSONResponse(AuthResponse(user=public_user(user, settings)).model_dump(mode="json"))
        await run_in_threadpool(sessions.set_session_cookie, response, user.id, request, storage)
        return response

    @app.post("/api/auth/logout")
    async def logout(request: Request) -> JSONResponse:
        verify_csrf(request, settings)
        await run_in_threadpool(sessions.revoke_current, request, storage)
        response = JSONResponse({"ok": True})
        sessions.clear_session_cookie(response)
        return response

    @app.post("/api/assessments", response_model=AssessmentResponse)
    async def create_assessment(
        request: Request,
        profile: AssessmentInput,
    ) -> AssessmentResponse:
        verify_csrf(request, settings)
        if not catalog.has_track(profile.track_id):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Select a supported professional track.",
            )
        user = await current_user(request)
        identity = request_identity(request, user.id if user else None)
        limiter.check(
            f"assessment:{identity}",
            limit=settings.assessment_rate_limit,
            window_seconds=settings.assessment_rate_window_seconds,
        )
        await run_in_threadpool(quota_service.consume, identity, "assessment")
        report, generated_by, warning = await ai_service.generate_report(
            profile,
            safety_identifier(identity),
        )
        created_at = datetime.now(timezone.utc)
        assessment_id = str(uuid.uuid4())
        saved = bool(user)
        record = AssessmentRecord(
            id=assessment_id,
            user_id=user.id if user else None,
            profile=profile,
            report=report,
            generated_by=generated_by,
            generation_warning=warning,
            created_at=created_at,
        )
        if user:
            await run_in_threadpool(storage.save_assessment, user.id, record)
        return AssessmentResponse(
            assessment_id=assessment_id,
            report=report,
            generated_by=generated_by,
            generation_warning=warning,
            created_at=created_at,
            saved=saved,
        )

    @app.get("/api/assessments")
    async def list_assessments(
        request: Request,
        limit: int = Query(default=20, ge=1, le=50),
    ) -> dict[str, Any]:
        user = await require_user(request)
        records = await run_in_threadpool(storage.list_assessments, user.id, limit)
        return {"items": [record.model_dump(mode="json") for record in records]}

    @app.get("/api/assessments/{assessment_id}")
    async def get_assessment(request: Request, assessment_id: str) -> dict[str, Any]:
        user = await require_user(request)
        record = await run_in_threadpool(
            storage.get_assessment,
            user.id,
            assessment_id,
        )
        if not record:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Assessment not found.",
            )
        return record.model_dump(mode="json")

    @app.get("/api/assessments/{assessment_id}/progress")
    async def get_assessment_progress(
        request: Request,
        assessment_id: str,
    ) -> dict[str, Any]:
        user = await require_user(request)
        record = await run_in_threadpool(
            storage.get_assessment,
            user.id,
            assessment_id,
        )
        if not record:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Assessment not found.",
            )
        progress = await run_in_threadpool(
            storage.get_progress,
            user.id,
            assessment_id,
        )
        return {
            "progress": progress.model_dump(mode="json") if progress else None,
            "available_action_ids": [
                f"phase-{phase_index}-action-{action_index}"
                for phase_index, phase in enumerate(record.report.roadmap)
                for action_index, _ in enumerate(phase.actions)
            ],
        }

    @app.put("/api/assessments/{assessment_id}/progress")
    async def update_assessment_progress(
        request: Request,
        assessment_id: str,
        payload: ProgressUpdateRequest,
    ) -> dict[str, Any]:
        verify_csrf(request, settings)
        user = await require_user(request)
        limiter.check(
            f"progress:{user.id}",
            limit=120,
            window_seconds=3600,
        )
        assessment = await run_in_threadpool(
            storage.get_assessment,
            user.id,
            assessment_id,
        )
        if not assessment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Assessment not found.",
            )
        valid_action_ids = {
            f"phase-{phase_index}-action-{action_index}"
            for phase_index, phase in enumerate(assessment.report.roadmap)
            for action_index, _ in enumerate(phase.actions)
        }
        invalid = [
            action_id
            for action_id in payload.completed_action_ids
            if action_id not in valid_action_ids
        ]
        if invalid:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="One or more roadmap actions do not belong to this assessment.",
            )
        progress = ProgressRecord(
            assessment_id=assessment_id,
            user_id=user.id,
            completed_action_ids=payload.completed_action_ids,
            evidence_notes=payload.evidence_notes,
            weekly_hours_logged=payload.weekly_hours_logged,
            current_focus=payload.current_focus,
            updated_at=datetime.now(timezone.utc),
        )
        await run_in_threadpool(storage.save_progress, user.id, progress)
        return {"progress": progress.model_dump(mode="json")}

    @app.post("/api/consult", response_model=ConsultResponse)
    async def consult(request: Request, payload: ConsultRequest) -> ConsultResponse:
        verify_csrf(request, settings)
        user = await current_user(request)
        identity = request_identity(request, user.id if user else None)
        limiter.check(
            f"consult:{identity}",
            limit=settings.consult_rate_limit,
            window_seconds=settings.consult_rate_window_seconds,
        )
        await run_in_threadpool(quota_service.consume, identity, "consult")
        report = await load_report(
            request,
            payload.assessment_id,
            payload.report_context,
        )
        answer, generated_by = await ai_service.consult(
            payload.message,
            safety_identifier(identity),
            report,
        )
        return ConsultResponse(answer=answer, generated_by=generated_by)

    @app.post("/api/realtime/session")
    async def realtime_session(
        request: Request,
        assessment_id: str | None = Query(default=None, max_length=80),
    ) -> PlainTextResponse:
        verify_csrf(request, settings)
        user = await current_user(request)
        identity = request_identity(request, user.id if user else None)
        limiter.check(
            f"realtime:{identity}",
            limit=settings.realtime_rate_limit,
            window_seconds=settings.realtime_rate_window_seconds,
        )
        await run_in_threadpool(quota_service.consume, identity, "realtime_session")
        content_type = request.headers.get("content-type", "").split(";", 1)[0].strip()
        if content_type != "application/sdp":
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Expected an application/sdp WebRTC offer.",
            )
        body = await request.body()
        try:
            offer_sdp = body.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The WebRTC offer is not valid UTF-8 text.",
            ) from exc
        report = await load_report(request, assessment_id) if assessment_id else None
        answer_sdp = await realtime_service.create_call(
            offer_sdp,
            safety_identifier(identity),
            report,
        )
        return PlainTextResponse(answer_sdp, media_type="application/sdp")

    @app.post("/api/feedback")
    async def feedback(request: Request, payload: FeedbackRequest) -> dict[str, bool]:
        verify_csrf(request, settings)
        user = await current_user(request)
        identity = request_identity(request, user.id if user else None)
        limiter.check(
            f"feedback:{identity}",
            limit=30,
            window_seconds=3600,
        )
        data = payload.model_dump()
        data["created_at"] = datetime.now(timezone.utc).isoformat()
        await run_in_threadpool(storage.save_feedback, user.id if user else None, data)
        return {"ok": True}

    register_platform_routes(
        app,
        settings=settings,
        storage=storage,
        catalog=catalog,
        platform_catalog=platform_catalog,
        sessions=sessions,
        limiter=limiter,
        email_service=email_service,
        quota_service=quota_service,
    )

    index_file = static_dir / "index.html"
    presentation_file = static_dir / "presentation.pdf"
    robots_file = settings.public_site_dir / "robots.txt"
    sitemap_file = settings.public_site_dir / "sitemap.xml"

    @app.get("/presentation.pdf", include_in_schema=False)
    async def presentation_pdf() -> FileResponse:
        if not presentation_file.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Presentation not found.")
        return FileResponse(
            presentation_file,
            media_type="application/pdf",
            headers={"Content-Disposition": 'inline; filename="WorkWise-X-Presentation.pdf"'},
        )

    @app.get("/robots.txt", include_in_schema=False)
    async def robots_txt() -> FileResponse:
        if not robots_file.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="robots.txt not found.")
        return FileResponse(robots_file, media_type="text/plain; charset=utf-8")

    @app.get("/sitemap.xml", include_in_schema=False)
    async def sitemap_xml() -> FileResponse:
        if not sitemap_file.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="sitemap.xml not found.")
        return FileResponse(sitemap_file, media_type="application/xml; charset=utf-8")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(index_file)

    @app.get("/{path:path}", include_in_schema=False)
    async def spa_fallback(path: str) -> Response:
        if path.startswith("api/") or path in {"healthz", "readyz", "presentation.pdf", "robots.txt", "sitemap.xml"}:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
        candidate = (static_dir / path).resolve()
        try:
            candidate.relative_to(static_dir.resolve())
        except ValueError:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index_file)

    return app


def _safe_validation_errors(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    safe: list[dict[str, Any]] = []
    for error in errors[:20]:
        safe.append(
            {
                "field": ".".join(str(part) for part in error.get("loc", []) if part != "body"),
                "message": str(error.get("msg", "Invalid value"))[:300],
                "type": str(error.get("type", "validation_error"))[:100],
            }
        )
    return safe


app = create_app()
