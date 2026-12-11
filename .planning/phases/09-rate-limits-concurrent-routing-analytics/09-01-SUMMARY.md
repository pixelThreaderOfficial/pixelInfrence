---
phase: 09-rate-limits-concurrent-routing-analytics
plan: 01
subsystem: api
tags: [rate-limiting, concurrency, fastapi, supabase, analytics, timeseries]
requires:
  - phase: 07-usage-system-snapshot-console
    provides: "/snapshot/data usage_logs aggregation and AAL2 snapshot console"
provides:
  - "Global and per-user (user_id aggregated across API keys) sliding-window rate limiting on /v1/chat/completions"
  - "Bounded AsyncConcurrencyLimiter with HTTP 503 Retry-After saturation handling"
  - "AAL2-protected GET/PUT /config/rate-limits with GatewayStore persistence and missing-table fallback"
  - "Bucketed 5-minute UTC timeseries and live rate_limits utilization in GET /snapshot/data"
affects: [09-02-PLAN]
tech-stack:
  added: []
  patterns:
    - "Atomic multi-key sliding-window check_many with periodic stale-bucket pruning"
    - "asyncio.to_thread offloading for synchronous GatewayStore calls in async completion handler"
    - "Graceful PostgREST missing-table fallback on SupabaseGatewayStore.get_rate_limit_config"
key-files:
  created:
    - tests/test_rate_limits.py
  modified:
    - src/gateway/config.py
    - src/gateway/auth.py
    - src/gateway/schemas.py
    - src/gateway/store.py
    - src/gateway/main.py
    - supabase/schema.sql
    - .env.example
    - tests/test_snapshot.py
decisions:
  - "Track per-bucket window_seconds in SlidingWindowRateLimiter so periodic stale-bucket pruning respects mixed auth (900s) and completion (60s) windows"
  - "Added PUT to CORSMiddleware allow_methods in src/gateway/main.py for /config/rate-limits browser requests"
metrics:
  duration: "4m 12s"
  completed_date: "2026-12-11"
status: complete
actuals:
  tasks: 3
  commits: 3
  plan_head_before: "4ee3cebee48118068a065b87d37f9e6f87bcdcca"
  plan_head_after: "69b078000be2fba642238a3c6a1e4808050aacfb"
---

# Phase 09 Plan 01: Backend Rate Limits, Bounded Concurrency & Snapshot Timeseries Summary

**Atomic per-user/global sliding-window rate limiting, bounded async concurrency, AAL2-protected `/config/rate-limits` persistence, and 5-minute `/snapshot/data` timeseries analytics.**

## Performance

- **Duration:** 4m 12s
- **Started:** 2026-12-11T06:55:39Z
- **Completed:** 2026-12-11T06:59:51Z
- **Tasks:** 3
- **Files modified:** 9

## Accomplishments

- **Task 1 (`bd95116`):** Added `global_rate_limit_per_min`, `per_user_rate_limit_per_min`, `max_concurrent_requests`, and `rate_limits_enabled` to `Settings`; enhanced `SlidingWindowRateLimiter` with `RateLimitResult`, injectable `clock`, atomic `check_many`, `peek`, and periodic stale-bucket pruning; added `AsyncConcurrencyLimiter` and enforced rate/concurrency limits on `/v1/chat/completions` with `X-RateLimit-*` / `Retry-After` headers and `asyncio.to_thread` store offloading.
- **Task 2 (`3cc6d42`):** Added `public.gateway_rate_limits` table + RLS to `supabase/schema.sql`, documented env vars in `.env.example`, added `RateLimitConfigResponse` / `UpdateRateLimitConfigRequest` schemas, implemented `get_rate_limit_config` and `upsert_rate_limit_config` on `GatewayStore` (`InMemoryGatewayStore` and `SupabaseGatewayStore` with missing-table fallback), added `"PUT"` to `CORSMiddleware` `allow_methods`, and exposed AAL2-protected `GET/PUT /config/rate-limits` with startup loading and live updates.
- **Task 3 (`69b0780`):** Added `_aggregate_timeseries` (12 fixed 5-minute UTC buckets across the trailing 60 minutes) and live `rate_limits` utilization summary to `GET /snapshot/data`, with unit and integration tests in `tests/test_rate_limits.py` and `tests/test_snapshot.py`.

## Verification

- `uv run pytest -v`: **80 passed, 2 warnings in 4.90s** (71 existing + 9 new Phase 9 tests).

## Deviations from Plan

- Added `"PUT"` to `CORSMiddleware` `allow_methods` in `src/gateway/main.py` as requested for `/config/rate-limits`.
- Used `asyncio.run(...)` inside sync test function in `tests/test_rate_limits.py` since `pytest-asyncio` is not in the project's dev dependencies.

## Self-Check: PASSED

- All 9 modified/created files exist on disk.
- All 3 task commits (`bd95116`, `3cc6d42`, `69b0780`) are ancestors of `HEAD`.
