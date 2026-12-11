"""Structured documentation payload builder for the AAL2-protected /docs portal."""

from __future__ import annotations

from typing import Any

from gateway.config import Settings

_PROVIDER_META: tuple[tuple[str, str, str], ...] = (
    ("groq", "Groq", "ChatGroq"),
    ("gemini", "Google Gemini", "ChatGoogleGenerativeAI"),
    ("nvidia", "NVIDIA Nemotron", "ChatNVIDIA"),
)


def _build_provider_catalog(
    settings: Settings,
    key_slots: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Build non-secret provider metadata and live key-slot counts."""
    providers: list[dict[str, Any]] = []
    for provider_id, display_name, langchain_class in _PROVIDER_META:
        slots = key_slots.get(provider_id, [])
        active_keys = sum(1 for slot in slots if slot.get("status") == "active")
        cooldown_keys = sum(1 for slot in slots if slot.get("status") == "cooldown")
        providers.append(
            {
                "id": provider_id,
                "name": display_name,
                "langchain_class": langchain_class,
                "default_model": settings.default_model_for(provider_id),
                "models": settings.provider_models_for(provider_id),
                "active_keys": active_keys,
                "cooldown_keys": cooldown_keys,
            }
        )
    return providers


def build_docs_payload(
    settings: Settings,
    key_slots: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Return structured, secret-free documentation payload for GET /docs/data."""
    base_url = settings.resolved_base_url()
    providers = _build_provider_catalog(settings, key_slots)

    return {
        "base_url": base_url,
        "gateway": {
            "title": "LLM Inference Gateway",
            "version": "0.1.0",
            "app_env": settings.app_env,
            "key_cooldown_seconds": settings.key_cooldown_seconds,
            "allowed_origins": settings.resolved_allowed_origins(),
        },
        "providers": providers,
        "sections": [
            {
                "id": "overview",
                "title": "Overview & Architecture",
                "summary": (
                    "Single-container FastAPI gateway with LangGraph routing, "
                    "round-robin key pools, and automatic cooldown fallback."
                ),
                "callouts": [],
                "endpoints": [],
                "tables": [],
                "examples": {},
            }
        ],
    }
