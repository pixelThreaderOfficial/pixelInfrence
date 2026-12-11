---
phase: 09-rate-limits-concurrent-routing-analytics
verified: 2026-12-11T07:07:00Z
status: passed
score: 8/8 must-haves verified
covered_files:
  - .env.example
  - .planning/phases/09-rate-limits-concurrent-routing-analytics/09-01-PLAN.md
  - .planning/phases/09-rate-limits-concurrent-routing-analytics/09-01-SUMMARY.md
  - .planning/phases/09-rate-limits-concurrent-routing-analytics/09-02-PLAN.md
  - .planning/phases/09-rate-limits-concurrent-routing-analytics/09-02-SUMMARY.md
  - src/gateway/auth.py
  - src/gateway/config.py
  - src/gateway/main.py
  - src/gateway/schemas.py
  - src/gateway/static/dashboard.html
  - src/gateway/static/debug.html
  - src/gateway/static/docs.html
  - src/gateway/static/login.html
  - src/gateway/static/reset-password.html
  - src/gateway/static/signup.html
  - src/gateway/static/snapshot.html
  - src/gateway/static/styles.css
  - src/gateway/store.py
  - supabase/schema.sql
  - tests/test_rate_limits.py
  - tests/test_snapshot.py
covered_digest: "v4:sha256:c6844d0e71027d7f0a887c53af8a5b501505e9c96457be95975917569cc5d3a3"
behavior_unverified: 0
overrides_applied: 0
---

# Phase 9: Global & Per-User Rate Limits, Concurrent Routing & Snapshot Time-Series Verification Report

**Phase Goal:** Add global and per-user rate limiting (shared across all 100s of API keys per user), harden concurrent request routing in the single Docker container, add a `/dashboard` Config slide-over sheet to configure rate limits, and render a Requests-vs-Time graph on `/snapshot`.
**Verified:** 2026-12-11T07:07:00Z
**Status:** passed
**Re-verification:** No — initial verification

## Goal Achievement

### Observable Truths

