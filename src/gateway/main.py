"""FastAPI application entrypoint."""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from gateway.config import Settings, get_settings

logger = logging.getLogger("gateway.main")


class ProviderHealth(BaseModel):
    """Active and cooldown key counts for a single upstream provider."""

    active: int
    cooldown: int


class HealthResponse(BaseModel):
    """Typed response payload for GET /health."""

    status: Literal["ok"]
    providers: dict[str, ProviderHealth]


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI gateway application."""
    resolved_settings = settings or get_settings()
    application = FastAPI(title="LLM Inference Gateway", version="0.1.0")
    application.state.settings = resolved_settings
    application.state.provider_key_counts = {
        provider: {"active": count, "cooldown": 0}
        for provider, count in resolved_settings.provider_key_counts().items()
    }

    logger.info("Gateway initialized: %s", resolved_settings.safe_summary())

    @application.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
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

    return application


app = create_app()
