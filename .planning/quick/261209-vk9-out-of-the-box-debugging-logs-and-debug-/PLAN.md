---
quick_id: "261209-vk9"
slug: "out-of-the-box-debugging-logs-and-debug-"
date: "2026-12-09"
status: "in_progress"
---

# Quick Plan: Out-of-the-Box Debugging, Logs, Error Cache & `/debug` Page

## Goal
Provide structured request/router logging, an in-memory secret-redacted error cache with deduplicated occurrence counts and `error_id`/`request_id` correlation, and an authenticated `/debug` developer console (requiring Supabase JWT + 2FA TOTP `aal2` verification).

## Tasks
1. Add `log_level` and `debug_log_buffer_size` to `Settings` (`src/gateway/config.py`) and `.env.example`.
2. Create `src/gateway/debug.py` with `DebugLogStore`, `DebugLogHandler`, `request_id` contextvar, secret redaction, and deduplicated `ErrorEvent` caching.
3. Wire request-ID correlation middleware, exception/error caching, and `/debug/overview`, `/debug/logs`, `/debug/errors`, `/debug/clear` (protected by `get_current_user` AAL2) + `GET /debug` into `src/gateway/main.py`, and record fallback/cooldown warnings in `src/gateway/router.py`.
4. Build `src/gateway/static/debug.html` (and link from `dashboard.html`) with live auto-refresh, level/search filters, key-pool slot inspector, cached error stacktrace viewer, and log stream.
5. Add `tests/test_debug.py` covering AAL2 auth gating on `/debug/*`, log buffering, secret redaction, error caching/deduplication, `X-Request-ID` correlation, and `/debug` HTML route; run `uv run pytest -v`.
