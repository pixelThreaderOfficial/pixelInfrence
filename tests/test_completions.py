"""Integration tests for POST /v1/chat/completions and live GET /health cooldown sync."""

from __future__ import annotations

import logging
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient
import httpx
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
import pytest

from gateway.config import Settings
from gateway.main import create_app


class FakeClock:
    """Deterministic monotonic clock for FastAPI cooldown integration tests."""

    def __init__(self, initial: float = 500.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeRateLimitError(Exception):
    """Simulated upstream 429 error."""

    def __init__(self, message: str, status_code: int = 429) -> None:
        super().__init__(message)
        self.status_code = status_code


def _configure_env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    groq: str = "gsk_int_1,gsk_int_2",
    gemini: str = "AIza_int_1",
    nvidia: str = "nvapi_int_1",
    cooldown: int = 60,
) -> Settings:
    monkeypatch.setenv("GROQ_API_KEYS", groq)
    monkeypatch.setenv("GEMINI_API_KEYS", gemini)
    monkeypatch.setenv("NVIDIA_API_KEYS", nvidia)
    monkeypatch.setenv("KEY_COOLDOWN_SECONDS", str(cooldown))
    return Settings(_env_file=None)


def test_completions_forwards_parameters_and_returns_openai_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _configure_env(monkeypatch)
    captured_factory_kwargs: list[dict[str, Any]] = []
    captured_messages: list[Any] = []

    def model_factory(**kwargs: Any) -> MagicMock:
        captured_factory_kwargs.append(kwargs)
        llm = MagicMock()

        async def _ainvoke(messages: Any) -> AIMessage:
            captured_messages.append(messages)
            return AIMessage(
                content="Hello from Gemini!",
                usage_metadata={
                    "input_tokens": 12,
                    "output_tokens": 5,
                    "total_tokens": 17,
                },
            )

        llm.ainvoke = AsyncMock(side_effect=_ainvoke)
        return llm

    app = create_app(settings=settings, model_factory=model_factory)
    client = TestClient(app)

    response = client.post(
        "/v1/chat/completions",
        json={
            "provider": "gemini",
            "model": "gemini-2.5-pro",
            "temperature": 0.3,
            "max_tokens": 256,
            "messages": [
                {"role": "system", "content": "Be concise."},
                {"role": "user", "content": "Say hi"},
            ],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "chat.completion"
    assert body["id"].startswith("chatcmpl-")
    assert isinstance(body["created"], int)
    assert body["provider"] == "gemini"
    assert body["model"] == "gemini-2.5-pro"
    assert body["choices"] == [
        {
            "index": 0,
            "message": {"role": "assistant", "content": "Hello from Gemini!"},
            "finish_reason": "stop",
        }
    ]
    assert body["usage"] == {
        "prompt_tokens": 12,
        "completion_tokens": 5,
        "total_tokens": 17,
    }

    assert len(captured_factory_kwargs) == 1
    assert captured_factory_kwargs[0]["provider"] == "gemini"
    assert captured_factory_kwargs[0]["model"] == "gemini-2.5-pro"
    assert captured_factory_kwargs[0]["temperature"] == 0.3
    assert captured_factory_kwargs[0]["max_tokens"] == 256
    assert captured_factory_kwargs[0]["api_key"].get_secret_value() == "AIza_int_1"

    assert len(captured_messages) == 1
    assert isinstance(captured_messages[0][0], SystemMessage)
    assert isinstance(captured_messages[0][1], HumanMessage)


def test_completions_429_updates_live_health_and_recovers_after_cooldown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _configure_env(monkeypatch, cooldown=30)
    clock = FakeClock()

    def model_factory(**kwargs: Any) -> MagicMock:
        secret = kwargs["api_key"].get_secret_value()
        llm = MagicMock()
        if secret == "gsk_int_1":
            llm.ainvoke = AsyncMock(
                side_effect=FakeRateLimitError("429 rate limit exceeded", 429)
            )
        else:
            llm.ainvoke = AsyncMock(return_value=AIMessage(content=f"ok-{secret}"))
        return llm

    app = create_app(settings=settings, model_factory=model_factory, clock=clock)
    client = TestClient(app)

    # First call hits groq key 0 (429) and falls back to gemini
    res = client.post(
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": "ping"}]},
    )
    assert res.status_code == 200
    assert res.json()["provider"] == "gemini"

    health_during_cooldown = client.get("/health").json()
    assert health_during_cooldown["providers"]["groq"] == {"active": 1, "cooldown": 1}
    assert health_during_cooldown["providers"]["gemini"] == {"active": 1, "cooldown": 0}

    # Advance clock past key_cooldown_seconds -> /health restores active count
    clock.advance(30.0)
    health_after_cooldown = client.get("/health").json()
    assert health_after_cooldown["providers"]["groq"] == {"active": 2, "cooldown": 0}


def test_completions_returns_503_with_retry_after_when_exhausted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _configure_env(
        monkeypatch, groq="", gemini="", nvidia="", cooldown=42
    )
    app = create_app(settings=settings)
    client = TestClient(app)

    res = client.post(
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": "hello"}]},
    )
    assert res.status_code == 503
    assert res.headers.get("retry-after") == "42"
    assert "No active API keys" in res.json()["detail"]


def test_completions_validation_and_streaming_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _configure_env(monkeypatch)
    app = create_app(settings=settings)
    client = TestClient(app)

    # Empty messages -> 422
    res_empty = client.post("/v1/chat/completions", json={"messages": []})
    assert res_empty.status_code == 422

    # Invalid provider -> 422
    res_bad_provider = client.post(
        "/v1/chat/completions",
        json={
            "provider": "openai",
            "messages": [{"role": "user", "content": "hi"}],
        },
    )
    assert res_bad_provider.status_code == 422

    # stream=true -> 400
    res_stream = client.post(
        "/v1/chat/completions",
        json={
            "stream": True,
            "messages": [{"role": "user", "content": "hi"}],
        },
    )
    assert res_stream.status_code == 400
    assert "not supported" in res_stream.json()["detail"].lower()


@pytest.mark.anyio
async def test_completions_never_leaks_secrets_on_upstream_errors(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "gsk_ultra_secret_value_12345"
    settings = _configure_env(monkeypatch, groq=secret, gemini="", nvidia="")

    def model_factory(**kwargs: Any) -> MagicMock:
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            side_effect=RuntimeError(f"Upstream failure using bearer {secret}")
        )
        return llm

    app = create_app(settings=settings, model_factory=model_factory)
    transport = httpx.ASGITransport(app=app)

    with caplog.at_level(logging.WARNING, logger="gateway"):
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as async_client:
            res = await async_client.post(
                "/v1/chat/completions",
                json={"messages": [{"role": "user", "content": "boom"}]},
            )

    assert res.status_code == 502
    assert secret not in res.text
    assert "[REDACTED]" in res.text
    assert secret not in caplog.text
