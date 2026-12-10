"""Tests for multi-model rotation and per-(key, model) cooldown fallback."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from langchain_core.messages import AIMessage
import pytest

from gateway.config import Settings
from gateway.router import AllKeysExhaustedError, GatewayRouter, KeyPoolManager
from gateway.schemas import ChatCompletionRequest, ChatMessage


def test_settings_parses_and_deduplicates_provider_models() -> None:
    s = Settings(
        _env_file=None,
        gemini_models="gemini-2.5-flash, gemini-2.5-flash-lite, gemini-2.5-flash, gemini-2.0-flash",
        groq_models="llama-3.3-70b-versatile,llama-3.1-8b-instant",
    )
    assert s.provider_models_for("gemini") == [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash",
    ]
    assert s.provider_models_for("groq") == [
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
    ]
    assert s.provider_models_for("nvidia") == ["nvidia/llama-3.1-nemotron-70b-instruct"]
    assert s.default_model_for("gemini") == "gemini-2.5-flash"


@pytest.mark.anyio
async def test_single_key_rotates_across_multiple_models() -> None:
    settings = Settings(
        _env_file=None,
        gemini_api_keys="AIza_single_key",
        gemini_models="gemini-2.5-flash,gemini-2.5-flash-lite,gemini-2.0-flash",
    )
    called_models: list[str] = []

    def fake_factory(*, provider: str, api_key: object, model: str, **kwargs: object) -> MagicMock:
        called_models.append(model)
        mock = MagicMock()
        mock.ainvoke = AsyncMock(return_value=AIMessage(content=f"ok:{model}"))
        return mock

    pool = KeyPoolManager(settings=settings)
    router = GatewayRouter(settings=settings, key_pool=pool, model_factory=fake_factory)

    req = ChatCompletionRequest(
        provider="gemini",
        messages=[ChatMessage(role="user", content="hi")],
    )
    r1 = await router.complete(req)
    r2 = await router.complete(req)
    r3 = await router.complete(req)

    assert [r1.model, r2.model, r3.model] == [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash",
    ]
    assert called_models == [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash",
    ]


@pytest.mark.anyio
async def test_429_cools_down_only_failing_model_on_same_key() -> None:
    now = 100.0
    settings = Settings(
        _env_file=None,
        gemini_api_keys="AIza_single_key",
        gemini_models="gemini-2.5-flash,gemini-2.5-flash-lite",
        key_cooldown_seconds=60,
    )

    def fake_factory(*, provider: str, api_key: object, model: str, **kwargs: object) -> MagicMock:
        mock = MagicMock()
        if model == "gemini-2.5-flash":
            err = RuntimeError("429 RESOURCE_EXHAUSTED")
            err.status_code = 429  # type: ignore[attr-defined]
            mock.ainvoke = AsyncMock(side_effect=err)
        else:
            mock.ainvoke = AsyncMock(return_value=AIMessage(content="fallback ok"))
        return mock

    pool = KeyPoolManager(settings=settings, clock=lambda: now)
    router = GatewayRouter(settings=settings, key_pool=pool, model_factory=fake_factory)

    req = ChatCompletionRequest(
        provider="gemini",
        messages=[ChatMessage(role="user", content="hi")],
    )
    resp = await router.complete(req)
    assert resp.model == "gemini-2.5-flash-lite"
    assert resp.choices[0].message.content == "fallback ok"

    # Same key is still active overall because gemini-2.5-flash-lite is not in cooldown.
    counts = pool.get_health_counts()
    assert counts["gemini"] == {"active": 1, "cooldown": 0}

    slots = pool.snapshot_slots()["gemini"]
    assert slots[0]["models"]["gemini-2.5-flash"] == "cooldown"
    assert slots[0]["models"]["gemini-2.5-flash-lite"] == "active"


@pytest.mark.anyio
async def test_explicit_model_override_pins_model_and_exhausts_when_cooled_down() -> None:
    settings = Settings(
        _env_file=None,
        gemini_api_keys="AIza_single_key",
        gemini_models="gemini-2.5-flash,gemini-2.5-flash-lite",
    )

    def fake_factory(*, provider: str, api_key: object, model: str, **kwargs: object) -> MagicMock:
        mock = MagicMock()
        err = RuntimeError("429 quota exceeded")
        err.status_code = 429  # type: ignore[attr-defined]
        mock.ainvoke = AsyncMock(side_effect=err)
        return mock

    pool = KeyPoolManager(settings=settings)
    router = GatewayRouter(settings=settings, key_pool=pool, model_factory=fake_factory)

    pinned_req = ChatCompletionRequest(
        provider="gemini",
        model="gemini-2.5-flash",
        messages=[ChatMessage(role="user", content="hi")],
    )
    with pytest.raises(AllKeysExhaustedError):
        await router.complete(pinned_req)
