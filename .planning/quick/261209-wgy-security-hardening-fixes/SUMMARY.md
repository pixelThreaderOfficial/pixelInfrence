---
quick_id: "261209-wgy"
slug: "security-hardening-fixes"
date: "2026-12-09"
status: "complete"
---

# Quick Summary: Security Hardening Fixes

## Fixed
1. **Invite TOCTOU (`src/gateway/main.py`):** `auth_signup` now calls `mark_invite_used(...)` atomically *before* `resolved_auth.sign_up(...)`.
2. **Rate Limiting (`src/gateway/auth.py`, `src/gateway/main.py`):** Added `SlidingWindowRateLimiter` on `/auth/signup`, `/auth/login`, `/auth/forgot-password`, and `/auth/reset-password` returning `429` + `Retry-After`.
3. **Security Headers (`src/gateway/main.py`):** Added `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Content-Security-Policy` to all HTTP responses.
4. **Auth Exception Handling (`src/gateway/auth.py`):** Wrapped `sign_up` and `sign_in_with_password` to return clean `400`/`401` responses instead of raw 500s on Supabase client errors.
5. **Secret Redaction (`src/gateway/config.py`):** `redact_text()` now also scrubs `gw_...` API keys and `Bearer ...` JWTs via regex.
6. **HTML Escaping (`src/gateway/auth.py`):** `ResendEmailSender` escapes URLs and expiry timestamps with `html.escape(..., quote=True)`.
7. **CORS Tightening (`src/gateway/main.py`):** Restricted `CORSMiddleware` `allow_methods` and `allow_headers` to the explicit methods and headers used by the gateway.

## Verification
- `uv run pytest -v`: **52 passed** in 2.43s (including 5 new tests in `tests/test_security.py`).
