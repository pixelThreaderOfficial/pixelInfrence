"""Tests for think=False default, think=True max_tokens bypass, and raw metrics passthrough."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from pydantic import SecretStr

from gateway.auth import generate_gateway_api_key
from gateway.config import Settings
from gateway.main import create_app
from gateway.providers import build_chat_model
from gateway.store import InMemoryGatewayStore


def test_build_chat_model_disables_thinking_by_default_and_ignores_max_tokens_when_think_true() -> None:
    gemini_off = build_chat_model(
        provider="gemini",
        api_key=SecretStr("AIza_test"),
        model="gemini-3.5-flash-lite",
        max_tokens=200,
        think=False,
    )
    assert getattr(gemini_off, "thinking_budget", None) == 0
    assert getattr(gemini_off, "include_thoughts", None) is False
    assert getattr(gemini_off, "max_output_tokens", None) == 200

    gemini_on = build_chat_model(
        provider="gemini",
        api_key=SecretStr("AIza_test"),
        model="gemini-3.5-flash-lite",
        max_tokens=200,
        think=True,
    )
    assert getattr(gemini_on, "include_thoughts", None) is True
    assert getattr(gemini_on, "max_output_tokens", None) is None

    nvidia_off = build_chat_model(
        provider="nvidia",
        api_key=SecretStr("nvapi_test"),
        model="nvidia/nemotron-3.5-lightning-30b-a3b",
        max_tokens=200,
        think=False,
    )
    assert nvidia_off.model_kwargs["extra_body"]["chat_template_kwargs"]["enable_thinking"] is False
    assert getattr(nvidia_off, "max_tokens", None) == 200

    nvidia_on = build_chat_model(
        provider="nvidia",
        api_key=SecretStr("nvapi_test"),
        model="nvidia/nemotron-3.5-lightning-30b-a3b",
        max_tokens=200,
        think=True,
    )
    assert nvidia_on.model_kwargs["extra_body"]["chat_template_kwargs"]["enable_thinking"] is True
    assert getattr(nvidia_on, "max_tokens", None) != 200


def test_completions_passes_think_and_returns_raw_metrics() -> None:
    store = InMemoryGatewayStore()
    raw_key, key_prefix, key_hash = generate_gateway_api_key()
    store.create_api_key(user_id="u-1", name="test", key_prefix=key_prefix, key_hash=key_hash)

    captured_calls: list[dict[str, object]] = []

    def fake_factory(**kwargs: object) -> MagicMock:
        captured_calls.append(dict(kwargs))
        mock = MagicMock()
        mock.ainvoke = AsyncMock(
            return_value=AIMessage(
                content="clean answer",
                usage_metadata={"input_tokens": 12, "output_tokens": 8, "total_tokens": 20},
                response_metadata={"finish_reason": "stop", "model_name": "openai/gpt-oss-120b"},
                additional_kwargs={"reasoning_content": "step by step"},
            )
        )
        return mock

    settings = Settings(_env_file=None, groq_api_keys="gsk_test")
    app = create_app(settings=settings, store=store, model_factory=fake_factory)
    client = TestClient(app)

    # Default think=False
    r1 = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {raw_key}"},
        json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 150},
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert captured_calls[0]["think"] is False
    assert captured_calls[0]["max_tokens"] == 150
    assert body1["metrics"]["response_metadata"]["finish_reason"] == "stop"
    assert body1["metrics"]["usage_metadata"]["total_tokens"] == 20
    assert body1["metrics"]["additional_kwargs"]["reasoning_content"] == "step by step"

    # Explicit think=True
    r2 = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {raw_key}"},
        json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 150, "think": True},
    )
    assert r2.status_code == 200
    assert captured_calls[1]["think"] is True
