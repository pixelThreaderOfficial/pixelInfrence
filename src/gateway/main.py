"""FastAPI application entrypoint."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import time
from typing import Any, Callable, Literal
from urllib.parse import quote
import uuid

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel

from gateway.auth import (
    AuthService,
    AuthenticatedUser,
    EmailSender,
    RateLimitResult,
    ResendEmailSender,
    SlidingWindowRateLimiter,
    SupabaseAuthService,
    authenticate_api_key,
    derive_default_password,
    generate_gateway_api_key,
    generate_invite_token,
    get_current_user,
    get_current_user_any_aal,
    hash_token,
    verify_admin_secret,
)
from gateway.config import Settings, get_settings, redact_text
from gateway.debug import DebugLogHandler, DebugLogStore, reset_request_id, set_request_id
from gateway.docs_data import build_docs_payload
from gateway.snapshot_email import (
    build_snapshot_csv_attachments,
    render_snapshot_email_html,
)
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
    OnboardingPasswordRequest,
    RateLimitConfigResponse,
    ResetPasswordRequest,
    ResetPasswordResponse,
    SignupRequest,
    SignupResponse,
    SupabaseCallbackRequest,
    SupabaseSessionRequest,
    UiInviteRequest,
    UiInviteResponse,
    UpdateRateLimitConfigRequest,
)
from gateway.startup import run_dev_startup_checks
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


class AsyncConcurrencyLimiter:
    """Bounded async concurrency limiter with dynamic limit updates."""

    def __init__(self, limit: int) -> None:
        self._lock = asyncio.Lock()
        self._limit = max(1, int(limit))
        self._in_flight = 0

    @property
    def limit(self) -> int:
        return self._limit

    @property
    def in_flight(self) -> int:
        return self._in_flight

    def set_limit(self, limit: int) -> None:
        self._limit = max(1, int(limit))

    async def try_acquire(self) -> bool:
        async with self._lock:
            if self._in_flight >= self._limit:
                return False
            self._in_flight += 1
            return True

    async def release(self) -> None:
        async with self._lock:
            if self._in_flight > 0:
                self._in_flight -= 1

    def snapshot(self) -> dict[str, int]:
        return {
            "in_flight": self._in_flight,
            "max_concurrent": self._limit,
        }


def _aggregate_usage(
    logs: list[dict[str, Any]],
    history_limit: int = 50,
) -> dict[str, Any]:
    """Aggregate `usage_logs` into totals, per-model breakdown, and recent history.

    Args:
        logs: Raw `usage_logs` rows ordered newest-first.
        history_limit: Maximum number of recent log rows to include in `history`.

    Returns:
        Dictionary with `totals`, `by_model`, and `history` keys.
    """
    totals = {
        "requests": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "errors": 0,
    }
    grouped: dict[tuple[str, str], dict[str, Any]] = {}

    for row in logs:
        provider = str(row.get("provider") or "unknown")
        model = str(row.get("model") or "unknown")
        prompt_tokens = int(row.get("prompt_tokens") or 0)
        completion_tokens = int(row.get("completion_tokens") or 0)
        total_tokens = int(row.get("total_tokens") or 0)
        status_code = int(row.get("status_code") or 0)
        is_error = 1 if status_code >= 400 else 0

        totals["requests"] += 1
        totals["prompt_tokens"] += prompt_tokens
        totals["completion_tokens"] += completion_tokens
        totals["total_tokens"] += total_tokens
        totals["errors"] += is_error

        bucket = grouped.setdefault(
            (provider, model),
            {
                "provider": provider,
                "model": model,
                "requests": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "errors": 0,
            },
        )
        bucket["requests"] += 1
        bucket["prompt_tokens"] += prompt_tokens
        bucket["completion_tokens"] += completion_tokens
        bucket["total_tokens"] += total_tokens
        bucket["errors"] += is_error

    by_model = sorted(
        grouped.values(),
        key=lambda item: (
            -item["total_tokens"],
            -item["requests"],
            item["provider"],
            item["model"],
        ),
    )

    history = [
        {
            "id": str(row.get("id") or ""),
            "api_key_id": str(row.get("api_key_id") or ""),
            "api_key_name": str(row.get("api_key_name") or ""),
            "api_key_prefix": str(row.get("api_key_prefix") or ""),
            "provider": str(row.get("provider") or "unknown"),
            "model": str(row.get("model") or "unknown"),
            "prompt_tokens": int(row.get("prompt_tokens") or 0),
            "completion_tokens": int(row.get("completion_tokens") or 0),
            "total_tokens": int(row.get("total_tokens") or 0),
            "status_code": int(row.get("status_code") or 0),
            "created_at": str(row.get("created_at") or ""),
        }
        for row in logs[:history_limit]
    ]

    return {
        "totals": totals,
        "by_model": by_model,
        "history": history,
    }


def _aggregate_timeseries(
    logs: list[dict[str, Any]],
    *,
    now: datetime | None = None,
    window_minutes: int = 60,
    bucket_minutes: int = 5,
) -> list[dict[str, Any]]:
    """Aggregate usage logs into fixed UTC time buckets across the trailing window."""
    ref_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    aligned_minute = (ref_now.minute // bucket_minutes) * bucket_minutes
    latest_bucket_start = ref_now.replace(minute=aligned_minute, second=0, microsecond=0)
    num_buckets = max(1, window_minutes // bucket_minutes)
    earliest_bucket_start = latest_bucket_start - timedelta(
        minutes=bucket_minutes * (num_buckets - 1)
    )

    buckets: list[dict[str, Any]] = []
    for idx in range(num_buckets):
        b_start = earliest_bucket_start + timedelta(minutes=bucket_minutes * idx)
        buckets.append(
            {
                "bucket_start": b_start.isoformat(),
                "label": b_start.strftime("%H:%M"),
                "requests": 0,
                "errors": 0,
                "rate_limited": 0,
                "tokens": 0,
            }
        )

    bucket_seconds = bucket_minutes * 60
    for row in logs:
        raw_ts = row.get("created_at")
        if not raw_ts:
            continue
        try:
            dt = datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)

        idx = int((dt - earliest_bucket_start).total_seconds() // bucket_seconds)
        if 0 <= idx < num_buckets:
            bucket = buckets[idx]
            bucket["requests"] += 1
            status_code = int(row.get("status_code") or 0)
            if status_code >= 400:
                bucket["errors"] += 1
            if status_code == 429:
                bucket["rate_limited"] += 1
            bucket["tokens"] += int(row.get("total_tokens") or 0)

    return buckets


def _collect_mcp_connections() -> list[dict[str, Any]]:
    """Inspect MCP_SERVERS env var and .mcp.json without exposing secrets."""
    discovered: dict[str, str] = {}

    raw_env = os.environ.get("MCP_SERVERS", "").strip()
    if raw_env:
        try:
            parsed = json.loads(raw_env)
        except json.JSONDecodeError:
            for item in raw_env.split(","):
                name = item.strip()
                if name:
                    discovered[name] = "configured"
        else:
            if isinstance(parsed, dict):
                for name, cfg in parsed.items():
                    key = str(name).strip()
                    if not key:
                        continue
                    transport = (
                        str(cfg.get("type") or cfg.get("transport") or "configured")
                        if isinstance(cfg, dict)
                        else "configured"
                    )
                    discovered[key] = transport
            elif isinstance(parsed, list):
                for item in parsed:
                    if isinstance(item, str) and item.strip():
                        discovered[item.strip()] = "configured"
                    elif isinstance(item, dict) and item.get("name"):
                        key = str(item["name"]).strip()
                        transport = str(
                            item.get("type") or item.get("transport") or "configured"
                        )
                        discovered[key] = transport

    mcp_file = Path.cwd() / ".mcp.json"
    if mcp_file.is_file():
        try:
            data = json.loads(mcp_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = None
        if isinstance(data, dict):
            servers = (
                data["mcpServers"]
                if isinstance(data.get("mcpServers"), dict)
                else data
            )
            for name, cfg in servers.items():
                key = str(name).strip()
                if not key:
                    continue
                transport = (
                    str(cfg.get("type") or cfg.get("transport") or "stdio")
                    if isinstance(cfg, dict)
                    else "configured"
                )
                discovered.setdefault(key, transport)

    if not discovered:
        return [
            {
                "name": "MCP Servers",
                "category": "mcp",
                "status": "unconfigured",
                "detail": "0 servers configured",
            }
        ]

    return [
        {
            "name": f"MCP: {name}",
            "category": "mcp",
            "status": "configured",
            "detail": f"transport: {transport}",
        }
        for name, transport in sorted(discovered.items())
    ]


def _build_connections_snapshot(
    settings: Settings,
    key_slots: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Build secret-free status entries for providers, core services, and MCPs."""
    connections: list[dict[str, Any]] = []

    provider_specs = (
        ("groq", "Groq (ChatGroq)", settings.groq_default_model),
        ("gemini", "Google Gemini (ChatGoogleGenerativeAI)", settings.gemini_default_model),
        ("nvidia", "NVIDIA Nemotron (ChatNVIDIA)", settings.nvidia_default_model),
    )
    for key, label, default_model in provider_specs:
        slots = key_slots.get(key, [])
        active = sum(1 for slot in slots if slot.get("status") == "active")
        cooldown = sum(1 for slot in slots if slot.get("status") == "cooldown")
        status_label = (
            "connected"
            if active > 0
            else ("cooldown" if slots else "unconfigured")
        )
        connections.append(
            {
                "name": label,
                "category": "provider",
                "status": status_label,
                "detail": f"{active} active, {cooldown} cooldown · default: {default_model}",
            }
        )

    connections.append(
        {
            "name": "LangGraph StateGraph Router",
            "category": "orchestration",
            "status": "connected",
            "detail": "Round-robin balancing & cooldown fallback",
        }
    )

    supabase_ok = bool(
        settings.supabase_url
        and settings.supabase_service_role_key.get_secret_value()
        and settings.supabase_jwt_secret.get_secret_value()
    )
    connections.append(
        {
            "name": "Supabase Auth & Postgres",
            "category": "database_auth",
            "status": "connected" if supabase_ok else "unconfigured",
            "detail": (
                "JWT + 2FA TOTP & usage_logs store"
                if supabase_ok
                else "Missing Supabase credentials"
            ),
        }
    )

    resend_ok = bool(settings.resend_api_key.get_secret_value())
    connections.append(
        {
            "name": "Resend Email",
            "category": "email",
            "status": "configured" if resend_ok else "unconfigured",
            "detail": (
                f"From: {settings.resend_from_email or 'default'}"
                if resend_ok
                else "No Resend API key configured"
            ),
        }
    )

    connections.extend(_collect_mcp_connections())
    return connections


