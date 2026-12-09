---
quick_id: "261209-vk9"
slug: "out-of-the-box-debugging-logs-and-debug-"
date: "2026-12-09"
status: "complete"
---

# Quick Summary: Out-of-the-Box Debugging, Logs, Error Cache & `/debug` Page

## Implemented
- **`src/gateway/debug.py`:** Thread-safe `DebugLogStore` ring buffer (up to `DEBUG_LOG_BUFFER_SIZE`, default 500 logs and 200 deduplicated `ErrorEvent` records), `DebugLogHandler` attached to the `gateway` logger, `contextvars` `request_id` correlation, and automatic `redact_text` secret redaction on all logs, error messages, and tracebacks.
- **`src/gateway/router.py`:** Added `KeyPoolManager.snapshot_slots()` exposing per-provider key slot index, `active`/`cooldown` status, and `cooldown_remaining_seconds` without exposing raw API keys.
- **`src/gateway/main.py`:** Added HTTP correlation middleware (`X-Request-ID`, duration logging, unhandled exception caching returning `error_id` + `request_id`), `HTTPException` caching for `>= 500` / `429` / `502` / `503`, completion error caching, `GET /debug`, and AAL2-protected endpoints `GET /debug/overview`, `GET /debug/logs`, `GET /debug/errors`, and `POST /debug/clear`.
- **`src/gateway/static/debug.html` & `dashboard.html` & `styles.css`:** Added Developer Debug Console (`/debug`) requiring login + 2FA TOTP (`GatewayUI.requireAuth()` / AAL2 JWT), with 3s auto-refresh, level & search filters, key-pool slot inspector, cached error cards with expandable redacted tracebacks, and live log stream.
- **`src/gateway/config.py` & `.env.example`:** Added `DEBUG_LOG_BUFFER_SIZE=500`.
- **`tests/test_debug.py`:** Added 4 integration tests covering `/debug` HTML, AAL2 auth gating (`401`/`403`/`200`), `X-Request-ID` correlation + secret redaction, and error deduplication/clearing.

## Verification
- `uv run pytest -v`: **37 passed** in 1.92s (0 failures, 0 skipped).
