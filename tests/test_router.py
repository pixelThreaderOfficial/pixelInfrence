"""Unit tests for KeyPoolManager round-robin, cooldown fallback, and GatewayRouter."""

from __future__ import annotations

import logging
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from langchain_core.messages import AIMessage
import pytest

from gateway.config import Settings
from gateway.router import (
    AllKeysExhaustedError,
    GatewayRouter,
    KeyPoolManager,
    is_retryable_provider_error,
)
from gateway.schemas import ChatCompletionRequest, ChatMessage


class FakeClock:
    """Deterministic monotonic clock for cooldown tests."""

    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeRateLimitError(Exception):
    """Simulated upstream 429 error with status_code attribute."""

    def __init__(self, message: str, status_code: int = 429) -> None:
        super().__init__(message)
        self.status_code = status_code


def _make_settings(
    monkeypatch: pytest.MonkeyPatch,
    *,
    groq: str = "gsk_1,gsk_2",
    gemini: str = "AIza_1,AIza_2",
    nvidia: str = "nvapi_1",
    cooldown: int = 60,
) -> Settings:
    monkeypatch.setenv("GROQ_API_KEYS", groq)
    monkeypatch.setenv("GEMINI_API_KEYS", gemini)
    monkeypatch.setenv("NVIDIA_API_KEYS", nvidia)
    monkeypatch.setenv("KEY_COOLDOWN_SECONDS", str(cooldown))
    return Settings(_env_file=None)


@pytest.mark.anyio
async def test_default_round_robin_across_providers_and_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(monkeypatch)
    clock = FakeClock()
    pool = KeyPoolManager(settings=settings, clock=clock)

    seen_calls: list[tuple[str, str, str]] = []

    def model_factory(**kwargs: Any) -> MagicMock:
        provider = kwargs["provider"]
        secret = kwargs["api_key"].get_secret_value()
        model = kwargs["model"]
        seen_calls.append((provider, secret, model))
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=AIMessage(
                content=f"ok-{provider}-{secret}",
                usage_metadata={"input_tokens": 2, "output_tokens": 3, "total_tokens": 5},
            )
        )
        return llm

    router = GatewayRouter(settings=settings, key_pool=pool, model_factory=model_factory)
    req = ChatCompletionRequest(messages=[ChatMessage(role="user", content="hello")])

    responses = [await router.complete(req) for _ in range(6)]
    assert [r.provider for r in responses] == [
        "groq",
        "gemini",
        "nvidia",
        "groq",
        "gemini",
        "nvidia",
    ]
    assert [(p, s) for p, s, _ in seen_calls] == [
        ("groq", "gsk_1"),
        ("gemini", "AIza_1"),
        ("nvidia", "nvapi_1"),
        ("groq", "gsk_2"),
        ("gemini", "AIza_2"),
        ("nvidia", "nvapi_1"),
    ]


@pytest.mark.anyio
async def test_provider_and_model_override_rotates_provider_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(monkeypatch)
    clock = FakeClock()
    pool = KeyPoolManager(settings=settings, clock=clock)

    seen_calls: list[tuple[str, str, str]] = []

    def model_factory(**kwargs: Any) -> MagicMock:
        seen_calls.append(
            (kwargs["provider"], kwargs["api_key"].get_secret_value(), kwargs["model"])
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=AIMessage(content="gemini-reply"))
        return llm

    router = GatewayRouter(settings=settings, key_pool=pool, model_factory=model_factory)
    req = ChatCompletionRequest(
        messages=[ChatMessage(role="user", content="hi")],
        provider="gemini",
        model="gemini-2.5-pro",
    )

    r1 = await router.complete(req)
    r2 = await router.complete(req)
    r3 = await router.complete(req)

    assert [r1.provider, r2.provider, r3.provider] == ["gemini", "gemini", "gemini"]
    assert [r1.model, r2.model, r3.model] == [
        "gemini-2.5-pro",
        "gemini-2.5-pro",
        "gemini-2.5-pro",
    ]
    assert seen_calls == [
        ("gemini", "AIza_1", "gemini-2.5-pro"),
        ("gemini", "AIza_2", "gemini-2.5-pro"),
        ("gemini", "AIza_1", "gemini-2.5-pro"),
    ]


