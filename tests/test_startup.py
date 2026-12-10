"""Tests for dev-only non-invasive startup checks and quiet production logging."""

from __future__ import annotations

import logging

import httpx
import pytest

from gateway.config import Settings
from gateway.main import create_app
from gateway.startup import run_dev_startup_checks, verify_dev_connections
from gateway.store import InMemoryGatewayStore


@pytest.mark.anyio
async def test_verify_dev_connections_uses_readonly_probes_and_redacts_secrets() -> None:
    visited_urls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        visited_urls.append((request.method, str(request.url)))
        if "api.groq.com" in str(request.url):
            return httpx.Response(200, json={"data": []})
        if "generativelanguage.googleapis.com" in str(request.url):
            return httpx.Response(401, json={"error": "bad key"})
        if "integrate.api.nvidia.com" in str(request.url):
            raise httpx.ConnectError("connect failed for nvapi_secret_nvidia_123")
        if "jwks.json" in str(request.url):
            return httpx.Response(200, json={"keys": []})
        if "api.resend.com/domains" in str(request.url):
            return httpx.Response(200, json={"data": []})
        return httpx.Response(404)

    settings = Settings(
        _env_file=None,
        app_env="development",
        groq_api_keys="gsk_secret_groq_123",
        gemini_api_keys="AIza_secret_gemini_123",
        nvidia_api_keys="nvapi_secret_nvidia_123",
        supabase_url="https://demo.supabase.co",
        supabase_secret_key="sb_secret_supabase_123",
        resend_api_key="re_secret_resend_123",
    )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        results = await verify_dev_connections(settings, client=client)

    assert all(method == "GET" for method, _ in visited_urls)
    assert not any("chat/completions" in url or "generateContent" in url for _, url in visited_urls)
    assert not any(url.endswith("/emails") for _, url in visited_urls)

    assert results["groq"]["status"] == "connected"
    assert results["gemini"]["status"] == "auth_failed"
    assert results["nvidia"]["status"] == "unreachable"
    assert "nvapi_secret_nvidia_123" not in results["nvidia"]["detail"]
    assert "[REDACTED]" in results["nvidia"]["detail"]
    assert results["supabase"]["status"] == "connected"
    assert results["resend"]["status"] == "connected"


@pytest.mark.anyio
async def test_verify_dev_connections_recognizes_resend_send_only_key() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={
                "statusCode": 401,
                "name": "restricted_api_key",
                "message": "This API key is restricted to only send emails.",
            },
        )

    settings = Settings(
        _env_file=None,
        app_env="development",
        resend_api_key="re_send_only_123",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        results = await verify_dev_connections(settings, client=client)

    assert results["resend"]["status"] == "connected"
    assert results["resend"]["mode"] == "send_only"


@pytest.mark.anyio
async def test_run_dev_startup_checks_skipped_in_production() -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200)

    settings = Settings(
        _env_file=None,
        app_env="production",
        groq_api_keys="gsk_secret_groq_123",
        supabase_url="https://demo.supabase.co",
        supabase_secret_key="sb_secret_supabase_123",
        resend_api_key="re_secret_resend_123",
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        results = await run_dev_startup_checks(settings, client=client)

    assert results == {}
    assert called is False


def test_production_mode_suppresses_info_logging() -> None:
    prod_settings = Settings(_env_file=None, app_env="production")
    create_app(settings=prod_settings, store=InMemoryGatewayStore())
    assert logging.getLogger("gateway").level == logging.WARNING

    dev_settings = Settings(_env_file=None, app_env="development")
    create_app(settings=dev_settings, store=InMemoryGatewayStore())
    assert logging.getLogger("gateway").level == logging.INFO