| # | Truth | Status | Evidence |
| --- | --- | --- | --- |
| 1 | `POST /v1/chat/completions` enforces a per-user req/min limit aggregated by `user_id` across all of a user's API keys and a global req/min limit across all users/keys. | ✓ VERIFIED | `SlidingWindowRateLimiter.check_many` (`src/gateway/auth.py:711-776`) atomically checks `("user:{user_id}", per_user_rpm)` and `("global", global_rpm)` in `src/gateway/main.py:1243-1249`; verified by `test_sliding_window_check_many_is_atomic_and_returns_metadata` and `test_per_user_rate_limit_aggregates_across_multiple_keys_and_global_limit`. |
| 2 | `POST /v1/chat/completions` enforces bounded async concurrency (`max_concurrent_requests`) inside the single container, returning HTTP 503 with `Retry-After` when saturated. | ✓ VERIFIED | `AsyncConcurrencyLimiter` (`src/gateway/main.py:100-135`) caps in-flight requests at `src/gateway/main.py:1288-1294` and releases in `finally` (`src/gateway/main.py:1385`); store calls (`touch_api_key_last_used`, `log_usage`) are wrapped in `asyncio.to_thread` (`src/gateway/main.py:1261,1298,1361`); verified by `test_concurrency_limiter_caps_in_flight_requests_and_returns_503`. |
| 3 | Rate-limited responses return HTTP 429 with `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`, and `Retry-After` headers; allowed responses include `X-RateLimit-Limit`, `X-RateLimit-Remaining`, and `X-RateLimit-Reset`. | ✓ VERIFIED | `src/gateway/main.py:1277-1286` (429 headers) and `src/gateway/main.py:1378-1381` (200 headers); verified in `tests/test_rate_limits.py`. |
| 4 | `GET /config/rate-limits` and `PUT /config/rate-limits` require AAL2 JWT, persist settings to `GatewayStore` (with graceful fallback if `gateway_rate_limits` table is missing in Supabase), and update live enforcement immediately. | ✓ VERIFIED | `src/gateway/main.py:799-844`, `CORSMiddleware` `allow_methods` includes `"PUT"` (`src/gateway/main.py:490`), `GatewayStore` methods in `src/gateway/store.py:251-297,380-426,592-618`, `public.gateway_rate_limits` in `supabase/schema.sql:121-139`, defaults in `src/gateway/config.py:180-183` & `.env.example:16-19`; verified by `tests/test_rate_limits.py`. |
| 5 | `GET /snapshot/data` returns bucketed `timeseries` (`requests`, `errors`, `rate_limited`, `tokens`) and live `rate_limits` utilization summary. | ✓ VERIFIED | `_aggregate_timeseries` (`src/gateway/main.py:224-279`) and `_build_snapshot_payload` (`src/gateway/main.py:754-791`); verified by `test_aggregate_timeseries_buckets_logs_into_5min_windows` and `test_snapshot_data_includes_timeseries_and_rate_limits_utilization`. |
| 6 | Visiting `/dashboard` shows a `Config` button that opens a slide-over Sheet (with Esc and backdrop close, light & dark theme support, zero `innerHTML`) to view and save Global RPM, Per-User RPM, Max Concurrent Requests, and Enabled toggle via `GET/PUT /config/rate-limits` with `GatewayUI.toast` feedback. | ✓ VERIFIED | `src/gateway/static/dashboard.html:53,175-225,538-619`, `src/gateway/static/styles.css:1911-2099`, zero `innerHTML`, `GatewayUI.toast(...)` feedback; verified by `test_dashboard_html_includes_rate_limit_config_sheet`. |
| 7 | Visiting `/snapshot` displays live Rate Limit Utilization cards and an interactive, CSP-safe pure SVG Requests vs Time chart rendered from `/snapshot/data` `timeseries` with colored-token hover tooltips. | ✓ VERIFIED | `src/gateway/static/snapshot.html:94-134,206,300-471,804` (`#rl-global-stat`, `#rl-user-stat`, `#rl-concurrent-stat`, `#requests-chart-svg`, `createElementNS`, `data-tooltip`, `GatewayUI.initTooltips()`), `src/gateway/static/styles.css:2138-2195`, zero `innerHTML`, zero external CDN scripts; verified by `test_snapshot_html_includes_requests_chart_and_rate_limit_cards`. |
| 8 | All static pages reference the cache-busted `styles.css?v=17`. | ✓ VERIFIED | Verified across all 7 HTML files in `src/gateway/static/` (`dashboard.html`, `debug.html`, `docs.html`, `login.html`, `reset-password.html`, `signup.html`, `snapshot.html`). |

**Score:** 8/8 truths verified

### Required Artifacts

| Artifact | Expected | Status | Details |
| --- | --- | --- | --- |
| `src/gateway/auth.py` | `RateLimitResult`, `SlidingWindowRateLimiter.check_many`, `peek`, stale pruning | ✓ VERIFIED | Exists, substantive, wired to `src/gateway/main.py` |
| `src/gateway/store.py` | `get_rate_limit_config` and `upsert_rate_limit_config` | ✓ VERIFIED | Implemented across `GatewayStore`, `SupabaseGatewayStore` (all backends), and `InMemoryGatewayStore` |
| `src/gateway/main.py` | `AsyncConcurrencyLimiter`, rate-limit & concurrency middleware, `/config/rate-limits`, `/snapshot/data` | ✓ VERIFIED | Exists, substantive, wired |
| `supabase/schema.sql` | `public.gateway_rate_limits` table with RLS and `service_role` policy | ✓ VERIFIED | Lines 121-139 |
| `src/gateway/static/styles.css` | Slide-over Config Sheet & SVG chart styles (`[data-theme="light"]` & dark) | ✓ VERIFIED | Lines 1911-2195 |
| `src/gateway/static/dashboard.html` | `#open-config-sheet-btn`, `#rate-limit-sheet`, DOM-safe JS | ✓ VERIFIED | Zero `innerHTML`, Esc/backdrop close, `GatewayUI.toast` |
| `src/gateway/static/snapshot.html` | Rate-limit utilization cards and pure SVG `#requests-chart-svg` | ✓ VERIFIED | Zero `innerHTML`, zero CDN scripts, `GatewayUI.initTooltips()` |
| `tests/test_rate_limits.py` | Unit and integration tests for rate limits, concurrency, config, UI hooks | ✓ VERIFIED | 9 tests passing |
| `tests/test_snapshot.py` | Snapshot timeseries, rate_limits utilization, and SVG chart UI hook tests | ✓ VERIFIED | 7 tests passing |