@pytest.mark.anyio
async def test_429_cooldown_and_fallback_unpinned_and_pinned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(monkeypatch, cooldown=30)
    clock = FakeClock()
    health_snapshots: list[dict[str, dict[str, int]]] = []
    pool = KeyPoolManager(
        settings=settings,
        clock=clock,
        on_change=lambda counts: health_snapshots.append(counts),
    )

    def model_factory(**kwargs: Any) -> MagicMock:
        secret = kwargs["api_key"].get_secret_value()
        llm = MagicMock()
        if secret == "gsk_1":
            llm.ainvoke = AsyncMock(
                side_effect=FakeRateLimitError("429 Too Many Requests for gsk_1", 429)
            )
        else:
            llm.ainvoke = AsyncMock(return_value=AIMessage(content=f"from-{secret}"))
        return llm

    router = GatewayRouter(settings=settings, key_pool=pool, model_factory=model_factory)

    # Unpinned request: hits groq gsk_1 (429), cools it down, falls back to gemini AIza_1
    res_unpinned = await router.complete(
        ChatCompletionRequest(messages=[ChatMessage(role="user", content="test")])
    )
    assert res_unpinned.provider == "gemini"
    assert res_unpinned.choices[0].message.content == "from-AIza_1"

    counts = pool.get_health_counts()
    assert counts["groq"] == {"active": 1, "cooldown": 1}
    assert len(health_snapshots) >= 1

    # Pinned to groq: gsk_1 is in cooldown, so it must use gsk_2 directly
    res_pinned = await router.complete(
        ChatCompletionRequest(
            messages=[ChatMessage(role="user", content="test")],
            provider="groq",
        )
    )
    assert res_pinned.provider == "groq"
    assert res_pinned.choices[0].message.content == "from-gsk_2"


def test_cooldown_expires_after_key_cooldown_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(
        monkeypatch, groq="gsk_only", gemini="", nvidia="", cooldown=45
    )
    clock = FakeClock(initial=1000.0)
    pool = KeyPoolManager(settings=settings, clock=clock)

    slot = pool.select_next()
    assert slot is not None and slot.secret.get_secret_value() == "gsk_only"

    pool.mark_cooldown("groq", 0)
    assert pool.get_health_counts()["groq"] == {"active": 0, "cooldown": 1}
    assert pool.select_next() is None

    clock.advance(44.9)
    assert pool.select_next() is None

    clock.advance(0.1)
    assert pool.get_health_counts()["groq"] == {"active": 1, "cooldown": 0}
    recovered = pool.select_next()
    assert recovered is not None and recovered.secret.get_secret_value() == "gsk_only"


@pytest.mark.anyio
async def test_all_keys_exhausted_raises_without_secret_leak(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = _make_settings(
        monkeypatch,
        groq="gsk_super_secret_1,gsk_super_secret_2",
        gemini="AIza_super_secret_1",
        nvidia="",
        cooldown=60,
    )
    clock = FakeClock()
    pool = KeyPoolManager(settings=settings, clock=clock)

    def failing_factory(**kwargs: Any) -> MagicMock:
        secret = kwargs["api_key"].get_secret_value()
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            side_effect=FakeRateLimitError(
                f"429 quota exceeded for key {secret}", status_code=429
            )
        )
        return llm

    router = GatewayRouter(
        settings=settings, key_pool=pool, model_factory=failing_factory
    )

    with caplog.at_level(logging.WARNING, logger="gateway.router"):
        with pytest.raises(AllKeysExhaustedError) as exc_info:
            await router.complete(
                ChatCompletionRequest(
                    messages=[ChatMessage(role="user", content="fail all")]
                )
            )

    err_text = str(exc_info.value)
    for secret in ("gsk_super_secret_1", "gsk_super_secret_2", "AIza_super_secret_1"):
        assert secret not in err_text
        assert secret not in caplog.text

    assert pool.get_health_counts() == {
        "groq": {"active": 0, "cooldown": 2},
        "gemini": {"active": 0, "cooldown": 1},
        "nvidia": {"active": 0, "cooldown": 0},
    }


def test_is_retryable_provider_error_classification() -> None:
    assert is_retryable_provider_error(FakeRateLimitError("rate limit", 429)) is True
    assert is_retryable_provider_error(FakeRateLimitError("bad gateway", 502)) is True
    assert is_retryable_provider_error(RuntimeError("ResourceExhausted: quota")) is True
    assert is_retryable_provider_error(ValueError("invalid model name")) is False
