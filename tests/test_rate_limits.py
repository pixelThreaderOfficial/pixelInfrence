"""Tests for Phase 9 rate limiting, bounded concurrency, config persistence, and timeseries."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient
import httpx
import jwt
from langchain_core.messages import AIMessage
import pytest

from gateway.auth import RateLimitResult, SlidingWindowRateLimiter, hash_token
from gateway.config import Settings
from gateway.main import AsyncConcurrencyLimiter, create_app
from gateway.store import InMemoryGatewayStore, SupabaseGatewayStore

JWT_SECRET = "test-super-secret-jwt-key-32-bytes!"


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "groq_api_keys": "gsk_test_key_1",
        "gemini_api_keys": "AIza_test_key_1",
        "nvidia_api_keys": "nvapi_test_key_1",
        "supabase_url": "https://example.supabase.co",
        "supabase_service_role_key": "srk_test_secret",
        "supabase_jwt_secret": JWT_SECRET,
        "resend_api_key": "re_test_secret",
        "resend_from_email": "gateway@example.com",
        "admin_secret": "admin_test_secret",
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[arg-type]


def _make_jwt(
    *,
    user_id: str = "user-1",
    email: str = "owner@example.com",
    aal: str = "aal2",
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "email": email,
        "aud": "authenticated",
        "aal": aal,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def _fake_model_factory(delay_seconds: float = 0.0) -> Any:
    def _factory(
        *,
        provider: str,
        model: str,
        api_key: str,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Any:
        del provider, model, api_key, temperature, max_tokens
        mock_model = MagicMock()

        async def _ainvoke(*args: Any, **kwargs: Any) -> AIMessage:
            del args, kwargs
            if delay_seconds > 0:
                await asyncio.sleep(delay_seconds)
            return AIMessage(
                content="ok",
                usage_metadata={"input_tokens": 5, "output_tokens": 3, "total_tokens": 8},
            )

        mock_model.ainvoke = AsyncMock(side_effect=_ainvoke)
        return mock_model

    return _factory


def test_sliding_window_check_many_is_atomic_and_returns_metadata() -> None:
    now = 1000.0
    limiter = SlidingWindowRateLimiter(clock=lambda: now)

    r1 = limiter.check_many([("user:u1", 2), ("global", 2)], window_seconds=60.0)
    assert isinstance(r1, RateLimitResult)
    assert r1.allowed is True
    assert r1.remaining == 1

    # Exhaust global via another user
    r2 = limiter.check_many([("user:u2", 2), ("global", 2)], window_seconds=60.0)
    assert r2.allowed is True
    assert r2.remaining == 0

    # u1 still has 1/2 user quota, but global is 2/2 -> must fail WITHOUT incrementing user:u1
    r3 = limiter.check_many([("user:u1", 2), ("global", 2)], window_seconds=60.0)
    assert r3.allowed is False
    assert r3.scope == "global"
    assert r3.remaining == 0
    assert r3.retry_after >= 1
    assert r3.reset_after >= 1

    peek_u1 = limiter.peek("user:u1", limit=2, window_seconds=60.0)
    assert peek_u1.remaining == 1  # user:u1 was NOT incremented when global failed

    # Advance past window -> allowed again
    now += 61.0
    r4 = limiter.check_many([("user:u1", 2), ("global", 2)], window_seconds=60.0)
    assert r4.allowed is True
    assert r4.remaining == 1


def test_sliding_window_prunes_stale_buckets_periodically() -> None:
    now = 100.0
    limiter = SlidingWindowRateLimiter(clock=lambda: now)

    for i in range(255):
        assert limiter.check(f"key:{i}", limit=5, window_seconds=60.0) is True
    assert len(limiter._buckets) == 255

    # Advance past window and trigger the 256th call
    now += 120.0
    assert limiter.check("key:fresh", limit=5, window_seconds=60.0) is True
    assert len(limiter._buckets) == 1
    assert "key:fresh" in limiter._buckets


def test_per_user_rate_limit_aggregates_across_multiple_keys_and_global_limit() -> None:
    store = InMemoryGatewayStore()
    u1_k1 = "gw_user1_key1_abcdef123456"
    u1_k2 = "gw_user1_key2_abcdef123456"
    u2_k1 = "gw_user2_key1_abcdef123456"
    store.create_api_key(user_id="u1", name="k1", key_prefix=u1_k1[:10], key_hash=hash_token(u1_k1))
    store.create_api_key(user_id="u1", name="k2", key_prefix=u1_k2[:10], key_hash=hash_token(u1_k2))
    store.create_api_key(user_id="u2", name="k3", key_prefix=u2_k1[:10], key_hash=hash_token(u2_k1))

    app = create_app(
        settings=_make_settings(per_user_rate_limit_per_min=2, global_rate_limit_per_min=3),
        model_factory=_fake_model_factory(),
        store=store,
    )
    client = TestClient(app)

    # u1 uses key 1, then key 2 -> both count toward u1's per_user limit of 2
    r1 = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {u1_k1}"},
        json={"messages": [{"role": "user", "content": "1"}]},
    )
    assert r1.status_code == 200
    assert "X-RateLimit-Limit" in r1.headers
    assert r1.headers["X-RateLimit-Remaining"] == "1"
    assert int(r1.headers["X-RateLimit-Reset"]) >= 1

    r2 = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {u1_k2}"},
        json={"messages": [{"role": "user", "content": "2"}]},
    )
    assert r2.status_code == 200
    assert r2.headers["X-RateLimit-Remaining"] == "0"

    # 3rd request from u1 (even on key 1) hits per-user limit -> 429
    r3 = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {u1_k1}"},
        json={"messages": [{"role": "user", "content": "3"}]},
    )
    assert r3.status_code == 429
    assert r3.headers["X-RateLimit-Remaining"] == "0"
    assert int(r3.headers["Retry-After"]) >= 1
    assert int(r3.headers["X-RateLimit-Reset"]) >= 1

    # u2 can still make 1 request (global is at 2/3), then 2nd u2 request hits global limit 3/3
    r4 = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {u2_k1}"},
        json={"messages": [{"role": "user", "content": "4"}]},
    )
    assert r4.status_code == 200

    r5 = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {u2_k1}"},
        json={"messages": [{"role": "user", "content": "5"}]},
    )
    assert r5.status_code == 429
    assert int(r5.headers["Retry-After"]) >= 1


def test_concurrency_limiter_caps_in_flight_requests_and_returns_503() -> None:
    store = InMemoryGatewayStore()
    raw_key = "gw_conc_test_key_1234567890"
    store.create_api_key(user_id="u1", name="c1", key_prefix=raw_key[:10], key_hash=hash_token(raw_key))

    app = create_app(
        settings=_make_settings(
            max_concurrent_requests=2,
            per_user_rate_limit_per_min=100,
            global_rate_limit_per_min=100,
        ),
        model_factory=_fake_model_factory(delay_seconds=0.15),
        store=store,
    )

    async def _run() -> list[httpx.Response]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            req_kwargs: dict[str, Any] = {
                "url": "/v1/chat/completions",
                "headers": {"Authorization": f"Bearer {raw_key}"},
                "json": {"messages": [{"role": "user", "content": "hi"}]},
            }
            return list(
                await asyncio.gather(
                    client.post(**req_kwargs),
                    client.post(**req_kwargs),
                    client.post(**req_kwargs),
                )
            )

    responses = asyncio.run(_run())
    statuses = sorted(r.status_code for r in responses)
    assert statuses == [200, 200, 503]
    rejected = [r for r in responses if r.status_code == 503][0]
    assert rejected.headers.get("Retry-After") == "1"
    assert app.state.concurrency_limiter.in_flight == 0


def test_config_rate_limits_requires_aal2_and_allows_cors_put() -> None:
    app = create_app(settings=_make_settings(), store=InMemoryGatewayStore())
    client = TestClient(app)

    assert client.get("/config/rate-limits").status_code == 401
    assert (
        client.put(
            "/config/rate-limits",
            json={"enabled": True, "global_rpm": 100, "per_user_rpm": 50, "max_concurrent": 20},
        ).status_code
        == 401
    )

    aal1 = _make_jwt(aal="aal1")
    assert (
        client.get(
            "/config/rate-limits",
            headers={"Authorization": f"Bearer {aal1}"},
        ).status_code
        == 403
    )
    assert (
        client.put(
            "/config/rate-limits",
            headers={"Authorization": f"Bearer {aal1}"},
            json={"enabled": True, "global_rpm": 100, "per_user_rpm": 50, "max_concurrent": 20},
        ).status_code
        == 403
    )

    cors_resp = client.options(
        "/config/rate-limits",
        headers={
            "Origin": "http://localhost:8000",
            "Access-Control-Request-Method": "PUT",
        },
    )
    assert cors_resp.status_code == 200
    assert "PUT" in cors_resp.headers.get("access-control-allow-methods", "")


def test_config_rate_limits_persists_and_updates_live_enforcement() -> None:
    store = InMemoryGatewayStore()
    raw_key = "gw_cfg_test_key_1234567890"
    store.create_api_key(user_id="u1", name="k1", key_prefix=raw_key[:10], key_hash=hash_token(raw_key))

    app = create_app(
        settings=_make_settings(
            rate_limits_enabled=True,
            global_rate_limit_per_min=120,
            per_user_rate_limit_per_min=60,
            max_concurrent_requests=50,
        ),
        model_factory=_fake_model_factory(),
        store=store,
    )
    client = TestClient(app)
    aal2 = _make_jwt(user_id="admin-1", aal="aal2")

    initial = client.get("/config/rate-limits", headers={"Authorization": f"Bearer {aal2}"})
    assert initial.status_code == 200
    assert initial.json()["global_rpm"] == 120
    assert initial.json()["per_user_rpm"] == 60
    assert initial.json()["max_concurrent"] == 50
    assert initial.json()["enabled"] is True

    updated = client.put(
        "/config/rate-limits",
        headers={"Authorization": f"Bearer {aal2}"},
        json={
            "enabled": True,
            "global_rpm": 10,
            "per_user_rpm": 1,
            "max_concurrent": 5,
        },
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["global_rpm"] == 10
    assert body["per_user_rpm"] == 1
    assert body["max_concurrent"] == 5
    assert body["updated_at"] is not None
    assert app.state.concurrency_limiter.limit == 5

    # Live enforcement uses updated per_user_rpm=1 immediately
    r1 = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {raw_key}"},
        json={"messages": [{"role": "user", "content": "one"}]},
    )
    assert r1.status_code == 200
    r2 = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {raw_key}"},
        json={"messages": [{"role": "user", "content": "two"}]},
    )
    assert r2.status_code == 429

    # New app instance backed by same store loads persisted config on startup
    app2 = create_app(settings=_make_settings(), store=store)
    client2 = TestClient(app2)
    persisted = client2.get("/config/rate-limits", headers={"Authorization": f"Bearer {aal2}"})
    assert persisted.status_code == 200
    assert persisted.json()["per_user_rpm"] == 1
    assert persisted.json()["global_rpm"] == 10
    assert app2.state.concurrency_limiter.limit == 5


def test_supabase_store_get_rate_limit_config_graceful_fallback_on_missing_table() -> None:
    store = SupabaseGatewayStore(_make_settings())

    class _MissingTableQuery:
        def select(self, *_args: Any, **_kwargs: Any) -> "_MissingTableQuery":
            return self

        def eq(self, *_args: Any, **_kwargs: Any) -> "_MissingTableQuery":
            return self

        def limit(self, *_args: Any, **_kwargs: Any) -> "_MissingTableQuery":
            return self

        def execute(self) -> Any:
            raise RuntimeError("Could not find the table 'public.gateway_rate_limits' in the schema cache")

    fake_client = MagicMock()
    fake_client.table.return_value = _MissingTableQuery()
    store._client = fake_client

    assert store.get_rate_limit_config() is None


def test_aggregate_timeseries_buckets_logs_into_5min_windows() -> None:
    from gateway.main import _aggregate_timeseries

    now = datetime(2026, 12, 11, 12, 33, 0, tzinfo=timezone.utc)
    logs = [
        {"created_at": "2026-12-11T12:31:15+00:00", "status_code": 200, "total_tokens": 40},
        {"created_at": "2026-12-11T12:30:05Z", "status_code": 429, "total_tokens": 0},
        {"created_at": "2026-12-11T12:22:00+00:00", "status_code": 502, "total_tokens": 10},
        # Outside 60-minute window -> ignored
        {"created_at": "2026-12-11T11:00:00+00:00", "status_code": 200, "total_tokens": 999},
    ]

    buckets = _aggregate_timeseries(logs, now=now)
    assert len(buckets) == 12
    assert buckets[-1]["label"] == "12:30"
    assert buckets[-1]["requests"] == 2
    assert buckets[-1]["errors"] == 1
    assert buckets[-1]["rate_limited"] == 1
    assert buckets[-1]["tokens"] == 40

    b_1220 = [b for b in buckets if b["label"] == "12:20"][0]
    assert b_1220["requests"] == 1
    assert b_1220["errors"] == 1
    assert b_1220["rate_limited"] == 0
    assert b_1220["tokens"] == 10
    assert sum(b["tokens"] for b in buckets) == 50



def test_dashboard_html_includes_rate_limit_config_sheet() -> None:
    app = create_app(settings=_make_settings(), store=InMemoryGatewayStore())
    client = TestClient(app)

    resp = client.get("/dashboard")
    assert resp.status_code == 200
    html = resp.text
    for hook in (
        'id="open-config-sheet-btn"',
        'id="rate-limit-sheet"',
        'id="rl-enabled"',
        'id="rl-global-rpm"',
        'id="rl-per-user-rpm"',
        'id="rl-max-concurrent"',
        "/config/rate-limits",
        "styles.css?v=17",
    ):
        assert hook in html
    assert "inner" + "HTML" not in html


@pytest.mark.anyio
async def test_hundred_apps_concurrent_burst_under_global_and_per_user_limits() -> None:
    store = InMemoryGatewayStore()
    u1_keys: list[str] = []
    u2_keys: list[str] = []
    for i in range(50):
        k1 = f"gw_u1_app_{i:02d}_secret_token_1234"
        k2 = f"gw_u2_app_{i:02d}_secret_token_1234"
        store.create_api_key(user_id="u1", name=f"u1-app-{i}", key_prefix=k1[:10], key_hash=hash_token(k1))
        store.create_api_key(user_id="u2", name=f"u2-app-{i}", key_prefix=k2[:10], key_hash=hash_token(k2))
        u1_keys.append(k1)
        u2_keys.append(k2)

    app = create_app(
        settings=_make_settings(
            global_rate_limit_per_min=50,
            per_user_rate_limit_per_min=30,
            max_concurrent_requests=25,
        ),
        model_factory=_fake_model_factory(delay_seconds=0.01),
        store=store,
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        async def _call(token: str, idx: int) -> tuple[str, httpx.Response]:
            resp = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {token}"},
                json={"messages": [{"role": "user", "content": f"ping {idx}"}]},
            )
            return ("u1" if token.startswith("gw_u1_") else "u2", resp)

        tasks = [_call(k, i) for i, k in enumerate(u1_keys + u2_keys)]
        results = await asyncio.gather(*tasks)

    assert len(results) == 100
    status_codes = [r.status_code for _, r in results]
    assert all(code in (200, 429, 503) for code in status_codes)

    u1_ok = sum(1 for u, r in results if u == "u1" and r.status_code == 200)
    u2_ok = sum(1 for u, r in results if u == "u2" and r.status_code == 200)
    assert u1_ok <= 30
    assert u2_ok <= 30
    assert (u1_ok + u2_ok) <= 50

    rate_limited = [r for _, r in results if r.status_code == 429]
    assert len(rate_limited) >= 1
    for resp in rate_limited:
        assert "Retry-After" in resp.headers
        assert "X-RateLimit-Limit" in resp.headers


def test_live_rate_limit_toggle_off_allows_burst_and_re_enable_enforces() -> None:
    store = InMemoryGatewayStore()
    api_key = "gw_toggle_test_key_123456"
    store.create_api_key(user_id="user-1", name="toggle-app", key_prefix=api_key[:10], key_hash=hash_token(api_key))

    app = create_app(
        settings=_make_settings(
            rate_limits_enabled=True,
            per_user_rate_limit_per_min=1,
            global_rate_limit_per_min=10,
        ),
        model_factory=_fake_model_factory(),
        store=store,
    )
    client = TestClient(app)
    aal2 = _make_jwt(user_id="user-1", aal="aal2")

    # Exhaust limit of 1
    assert client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"messages": [{"role": "user", "content": "1"}]},
    ).status_code == 200
    assert client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"messages": [{"role": "user", "content": "2"}]},
    ).status_code == 429

    # Disable rate limits live via PUT /config/rate-limits
    put_off = client.put(
        "/config/rate-limits",
        headers={"Authorization": f"Bearer {aal2}"},
        json={
            "enabled": False,
            "global_rpm": 10,
            "per_user_rpm": 1,
            "max_concurrent": 50,
        },
    )
    assert put_off.status_code == 200
    assert put_off.json()["enabled"] is False

    # Now completions succeed immediately
    assert client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"messages": [{"role": "user", "content": "3"}]},
    ).status_code == 200

    # Re-enable with limit 1 -> enforced again immediately
    put_on = client.put(
        "/config/rate-limits",
        headers={"Authorization": f"Bearer {aal2}"},
        json={
            "enabled": True,
            "global_rpm": 10,
            "per_user_rpm": 1,
            "max_concurrent": 50,
        },
    )
    assert put_on.status_code == 200
    assert client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"messages": [{"role": "user", "content": "4"}]},
    ).status_code == 429


def test_snapshot_timeseries_reflects_live_completions_and_rate_limit_utilization() -> None:
    store = InMemoryGatewayStore()
    api_key = "gw_snap_live_key_123456"
    store.create_api_key(user_id="user-1", name="snap-app", key_prefix=api_key[:10], key_hash=hash_token(api_key))

    app = create_app(
        settings=_make_settings(per_user_rate_limit_per_min=5, global_rate_limit_per_min=10),
        model_factory=_fake_model_factory(),
        store=store,
    )
    client = TestClient(app)

    for i in range(2):
        r = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"messages": [{"role": "user", "content": f"hi {i}"}]},
        )
        assert r.status_code == 200

    aal2 = _make_jwt(user_id="user-1", aal="aal2")
    snap = client.get("/snapshot/data", headers={"Authorization": f"Bearer {aal2}"})
    assert snap.status_code == 200
    body = snap.json()
    assert body["rate_limits"]["global_used"] == 2
    assert body["rate_limits"]["user_used"] == 2
    assert sum(b["requests"] for b in body["timeseries"]) == 2
    assert sum(b["tokens"] for b in body["timeseries"]) == 16
