"""FastAPI application entrypoint."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import time
from typing import Any, Callable, Literal
import uuid

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel

from gateway.auth import (
    AuthService,
    AuthenticatedUser,
    EmailSender,
    ResendEmailSender,
    SupabaseAuthService,
    authenticate_api_key,
    generate_gateway_api_key,
    generate_invite_token,
    get_current_user,
    get_current_user_any_aal,
    hash_token,
    verify_admin_secret,
)
from gateway.config import Settings, get_settings, redact_text
from gateway.debug import DebugLogHandler, DebugLogStore, reset_request_id, set_request_id
from gateway.providers import build_chat_model
from gateway.router import (
    AllKeysExhaustedError,
    GatewayRouter,
    KeyPoolManager,
    UpstreamProviderError,
)
from gateway.schemas import (
    ApiKeyInfo,
    ChatCompletionRequest,
    ChatCompletionResponse,
    CreateApiKeyRequest,
    CreateApiKeyResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    InviteRequest,
    InviteResponse,
    ListApiKeysResponse,
    LoginRequest,
    LoginResponse,
    MFAChallengeRequest,
    MFAChallengeResponse,
    MFAEnrollRequest,
    MFAEnrollResponse,
    MFAVerifyRequest,
    MFAVerifyResponse,
    ResetPasswordRequest,
    ResetPasswordResponse,
    SignupRequest,
    SignupResponse,
)
from gateway.store import GatewayStore, SupabaseGatewayStore

logger = logging.getLogger("gateway.main")
STATIC_DIR = Path(__file__).resolve().parent / "static"


class ProviderHealth(BaseModel):
    """Active and cooldown key counts for a single upstream provider."""

    active: int
    cooldown: int


class HealthResponse(BaseModel):
    """Typed response payload for GET /health."""

    status: Literal["ok"]
    providers: dict[str, ProviderHealth]


def create_app(
    settings: Settings | None = None,
    model_factory: Callable[..., BaseChatModel] = build_chat_model,
    clock: Callable[[], float] | None = None,
    store: GatewayStore | None = None,
    auth_service: AuthService | None = None,
    email_sender: EmailSender | None = None,
) -> FastAPI:
    """Create and configure the FastAPI gateway application."""
    resolved_settings = settings or get_settings()
    resolved_store: GatewayStore = store or SupabaseGatewayStore(resolved_settings)
    resolved_auth: AuthService = auth_service or SupabaseAuthService(resolved_settings)
    resolved_email: EmailSender = email_sender or ResendEmailSender(resolved_settings)

    application = FastAPI(title="LLM Inference Gateway", version="0.1.0")
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.resolved_allowed_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    if STATIC_DIR.is_dir():
        application.mount(
            "/static",
            StaticFiles(directory=str(STATIC_DIR)),
            name="static",
        )
    application.state.settings = resolved_settings
    application.state.store = resolved_store
    application.state.auth_service = resolved_auth
    application.state.email_sender = resolved_email
    application.state.provider_key_counts = {
        provider: {"active": count, "cooldown": 0}
        for provider, count in resolved_settings.provider_key_counts().items()
    }

    def _sync_health_counts(counts: dict[str, dict[str, int]]) -> None:
        for provider, entry in counts.items():
            application.state.provider_key_counts[provider] = dict(entry)

    key_pool_kwargs: dict[str, Any] = {
        "settings": resolved_settings,
        "on_change": _sync_health_counts,
    }
    if clock is not None:
        key_pool_kwargs["clock"] = clock

    key_pool = KeyPoolManager(**key_pool_kwargs)
    router = GatewayRouter(
        settings=resolved_settings,
        key_pool=key_pool,
        model_factory=model_factory,
    )
    application.state.key_pool = key_pool
    application.state.router = router

    debug_store = DebugLogStore(
        settings=resolved_settings,
        max_logs=resolved_settings.debug_log_buffer_size,
    )
    application.state.debug_store = debug_store

    gateway_logger = logging.getLogger("gateway")
    numeric_level = getattr(
        logging,
        resolved_settings.log_level.upper(),
        logging.INFO,
    )
    gateway_logger.setLevel(numeric_level)
    gateway_logger.handlers = [
        h for h in gateway_logger.handlers if not isinstance(h, DebugLogHandler)
    ]
    debug_handler = DebugLogHandler(debug_store)
    debug_handler.setLevel(numeric_level)
    gateway_logger.addHandler(debug_handler)

    @application.middleware("http")
    async def request_correlation_middleware(request: Request, call_next: Any) -> Any:
        rid = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:12]}"
        token = set_request_id(rid)
        started = time.perf_counter()
        try:
            response = await call_next(request)
            duration_ms = (time.perf_counter() - started) * 1000.0
            response.headers["X-Request-ID"] = rid
            if response.status_code >= 500:
                logger.error(
                    "%s %s -> %d (%.1fms)",
                    request.method,
                    request.url.path,
                    response.status_code,
                    duration_ms,
                )
            elif response.status_code >= 400:
                logger.warning(
                    "%s %s -> %d (%.1fms)",
                    request.method,
                    request.url.path,
                    response.status_code,
                    duration_ms,
                )
            else:
                logger.info(
                    "%s %s -> %d (%.1fms)",
                    request.method,
                    request.url.path,
                    response.status_code,
                    duration_ms,
                )
            return response
        except Exception as exc:
            duration_ms = (time.perf_counter() - started) * 1000.0
            event = debug_store.record_error(
                method=request.method,
                path=request.url.path,
                status_code=500,
                error_type=type(exc).__name__,
                message=str(exc) or "Unhandled exception",
                exc=exc,
                request_id=rid,
            )
            logger.exception(
                "%s %s -> 500 (%.1fms) [error_id=%s]",
                request.method,
                request.url.path,
                duration_ms,
                event.id,
            )
            return JSONResponse(
                status_code=500,
                content={
                    "detail": "Internal server error",
                    "error_id": event.id,
                    "request_id": rid,
                },
                headers={"X-Request-ID": rid, "X-Error-ID": event.id},
            )
        finally:
            reset_request_id(token)

    @application.exception_handler(HTTPException)
    async def cached_http_exception_handler(
        request: Request, exc: HTTPException
    ) -> JSONResponse:
        if exc.status_code >= 500 or exc.status_code in {429, 502, 503}:
            debug_store.record_error(
                method=request.method,
                path=request.url.path,
                status_code=exc.status_code,
                error_type="HTTPException",
                message=str(exc.detail),
                exc=exc,
            )
        headers = dict(exc.headers) if exc.headers else {}
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=headers,
        )

    logger.info("Gateway initialized: %s", resolved_settings.safe_summary())

    @application.get("/", include_in_schema=False)
    def root_redirect() -> RedirectResponse:
        return RedirectResponse(
            url="/login",
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )

    @application.get("/signup", include_in_schema=False)
    def signup_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "signup.html")

    @application.get("/login", include_in_schema=False)
    def login_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "login.html")

    @application.get("/reset-password", include_in_schema=False)
    def reset_password_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "reset-password.html")

    @application.get("/dashboard", include_in_schema=False)
    def dashboard_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "dashboard.html")

    @application.get("/debug", include_in_schema=False)
    def debug_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "debug.html")

    @application.get("/debug/overview")
    def debug_overview(
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        return {
            "user": {"user_id": user.user_id, "email": user.email, "aal": user.aal},
            "log_level": resolved_settings.log_level,
            "summary": debug_store.summary(),
            "providers": key_pool.snapshot_slots(),
        }

    @application.get("/debug/logs")
    def debug_logs(
        level: str | None = Query(default=None),
        search: str | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=500),
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        del user
        return {
            "logs": debug_store.get_logs(level=level, search=search, limit=limit),
        }

    @application.get("/debug/errors")
    def debug_errors(
        limit: int = Query(default=50, ge=1, le=200),
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        del user
        return {"errors": debug_store.get_errors(limit=limit)}

    @application.post("/debug/clear")
    def debug_clear(
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, str]:
        logger.info("Debug buffer cleared by %s", user.email or user.user_id)
        debug_store.clear()
        return {"status": "cleared"}

    @application.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        if key_pool.has_active_cooldowns():
            _sync_health_counts(key_pool.get_health_counts())
        provider_counts: dict[str, dict[str, int]] = (
            application.state.provider_key_counts
        )
        providers = {
            provider: ProviderHealth(
                active=int(counts.get("active", 0)),
                cooldown=int(counts.get("cooldown", 0)),
            )
            for provider, counts in provider_counts.items()
        }
        return HealthResponse(status="ok", providers=providers)

    @application.post("/admin/invite", response_model=InviteResponse)
    def admin_invite(
        request: InviteRequest,
        x_admin_secret: str | None = Header(default=None, alias="X-Admin-Secret"),
    ) -> InviteResponse:
        expected = resolved_settings.admin_secret.get_secret_value()
        if not verify_admin_secret(x_admin_secret, expected):
            status_code = (
                status.HTTP_401_UNAUTHORIZED
                if not x_admin_secret
                else status.HTTP_403_FORBIDDEN
            )
            raise HTTPException(
                status_code=status_code,
                detail="Invalid or missing admin secret",
            )

        normalized_email = request.email.strip().lower()
        raw_token = generate_invite_token()
        token_hash = hash_token(raw_token)
        expires_at = (
            datetime.now(timezone.utc)
            + timedelta(hours=resolved_settings.invite_ttl_hours)
        ).isoformat()

        resolved_store.create_invite(
            email=normalized_email,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        signup_url = (
            f"{resolved_settings.resolved_base_url()}/signup?token={raw_token}"
        )
        resolved_email.send_invite(
            to_email=normalized_email,
            signup_url=signup_url,
            expires_at=expires_at,
        )
        return InviteResponse(
            status="sent",
            email=normalized_email,
            expires_at=expires_at,
        )

    @application.post("/auth/signup", response_model=SignupResponse)
    def auth_signup(request: SignupRequest) -> SignupResponse:
        normalized_email = request.email.strip().lower()
        token_hash = hash_token(request.token)
        invite = resolved_store.get_invite_by_token_hash(token_hash)
        if invite is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid invite token",
            )
        if invite.get("used_at") is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invite token has already been used",
            )
        expires_raw = str(invite["expires_at"]).replace("Z", "+00:00")
        expires_at = datetime.fromisoformat(expires_raw)
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invite token has expired",
            )
        if str(invite["email"]).strip().lower() != normalized_email:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invite email does not match",
            )

        user_info = resolved_auth.sign_up(
            email=normalized_email,
            password=request.password,
        )
        consumed = resolved_store.mark_invite_used(
            invite["id"],
            datetime.now(timezone.utc).isoformat(),
        )
        if not consumed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invite token has already been used",
            )

        return SignupResponse(
            user_id=user_info["user_id"],
            email=user_info.get("email", normalized_email),
            mfa_required=True,
        )

    @application.post("/auth/login", response_model=LoginResponse)
    def auth_login(request: LoginRequest) -> LoginResponse:
        result = resolved_auth.sign_in_with_password(
            email=request.email.strip().lower(),
            password=request.password,
        )
        return LoginResponse(**result)

    @application.post("/auth/forgot-password", response_model=ForgotPasswordResponse)
    def auth_forgot_password(request: ForgotPasswordRequest) -> ForgotPasswordResponse:
        normalized_email = request.email.strip().lower()
        user_id = resolved_auth.find_user_id_by_email(email=normalized_email)
        if user_id:
            raw_token = generate_invite_token()
            token_hash = hash_token(raw_token)
            expires_at = (
                datetime.now(timezone.utc)
                + timedelta(minutes=resolved_settings.reset_ttl_minutes)
            ).isoformat()
            resolved_store.create_password_reset(
                user_id=user_id,
                email=normalized_email,
                token_hash=token_hash,
                expires_at=expires_at,
            )
            reset_url = (
                f"{resolved_settings.resolved_base_url()}/reset-password?token={raw_token}"
            )
            resolved_email.send_password_reset(
                to_email=normalized_email,
                reset_url=reset_url,
                expires_at=expires_at,
            )
        return ForgotPasswordResponse()

    @application.post("/auth/reset-password", response_model=ResetPasswordResponse)
    def auth_reset_password(request: ResetPasswordRequest) -> ResetPasswordResponse:
        token_hash = hash_token(request.token.strip())
        record = resolved_store.get_password_reset_by_token_hash(token_hash)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid reset token",
            )
        if record.get("used_at") is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Reset token has already been used",
            )
        expires_raw = str(record["expires_at"]).replace("Z", "+00:00")
        expires_at = datetime.fromisoformat(expires_raw)
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        if expires_at <= now:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Reset token has expired",
            )
        consumed = resolved_store.mark_password_reset_used(
            str(record["id"]),
            now.isoformat(),
        )
        if not consumed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Reset token has already been used",
            )
        resolved_auth.update_user_password(
            user_id=str(record["user_id"]),
            new_password=request.new_password,
        )
        return ResetPasswordResponse()

    @application.post("/auth/mfa/enroll", response_model=MFAEnrollResponse)
    def auth_mfa_enroll(
        request: MFAEnrollRequest,
        user: AuthenticatedUser = Depends(get_current_user_any_aal),
        x_refresh_token: str | None = Header(default=None, alias="X-Refresh-Token"),
    ) -> MFAEnrollResponse:
        result = resolved_auth.mfa_enroll(
            access_token=user.access_token,
            refresh_token=x_refresh_token,
            friendly_name=request.friendly_name,
        )
        return MFAEnrollResponse(**result)

    @application.post("/auth/mfa/challenge", response_model=MFAChallengeResponse)
    def auth_mfa_challenge(
        request: MFAChallengeRequest,
        user: AuthenticatedUser = Depends(get_current_user_any_aal),
        x_refresh_token: str | None = Header(default=None, alias="X-Refresh-Token"),
    ) -> MFAChallengeResponse:
        result = resolved_auth.mfa_challenge(
            access_token=user.access_token,
            refresh_token=x_refresh_token,
            factor_id=request.factor_id,
        )
        return MFAChallengeResponse(**result)

    @application.post("/auth/mfa/verify", response_model=MFAVerifyResponse)
    def auth_mfa_verify(
        request: MFAVerifyRequest,
        user: AuthenticatedUser = Depends(get_current_user_any_aal),
        x_refresh_token: str | None = Header(default=None, alias="X-Refresh-Token"),
    ) -> MFAVerifyResponse:
        result = resolved_auth.mfa_verify(
            access_token=user.access_token,
            refresh_token=x_refresh_token,
            factor_id=request.factor_id,
            challenge_id=request.challenge_id,
            code=request.code,
        )
        return MFAVerifyResponse(**result)

    @application.post("/keys", response_model=CreateApiKeyResponse)
    def create_key(
        request: CreateApiKeyRequest,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> CreateApiKeyResponse:
        raw_key, key_prefix, key_hash = generate_gateway_api_key()
        record = resolved_store.create_api_key(
            user_id=user.user_id,
            name=request.name.strip(),
            key_prefix=key_prefix,
            key_hash=key_hash,
        )
        return CreateApiKeyResponse(
            id=str(record["id"]),
            name=str(record["name"]),
            key_prefix=str(record["key_prefix"]),
            api_key=raw_key,
            created_at=str(record["created_at"]),
        )

    @application.get("/keys", response_model=ListApiKeysResponse)
    def list_keys(
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> ListApiKeysResponse:
        rows = resolved_store.list_api_keys(user.user_id)
        return ListApiKeysResponse(
            keys=[
                ApiKeyInfo(
                    id=str(row["id"]),
                    name=str(row["name"]),
                    key_prefix=str(row["key_prefix"]),
                    created_at=str(row["created_at"]),
                    revoked_at=row.get("revoked_at"),
                    last_used_at=row.get("last_used_at"),
                )
                for row in rows
            ]
        )

    @application.delete("/keys/{key_id}")
    def delete_key(
        key_id: str,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, str]:
        revoked = resolved_store.revoke_api_key(
            user_id=user.user_id,
            key_id=key_id,
            revoked_at=datetime.now(timezone.utc).isoformat(),
        )
        if not revoked:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="API key not found",
            )
        return {"status": "revoked", "id": key_id}

    @application.post("/v1/chat/completions", response_model=ChatCompletionResponse)
    async def chat_completions(
        request: ChatCompletionRequest,
        api_key: dict[str, Any] = Depends(authenticate_api_key),
    ) -> ChatCompletionResponse:
        if request.stream:
            raise HTTPException(
                status_code=400,
                detail="Streaming (stream=true) is not supported in v1.",
            )

        try:
            resolved_store.touch_api_key_last_used(
                str(api_key["id"]),
                datetime.now(timezone.utc).isoformat(),
            )
        except Exception as exc:
            logger.warning(
                "Failed to update api_key last_used_at: %s",
                redact_text(str(exc), resolved_settings),
            )

        try:
            response = await router.complete(request)
        except AllKeysExhaustedError as exc:
            debug_store.record_error(
                method="POST",
                path="/v1/chat/completions",
                status_code=503,
                error_type=type(exc).__name__,
                message=str(exc),
                exc=exc,
                provider=request.provider or "",
                model=request.model or "",
            )
            raise HTTPException(
                status_code=503,
                detail=str(exc),
                headers={"Retry-After": str(resolved_settings.key_cooldown_seconds)},
            ) from exc
        except UpstreamProviderError as exc:
            redacted = redact_text(str(exc), resolved_settings)
            debug_store.record_error(
                method="POST",
                path="/v1/chat/completions",
                status_code=502,
                error_type=type(exc).__name__,
                message=redacted,
                exc=exc,
                provider=request.provider or "",
                model=request.model or "",
            )
            raise HTTPException(
                status_code=502,
                detail=redacted,
            ) from exc
        except Exception as exc:
            redacted = redact_text(str(exc), resolved_settings)
            debug_store.record_error(
                method="POST",
                path="/v1/chat/completions",
                status_code=502,
                error_type=type(exc).__name__,
                message=redacted,
                exc=exc,
                provider=request.provider or "",
                model=request.model or "",
            )
            raise HTTPException(
                status_code=502,
                detail=redacted,
            ) from exc

        try:
            resolved_store.log_usage(
                user_id=str(api_key["user_id"]),
                api_key_id=str(api_key["id"]),
                provider=response.provider,
                model=response.model,
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
                total_tokens=response.usage.total_tokens,
                status_code=200,
            )
        except Exception as exc:
            logger.warning(
                "Failed to log usage: %s",
                redact_text(str(exc), resolved_settings),
            )

        return response

    return application


app = create_app()
