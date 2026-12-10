"""Development-only non-invasive connectivity checks (zero LLM calls, zero emails)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from gateway.config import Settings, redact_text

logger = logging.getLogger("gateway.startup")

_PROBE_TIMEOUT_SECONDS = 3.0


async def _probe_http(
    client: httpx.AsyncClient,
    name: str,
    url: str,
    *,
    headers: dict[str, str],
    settings: Settings,
) -> tuple[str, dict[str, Any]]:
    """Run a single read-only HTTP GET probe with secret-safe error reporting."""
    try:
        resp = await client.get(url, headers=headers)
        if 200 <= resp.status_code < 300:
            return name, {"status": "connected", "http_status": resp.status_code}
        if name == "resend" and resp.status_code == 401:
            body_lower = resp.text.lower()
            if "restricted_api_key" in body_lower or "restricted to only send emails" in body_lower:
                return name, {
                    "status": "connected",
                    "http_status": resp.status_code,
                    "mode": "send_only",
                }
        if resp.status_code in {401, 403}:
            return name, {"status": "auth_failed", "http_status": resp.status_code}
        return name, {"status": "error", "http_status": resp.status_code}
    except Exception as exc:
        return name, {
            "status": "unreachable",
            "detail": redact_text(str(exc), settings),
        }


async def verify_dev_connections(
    settings: Settings,
    client: httpx.AsyncClient | None = None,
) -> dict[str, dict[str, Any]]:
    """Verify upstream providers, Supabase, and Resend using read-only endpoints.

    Never invokes LLM completions or sends emails, and never logs raw secrets.

    Args:
        settings: Loaded application `Settings`.
        client: Optional `httpx.AsyncClient` for deterministic unit testing.

    Returns:
        Mapping of service name (`groq`, `gemini`, `nvidia`, `supabase`, `resend`)
        to a status dictionary (`connected`, `not_configured`, `auth_failed`, etc.).
    """
    results: dict[str, dict[str, Any]] = {}
    tasks: list[Any] = []

    owns_client = client is None
    active_client = client or httpx.AsyncClient(timeout=_PROBE_TIMEOUT_SECONDS)

    try:
        if settings.groq_api_keys:
            tasks.append(
                _probe_http(
                    active_client,
                    "groq",
                    "https://api.groq.com/openai/v1/models",
                    headers={
                        "Authorization": f"Bearer {settings.groq_api_keys[0].get_secret_value()}"
                    },
                    settings=settings,
                )
            )
        else:
            results["groq"] = {"status": "not_configured"}

        if settings.gemini_api_keys:
            tasks.append(
                _probe_http(
                    active_client,
                    "gemini",
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    headers={
                        "x-goog-api-key": settings.gemini_api_keys[0].get_secret_value()
                    },
                    settings=settings,
                )
            )
        else:
            results["gemini"] = {"status": "not_configured"}

        if settings.nvidia_api_keys:
            tasks.append(
                _probe_http(
                    active_client,
                    "nvidia",
                    "https://integrate.api.nvidia.com/v1/models",
                    headers={
                        "Authorization": f"Bearer {settings.nvidia_api_keys[0].get_secret_value()}"
                    },
                    settings=settings,
                )
            )
        else:
            results["nvidia"] = {"status": "not_configured"}

        supabase_url = settings.supabase_url.strip().rstrip("/")
        supabase_key = settings.resolved_supabase_secret_key()
        if supabase_url and supabase_key:
            tasks.append(
                _probe_http(
                    active_client,
                    "supabase",
                    f"{supabase_url}/auth/v1/.well-known/jwks.json",
                    headers={"apikey": supabase_key},
                    settings=settings,
                )
            )
        else:
            results["supabase"] = {"status": "not_configured"}

        resend_key = settings.resend_api_key.get_secret_value().strip()
        if resend_key:
            tasks.append(
                _probe_http(
                    active_client,
                    "resend",
                    "https://api.resend.com/domains",
                    headers={"Authorization": f"Bearer {resend_key}"},
                    settings=settings,
                )
            )
        else:
            results["resend"] = {"status": "not_configured"}

        if tasks:
            for name, status_info in await asyncio.gather(*tasks):
                results[name] = status_info
    finally:
        if owns_client:
            await active_client.aclose()

    return results


async def run_dev_startup_checks(
    settings: Settings,
    client: httpx.AsyncClient | None = None,
) -> dict[str, dict[str, Any]]:
    """Run and log connectivity checks in development mode only.

    Args:
        settings: Loaded application `Settings`.
        client: Optional `httpx.AsyncClient` for testing.

    Returns:
        Connectivity status dictionary (empty if not in development mode).
    """
    if settings.app_env.strip().lower() != "development":
        return {}

    results = await verify_dev_connections(settings, client=client)
    for name in ("groq", "gemini", "nvidia", "supabase", "resend"):
        info = results.get(name, {"status": "not_configured"})
        status_str = info.get("status", "unknown")
        if status_str == "connected":
            mode = info.get("mode")
            suffix = "send-only key" if mode == "send_only" else f"HTTP {info.get('http_status')}"
            logger.info("[dev-check] %-8s -> CONNECTED (%s)", name, suffix)
        elif status_str == "not_configured":
            logger.info("[dev-check] %-8s -> not configured", name)
        else:
            logger.warning("[dev-check] %-8s -> %s (%s)", name, status_str, info.get("http_status") or info.get("detail", ""))
    return results
