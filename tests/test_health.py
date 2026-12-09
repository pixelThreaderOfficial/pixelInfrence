"""Integration tests for GET /health key-count reporting and secret safety."""

import logging
import httpx
import pytest
from fastapi.testclient import TestClient

from gateway.config import Settings
from gateway.main import HealthResponse, create_app


def test_health_reports_configured_provider_key_counts(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("GROQ_API_KEYS", "gsk_test_1,gsk_test_2")
    monkeypatch.setenv("GEMINI_API_KEYS", "AIza_test_1")
    monkeypatch.setenv("NVIDIA_API_KEYS", "nvapi_test_1,nvapi_test_2,nvapi_test_3")

    settings = Settings(_env_file=None)
    with caplog.at_level(logging.INFO, logger="gateway.main"):
        application = create_app(settings=settings)

    client = TestClient(application)
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    validated = HealthResponse.model_validate(payload)
    assert validated.status == "ok"
    assert payload == {
        "status": "ok",
        "providers": {
            "groq": {"active": 2, "cooldown": 0},
            "gemini": {"active": 1, "cooldown": 0},
            "nvidia": {"active": 3, "cooldown": 0},
        },
    }
    assert "gsk_test_1" not in caplog.text
    assert "AIza_test_1" not in caplog.text
    assert "nvapi_test_1" not in caplog.text


def test_health_reflects_cooldown_counts_from_app_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GROQ_API_KEYS", "gsk_1,gsk_2,gsk_3")
    monkeypatch.setenv("GEMINI_API_KEYS", "AIza_1,AIza_2")
    monkeypatch.setenv("NVIDIA_API_KEYS", "")

    settings = Settings(_env_file=None)
    application = create_app(settings=settings)

    # Simulate Phase 2 router placing 1 Groq key and 2 Gemini keys into cooldown
    application.state.provider_key_counts["groq"] = {"active": 2, "cooldown": 1}
    application.state.provider_key_counts["gemini"] = {"active": 0, "cooldown": 2}

    client = TestClient(application)
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "providers": {
            "groq": {"active": 2, "cooldown": 1},
            "gemini": {"active": 0, "cooldown": 2},
            "nvidia": {"active": 0, "cooldown": 0},
        },
    }


@pytest.mark.anyio
async def test_health_never_leaks_secrets_via_httpx(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_values = [
        "gsk_secret_leak_check",
        "AIza_secret_leak_check",
        "nvapi_secret_leak_check",
        "sb_anon_leak_check",
        "sb_service_leak_check",
        "sb_jwt_leak_check",
        "re_resend_leak_check",
        "admin_secret_leak_check",
    ]
    monkeypatch.setenv("GROQ_API_KEYS", secret_values[0])
    monkeypatch.setenv("GEMINI_API_KEYS", secret_values[1])
    monkeypatch.setenv("NVIDIA_API_KEYS", secret_values[2])
    monkeypatch.setenv("SUPABASE_ANON_KEY", secret_values[3])
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", secret_values[4])
    monkeypatch.setenv("SUPABASE_JWT_SECRET", secret_values[5])
    monkeypatch.setenv("RESEND_API_KEY", secret_values[6])
    monkeypatch.setenv("ADMIN_SECRET", secret_values[7])

    application = create_app(settings=Settings(_env_file=None))

    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as async_client:
        response = await async_client.get("/health")

    assert response.status_code == 200
    body_text = response.text
    for secret in secret_values:
        assert secret not in body_text