def create_app(
    settings: Settings | None = None,
    model_factory: Callable[..., BaseChatModel] = build_chat_model,
    clock: Callable[[], float] | None = None,
    store: GatewayStore | None = None,
    auth_service: AuthService | None = None,
    email_sender: EmailSender | None = None,
    probe_on_startup: bool | None = None,
) -> FastAPI:
    """Create and configure the FastAPI gateway application.

    Args:
        settings: Optional pre-built `Settings` instance (defaults to `.env`).
        model_factory: Factory callable used by `GatewayRouter` to build LangChain
            chat models.
        clock: Optional monotonic clock callable for deterministic cooldown tests.
        store: Optional `GatewayStore` implementation (defaults to
            `SupabaseGatewayStore`).
        auth_service: Optional `AuthService` implementation (defaults to
            `SupabaseAuthService`).
        email_sender: Optional `EmailSender` implementation (defaults to
            `ResendEmailSender`).

    Returns:
        Configured `FastAPI` application instance with middleware, UI routes,
        and API endpoints registered.
    """
    resolved_settings = settings or get_settings()
    resolved_store: GatewayStore = store or SupabaseGatewayStore(resolved_settings)
    resolved_auth: AuthService = auth_service or SupabaseAuthService(resolved_settings)
    resolved_email: EmailSender = email_sender or ResendEmailSender(resolved_settings)

    is_dev = resolved_settings.app_env.strip().lower() == "development"
    should_probe = (is_dev and store is None) if probe_on_startup is None else probe_on_startup

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if should_probe:
            await run_dev_startup_checks(resolved_settings)
        yield

    application = FastAPI(
        title="pixelInfrence",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.resolved_allowed_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Admin-Secret",
            "X-Refresh-Token",
            "X-Request-ID",
        ],
    )
    auth_rate_limiter = SlidingWindowRateLimiter()
    completion_rate_limiter = SlidingWindowRateLimiter(clock=clock or time.monotonic)
    concurrency_limiter = AsyncConcurrencyLimiter(resolved_settings.max_concurrent_requests)
    rate_limit_state: dict[str, Any] = {
        "enabled": resolved_settings.rate_limits_enabled,
        "global_rpm": resolved_settings.global_rate_limit_per_min,
        "per_user_rpm": resolved_settings.per_user_rate_limit_per_min,
        "max_concurrent": resolved_settings.max_concurrent_requests,
        "updated_at": None,
    }
    persisted_rl = resolved_store.get_rate_limit_config()
    if persisted_rl is not None:
        rate_limit_state["enabled"] = bool(persisted_rl.get("enabled", rate_limit_state["enabled"]))
        rate_limit_state["global_rpm"] = int(persisted_rl.get("global_rpm", rate_limit_state["global_rpm"]))
        rate_limit_state["per_user_rpm"] = int(persisted_rl.get("per_user_rpm", rate_limit_state["per_user_rpm"]))
        rate_limit_state["max_concurrent"] = int(
            persisted_rl.get("max_concurrent", rate_limit_state["max_concurrent"])
        )
        rate_limit_state["updated_at"] = persisted_rl.get("updated_at")
        concurrency_limiter.set_limit(rate_limit_state["max_concurrent"])
    application.state.completion_rate_limiter = completion_rate_limiter
    application.state.concurrency_limiter = concurrency_limiter
    application.state.rate_limit_config = rate_limit_state

    def _client_ip(request: Request) -> str:
        forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        if forwarded:
            return forwarded
        return request.client.host if request.client else "unknown"

    def _enforce_rate_limit(
        request: Request, *, scope: str, key_suffix: str = "", limit: int, window_seconds: float
    ) -> None:
        rate_key = f"{scope}:{_client_ip(request)}:{key_suffix}"
        if not auth_rate_limiter.check(rate_key, limit=limit, window_seconds=window_seconds):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests, please try again later",
                headers={"Retry-After": str(int(window_seconds))},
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
    if is_dev:
        numeric_level = getattr(
            logging,
            resolved_settings.log_level.upper(),
            logging.INFO,
        )
    else:
        # Keep production quiet (WARNING+) unless explicitly set to DEBUG/ERROR/CRITICAL.
        explicit = resolved_settings.log_level.strip().upper()
        numeric_level = (
            getattr(logging, explicit, logging.WARNING)
            if explicit in {"WARNING", "ERROR", "CRITICAL", "DEBUG"}
            else logging.WARNING
        )
    gateway_logger.setLevel(numeric_level)
    gateway_logger.handlers = [
        h for h in gateway_logger.handlers if not isinstance(h, DebugLogHandler)
    ]
    if is_dev and not any(
        isinstance(h, logging.StreamHandler) for h in gateway_logger.handlers
    ):
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(
            logging.Formatter("%(levelname)-7s %(name)s: %(message)s")
        )
        gateway_logger.addHandler(stream_handler)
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
            response.headers["X-Request-ID"] = rid
            if request.url.path.startswith("/static/"):
                response.headers["Cache-Control"] = "no-cache, must-revalidate"
            duration_ms = (time.perf_counter() - started) * 1000.0
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                "font-src 'self' https://fonts.gstatic.com; "
                "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
            )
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
    def root_redirect(request: Request) -> RedirectResponse:
        target = "/login"
        if request.url.query:
            target = f"/login?{request.url.query}"
        return RedirectResponse(
            url=target,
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

    @application.get("/snapshot", include_in_schema=False)
    def snapshot_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "snapshot.html")

    @application.get("/docs", include_in_schema=False)
    def docs_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "docs.html")

    @application.get("/docs/data")
    def docs_data(
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        return {
            "user": {"user_id": user.user_id, "email": user.email, "aal": user.aal},
            "generated_at": datetime.now(timezone.utc).isoformat(),
            **build_docs_payload(resolved_settings, key_pool.snapshot_slots()),
        }

    def _enrich_user_usage(
        user_id: str, *, limit: int = 200, api_key_id: str | None = None
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        user_keys = resolved_store.list_api_keys(user_id)
        key_lookup = {str(k["id"]): k for k in user_keys}
        raw_logs = resolved_store.list_usage_logs(
            limit=limit,
            user_id=user_id,
            api_key_id=api_key_id,
        )
        enriched: list[dict[str, Any]] = []
        for row in raw_logs:
            item = dict(row)
            key_rec = key_lookup.get(str(item.get("api_key_id") or ""))
            item["api_key_name"] = str(key_rec.get("name") or "") if key_rec else ""
            item["api_key_prefix"] = str(key_rec.get("key_prefix") or "") if key_rec else ""
            enriched.append(item)
        key_options = [
            {
                "id": str(k["id"]),
                "name": str(k["name"]),
                "key_prefix": str(k["key_prefix"]),
                "revoked_at": k.get("revoked_at"),
            }
            for k in user_keys
        ]
        return enriched, key_options

    def _build_snapshot_payload(user: AuthenticatedUser) -> dict[str, Any]:
        usage_logs, api_keys_meta = _enrich_user_usage(user.user_id, limit=200)
        key_slots = key_pool.snapshot_slots()
        global_rpm = int(rate_limit_state["global_rpm"])
        per_user_rpm = int(rate_limit_state["per_user_rpm"])
        global_peek = completion_rate_limiter.peek(
            "global", limit=global_rpm, window_seconds=60.0
        )
        user_peek = completion_rate_limiter.peek(
            f"user:{user.user_id}", limit=per_user_rpm, window_seconds=60.0
        )
        conc_snap = concurrency_limiter.snapshot()
        return {
            "user": {"user_id": user.user_id, "email": user.email, "aal": user.aal},
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "usage": _aggregate_usage(usage_logs, history_limit=50),
            "api_keys": api_keys_meta,
            "timeseries": _aggregate_timeseries(usage_logs),
            "rate_limits": {
                "config": {
                    "enabled": bool(rate_limit_state["enabled"]),
                    "global_rpm": global_rpm,
                    "per_user_rpm": per_user_rpm,
                    "max_concurrent": int(rate_limit_state["max_concurrent"]),
                    "updated_at": rate_limit_state.get("updated_at"),
                },
                "global_used": max(0, global_rpm - global_peek.remaining),
                "global_remaining": global_peek.remaining,
                "user_used": max(0, per_user_rpm - user_peek.remaining),
                "user_remaining": user_peek.remaining,
                "in_flight": conc_snap["in_flight"],
            },
            "cache": {
                "summary": debug_store.summary(),
                "key_pool": key_slots,
                "recent_errors": debug_store.get_errors(limit=10),
            },
            "connections": _build_connections_snapshot(resolved_settings, key_slots),
        }

    @application.get("/snapshot/data")
    def snapshot_data(
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        return _build_snapshot_payload(user)

    @application.get("/usage/logs")
    def user_usage_logs(
        api_key_id: str | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=500),
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        logs, api_keys_meta = _enrich_user_usage(
            user.user_id,
            limit=limit,
            api_key_id=api_key_id.strip() if api_key_id else None,
        )
        agg = _aggregate_usage(logs, history_limit=limit)
        return {
            "user": {"user_id": user.user_id, "email": user.email, "aal": user.aal},
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "totals": agg["totals"],
            "by_model": agg["by_model"],
            "logs": agg["history"],
            "api_keys": api_keys_meta,
        }

    @application.get("/config/rate-limits", response_model=RateLimitConfigResponse)
    def get_rate_limits_config(
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> RateLimitConfigResponse:
        del user
        return RateLimitConfigResponse(
            enabled=bool(rate_limit_state["enabled"]),
            global_rpm=int(rate_limit_state["global_rpm"]),
            per_user_rpm=int(rate_limit_state["per_user_rpm"]),
            max_concurrent=int(rate_limit_state["max_concurrent"]),
            updated_at=rate_limit_state.get("updated_at"),
        )

    @application.put("/config/rate-limits", response_model=RateLimitConfigResponse)
    def update_rate_limits_config(
        payload: UpdateRateLimitConfigRequest,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> RateLimitConfigResponse:
        saved = resolved_store.upsert_rate_limit_config(
            enabled=payload.enabled,
            global_rpm=payload.global_rpm,
            per_user_rpm=payload.per_user_rpm,
            max_concurrent=payload.max_concurrent,
            updated_by=user.user_id,
        )
        rate_limit_state["enabled"] = bool(saved.get("enabled", payload.enabled))
        rate_limit_state["global_rpm"] = int(saved.get("global_rpm", payload.global_rpm))
        rate_limit_state["per_user_rpm"] = int(saved.get("per_user_rpm", payload.per_user_rpm))
        rate_limit_state["max_concurrent"] = int(saved.get("max_concurrent", payload.max_concurrent))
        rate_limit_state["updated_at"] = saved.get("updated_at")
        concurrency_limiter.set_limit(rate_limit_state["max_concurrent"])
        logger.info(
            "Rate-limit config updated by %s: enabled=%s global_rpm=%d per_user_rpm=%d max_concurrent=%d",
            user.email or user.user_id,
            rate_limit_state["enabled"],
            rate_limit_state["global_rpm"],
            rate_limit_state["per_user_rpm"],
            rate_limit_state["max_concurrent"],
        )
        return RateLimitConfigResponse(
            enabled=bool(rate_limit_state["enabled"]),
            global_rpm=int(rate_limit_state["global_rpm"]),
            per_user_rpm=int(rate_limit_state["per_user_rpm"]),
            max_concurrent=int(rate_limit_state["max_concurrent"]),
            updated_at=rate_limit_state.get("updated_at"),
        )

    @application.post("/snapshot/email")
    def snapshot_email(
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        recipient = (user.email or "").strip()
        if not recipient:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Signed-in account does not have an email address.",
            )
        snapshot = _build_snapshot_payload(user)
        now_utc = datetime.now(timezone.utc)
        timestamp_slug = now_utc.strftime("%Y%m%d-%H%M%SZ")
        attachments = build_snapshot_csv_attachments(snapshot, timestamp_slug)
        attachment_names = [str(item["filename"]) for item in attachments]
        html_body = render_snapshot_email_html(snapshot, attachment_names)
        subject = (
            f"pixelInfrence Snapshot Report · {now_utc.strftime('%Y-%m-%d %H:%M UTC')}"
        )
        try:
            resolved_email.send_snapshot_report(
                to_email=recipient,
                subject=subject,
                html=html_body,
                attachments=attachments,
            )
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=redact_text(str(exc), resolved_settings),
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to send snapshot email: {redact_text(str(exc), resolved_settings)}",
            ) from exc
        logger.info("Snapshot report emailed to %s", recipient)
        return {
            "status": "sent",
            "to": recipient,
            "attachments": attachment_names,
            "generated_at": snapshot["generated_at"],
        }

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
    def auth_signup(request: SignupRequest, http_request: Request) -> SignupResponse:
        _enforce_rate_limit(http_request, scope="signup", limit=10, window_seconds=900)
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

        consumed = resolved_store.mark_invite_used(
            invite["id"],
            datetime.now(timezone.utc).isoformat(),
        )
        if not consumed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invite token has already been used",
            )
        user_info = resolved_auth.sign_up(
            email=normalized_email,
            password=request.password,
        )

        return SignupResponse(
            user_id=user_info["user_id"],
            email=user_info.get("email", normalized_email),
            mfa_required=True,
        )

    @application.post("/auth/login", response_model=LoginResponse)
    def auth_login(request: LoginRequest, http_request: Request) -> LoginResponse:
        _enforce_rate_limit(http_request, scope="login", limit=20, window_seconds=60)
        result = resolved_auth.sign_in_with_password(
            email=request.email.strip().lower(),
            password=request.password,
        )
        return LoginResponse(**result)

    @application.post("/auth/invite", response_model=UiInviteResponse)
    def auth_ui_invite(
        request: UiInviteRequest,
        http_request: Request,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> UiInviteResponse:
        _enforce_rate_limit(http_request, scope="ui_invite", limit=20, window_seconds=900)
        normalized_email = request.email.strip().lower()
        if "@" not in normalized_email or normalized_email.startswith("@") or normalized_email.endswith("@"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please provide a valid email address",
            )
        default_password = derive_default_password(normalized_email)
        resolved_auth.create_invited_user(
            email=normalized_email,
            default_password=default_password,
        )
        login_url = f"{resolved_settings.resolved_base_url()}/login?email={quote(normalized_email)}"
        email_sent = True
        try:
            resolved_email.send_onboarding_invite(
                to_email=normalized_email,
                login_url=login_url,
            )
        except Exception as exc:
            email_sent = False
            logger.warning(
                "Invited user %s provisioned, but email send failed: %s",
                normalized_email,
                redact_text(str(exc), resolved_settings),
            )
        logger.info("User %s invited and auto-confirmed by %s", normalized_email, user.email or user.user_id)
        message = (
            f"User {normalized_email} auto-confirmed and onboarding email sent."
            if email_sent
            else (
                f"User {normalized_email} auto-confirmed, but email delivery is unavailable. "
                "Share the /login link and temporary password (<first 5 chars before '@'>-12345)."
            )
        )
        return UiInviteResponse(
            email=normalized_email,
            login_url=login_url,
            email_sent=email_sent,
            message=message,
        )

    @application.post("/auth/onboarding/password", response_model=LoginResponse)
    def auth_onboarding_password(
        request: OnboardingPasswordRequest,
        http_request: Request,
        user: AuthenticatedUser = Depends(get_current_user_any_aal),
    ) -> LoginResponse:
        _enforce_rate_limit(
            http_request, scope="onboarding_password", limit=15, window_seconds=900
        )
        result = resolved_auth.complete_onboarding_password(
            user_id=user.user_id,
            email=user.email,
            new_password=request.new_password,
        )
        return LoginResponse(**result)

    @application.post("/auth/supabase/session", response_model=LoginResponse)
    def auth_supabase_session(
        request: SupabaseSessionRequest, http_request: Request
    ) -> LoginResponse:
        _enforce_rate_limit(
            http_request, scope="supabase_session", limit=20, window_seconds=900
        )
        result = resolved_auth.resolve_supabase_session(
            access_token=request.access_token,
            refresh_token=request.refresh_token,
            flow_type=request.type,
        )
        return LoginResponse(**result)

    @application.post("/auth/supabase/callback", response_model=LoginResponse)
    def auth_supabase_callback(
        request: SupabaseCallbackRequest, http_request: Request
    ) -> LoginResponse:
        _enforce_rate_limit(
            http_request, scope="supabase_callback", limit=20, window_seconds=900
        )
        result = resolved_auth.verify_supabase_invite(
            token_hash=request.token_hash,
            otp_type=request.type,
        )
        return LoginResponse(**result)

    @application.post("/auth/forgot-password", response_model=ForgotPasswordResponse)
    def auth_forgot_password(
        request: ForgotPasswordRequest, http_request: Request
    ) -> ForgotPasswordResponse:
        normalized_email = request.email.strip().lower()
        _enforce_rate_limit(
            http_request,
            scope="forgot_password",
            key_suffix=normalized_email,
            limit=5,
            window_seconds=900,
        )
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
    def auth_reset_password(
        request: ResetPasswordRequest, http_request: Request
    ) -> ResetPasswordResponse:
        _enforce_rate_limit(
            http_request, scope="reset_password", limit=10, window_seconds=900
        )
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
        http_response: Response,
        api_key: dict[str, Any] = Depends(authenticate_api_key),
    ) -> ChatCompletionResponse:
        if request.stream:
            raise HTTPException(
                status_code=400,
                detail="Streaming (stream=true) is not supported in v1.",
            )

        user_id = str(api_key["user_id"])
        api_key_id = str(api_key["id"])

        rl_result: RateLimitResult | None = None
        if rate_limit_state["enabled"]:
            rl_result = completion_rate_limiter.check_many(
                [
                    (f"user:{user_id}", int(rate_limit_state["per_user_rpm"])),
                    ("global", int(rate_limit_state["global_rpm"])),
                ],
                window_seconds=60.0,
            )
            if not rl_result.allowed:
                debug_store.record_error(
                    method="POST",
                    path="/v1/chat/completions",
                    status_code=429,
                    error_type="RateLimitExceeded",
                    message=f"Rate limit exceeded for scope {rl_result.scope}",
                    provider=request.provider or "",
                    model=request.model or "",
                )
                try:
                    await asyncio.to_thread(
                        resolved_store.log_usage,
                        user_id=user_id,
                        api_key_id=api_key_id,
                        provider=request.provider or "gateway",
                        model=request.model or "rate-limited",
                        prompt_tokens=0,
                        completion_tokens=0,
                        total_tokens=0,
                        status_code=429,
                    )
                except Exception as exc:
                    logger.warning(
                        "Failed to log rate-limited usage: %s",
                        redact_text(str(exc), resolved_settings),
                    )
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded. Please retry later.",
                    headers={
                        "X-RateLimit-Limit": str(rl_result.limit),
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(rl_result.reset_after),
                        "Retry-After": str(rl_result.retry_after),
                    },
                )

        acquired = await concurrency_limiter.try_acquire()
        if not acquired:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Gateway concurrency capacity reached. Please retry shortly.",
                headers={"Retry-After": "1"},
            )

        try:
            try:
                await asyncio.to_thread(
                    resolved_store.touch_api_key_last_used,
                    api_key_id,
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
                await asyncio.to_thread(
                    resolved_store.log_usage,
                    user_id=user_id,
                    api_key_id=api_key_id,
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

            if rl_result is not None:
                http_response.headers["X-RateLimit-Limit"] = str(rl_result.limit)
                http_response.headers["X-RateLimit-Remaining"] = str(rl_result.remaining)
                http_response.headers["X-RateLimit-Reset"] = str(rl_result.reset_after)

            return response
        finally:
            await concurrency_limiter.release()

    return application


app = create_app()
