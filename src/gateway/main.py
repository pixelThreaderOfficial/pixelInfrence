"""FastAPI application entrypoint."""

from __future__ import annotations

import logging
from typing import Any, Callable, Literal

from fastapi import FastAPI, HTTPException
from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel

from gateway.config import Settings, get_settings, redact_text
from gateway.providers import build_chat_model
from gateway.router import (
    AllKeysExhaustedError,
    GatewayRouter,
    KeyPoolManager,
    UpstreamProviderError,
)
from gateway.schemas import ChatCompletionRequest, ChatCompletionResponse

logger = logging.getLogger("gateway.main")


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
) -> FastAPI:
    """Create and configure the FastAPI gateway application."""
    resolved_settings = settings or get_settings()
    application = FastAPI(title="LLM Inference Gateway", version="0.1.0")
    application.state.settings = resolved_settings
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

    logger.info("Gateway initialized: %s", resolved_settings.safe_summary())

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

    @application.post("/v1/chat/completions", response_model=ChatCompletionResponse)
    async def chat_completions(
        request: ChatCompletionRequest,
    ) -> ChatCompletionResponse:
        if request.stream:
            raise HTTPException(
                status_code=400,
                detail="Streaming (stream=true) is not supported in v1.",
            )
        try:
            return await router.complete(request)
        except AllKeysExhaustedError as exc:
            raise HTTPException(
                status_code=503,
                detail=str(exc),
                headers={"Retry-After": str(resolved_settings.key_cooldown_seconds)},
            ) from exc
        except UpstreamProviderError as exc:
            raise HTTPException(
                status_code=502,
                detail=redact_text(str(exc), resolved_settings),
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=redact_text(str(exc), resolved_settings),
            ) from exc

    return application


app = create_app()