### Key Link Verification

| From | To | Via | Status | Details |
| --- | --- | --- | --- | --- |
| `src/gateway/main.py` | `src/gateway/auth.py` | `SlidingWindowRateLimiter.check_many` and `peek` | ✓ WIRED | Imported and invoked in `/v1/chat/completions` and `_build_snapshot_payload` |
| `src/gateway/main.py` | `src/gateway/store.py` | `get_rate_limit_config`, `upsert_rate_limit_config`, `asyncio.to_thread(log_usage/touch_api_key_last_used)` | ✓ WIRED | Startup load, `PUT /config/rate-limits`, and non-blocking completion logging |
| `src/gateway/store.py` | `supabase/schema.sql` | `gateway_rate_limits` table queries with missing-table fallback | ✓ WIRED | Queries `gateway_rate_limits` and catches exceptions returning `None` |
| `src/gateway/static/dashboard.html` | `/config/rate-limits` | `GatewayUI.apiFetch` GET and PUT | ✓ WIRED | Verified by `verify.key-links` and code inspection |
| `src/gateway/static/snapshot.html` | `/snapshot/data` | `GatewayUI.apiFetch` GET rendering `timeseries` into `#requests-chart-svg` | ✓ WIRED | Verified by `verify.key-links` and code inspection |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
| --- | --- | --- | --- |
| Full pytest test suite | `uv run pytest -v` | `82 passed, 2 warnings in 4.36s` | ✓ PASS |

### Requirements Coverage

| Requirement | Source Plan | Description | Status | Evidence |
| --- | --- | --- | --- | --- |
| RATE-01 | `09-01-PLAN.md` | Per-user req/min limit aggregated across all API keys | ✓ SATISFIED | `SlidingWindowRateLimiter.check_many` + `/v1/chat/completions` |
| RATE-02 | `09-01-PLAN.md` | Global req/min limit across all users & keys with `X-RateLimit-*` / `Retry-After` headers | ✓ SATISFIED | `SlidingWindowRateLimiter.check_many` + 429/200 headers |
| CONC-01 | `09-01-PLAN.md` | Bounded async concurrency (`max_concurrent_requests`) + `asyncio.to_thread` store calls | ✓ SATISFIED | `AsyncConcurrencyLimiter` + `asyncio.to_thread` |
| CONF-01 | `09-01-PLAN.md` | Persistent rate-limit config in `GatewayStore` & AAL2 `GET/PUT /config/rate-limits` | ✓ SATISFIED | `supabase/schema.sql`, `store.py`, `main.py` |
| SNAP-04 | `09-01-PLAN.md`, `09-02-PLAN.md` | `/snapshot/data` timeseries + `/snapshot` pure SVG Requests-vs-Time graph | ✓ SATISFIED | `_aggregate_timeseries`, `#requests-chart-svg`, `#rl-*-stat` |
| UI-03 | `09-02-PLAN.md` | `/dashboard` Config button + slide-over `#rate-limit-sheet` | ✓ SATISFIED | `dashboard.html`, `styles.css?v=17` |

### Anti-Patterns Found

None. Zero `TBD`, `FIXME`, `XXX`, `TODO`, `HACK`, `PLACEHOLDER`, or `innerHTML` occurrences found in Phase 9 modified files.

### Human Verification Required

None — all automated unit, integration, and HTML/UI hook checks passed.

### Gaps Summary

No gaps found.

---

_Verified: 2026-12-11T07:07:00Z_
_Verifier: the agent (gsd-verifier)_
