---
phase: 06-custom-domain-password-reset
plan: 01
subsystem: auth
tags: [fastapi, cors, domain, password-reset, resend, supabase]
requires:
  - phase: 03-supabase-auth-2fa-totp-resend-invites
    provides: SupabaseAuthService, ResendEmailSender, GatewayStore, token hashing
  - phase: 04-static-web-ui
    provides: login.html, signup.html, GatewayUI, styles.css
provides:
  - APP_DOMAIN and ALLOWED_ORIGINS configuration with resolved_base_url() and resolved_allowed_origins()
  - CORSMiddleware configured from resolved_allowed_origins()
  - POST /auth/forgot-password with non-enumerating 200 response and SHA-256 hashed single-use tokens
  - POST /auth/reset-password with atomic token consumption and Supabase Auth admin password update
  - public.password_resets Supabase Postgres table with RLS
  - Forgot password? UI on /login and /reset-password page
affects: [07-snapshot-console]
tech-stack:
  added: []
  patterns:
    - Single-use SHA-256 hashed reset tokens with atomic .is_("used_at", "null") consumption
    - Non-enumerating forgot-password endpoint returning identical 200 response for unknown emails
key-files:
  created:
    - src/gateway/static/reset-password.html
    - tests/test_password_reset.py
  modified:
    - .env.example
    - src/gateway/config.py
    - supabase/schema.sql
    - src/gateway/schemas.py
    - src/gateway/store.py
    - src/gateway/auth.py
    - src/gateway/main.py
    - src/gateway/static/login.html
key-decisions:
  - "Resolved public URLs via Settings.resolved_base_url() preferring https://{app_domain} when app_base_url is default/empty"
  - "Used Supabase Auth admin API (list_users + update_user_by_id) via service_role client for password reset"
patterns-established:
  - "Strip sensitive ?token= query parameter from browser history via window.history.replaceState on load"
requirements-completed: [DOMN-01, PASS-01, PASS-02, PASS-03]
status: complete
commits: 3
plan_head_before: 1b00433a683a0612043260e3ac6ab80f0d266f3f
plan_head_after: 7f8c5a0a40b22312655b740c50a229ea185a2be3
metrics:
  duration: ~5m
  completed: 2026-12-09
---

# Phase 6 Plan 01: Custom Domain & Password Reset Summary

**Configured `APP_DOMAIN` (`infrence.pixelthreader.pro`) and `ALLOWED_ORIGINS` CORS support, implemented Resend-backed password reset with SHA-256 single-use tokens in `password_resets` and Supabase Auth admin password updates, and added Forgot Password + `/reset-password` static UI pages.**

## Performance

- **Duration:** ~5m
- **Started:** 2026-12-09T17:28:59Z
- **Completed:** 2026-12-09T17:33:59Z
- **Tasks:** 3
- **Files modified:** 10 (2 created, 8 modified)

## Accomplishments

- Added `app_domain`, `allowed_origins`, `reset_ttl_minutes`, `resolved_base_url()`, and `resolved_allowed_origins()` to `Settings` in `src/gateway/config.py`, and aligned `.env.example` 1:1 with `Settings.model_fields`.
- Wired `CORSMiddleware` in `src/gateway/main.py` and updated `/admin/invite` to use `resolved_base_url()`.
- Implemented `POST /auth/forgot-password` and `POST /auth/reset-password` backed by `public.password_resets` (`supabase/schema.sql`), `GatewayStore` (`src/gateway/store.py`), `ResendEmailSender.send_password_reset`, and `SupabaseAuthService.find_user_id_by_email` / `update_user_password` (`src/gateway/auth.py`).
- Added the "Forgot password?" toggle/form to `src/gateway/static/login.html`, created `src/gateway/static/reset-password.html` served at `GET /reset-password`, and added 6 integration/unit tests in `tests/test_password_reset.py`.
- Verified full suite (`uv run pytest -v`): 43 passed in 2.18s.

## Task Commits

1. **Task 1: Wire APP_DOMAIN/CORS config and POST /auth/forgot-password tracer** - `ed9ce95` (feat)
2. **Task 2: Add POST /auth/reset-password, password_resets schema, and .env.example updates** - `c2bb9f4` (feat)
3. **Task 3: Add Forgot Password UI on /login, /reset-password page, and tests/test_password_reset.py** - `7f8c5a0` (feat)

## Files Created/Modified

- `src/gateway/config.py` - Added `app_domain`, `allowed_origins`, `reset_ttl_minutes`, `resolved_base_url()`, `resolved_allowed_origins()`.
- `.env.example` - Added `APP_DOMAIN=infrence.pixelthreader.pro`, `ALLOWED_ORIGINS=https://infrence.pixelthreader.pro`, `RESET_TTL_MINUTES=60`.
- `supabase/schema.sql` - Added `public.password_resets` table, indexes, and `service_role` RLS policy.
- `src/gateway/schemas.py` - Added `ForgotPasswordRequest`, `ForgotPasswordResponse`, `ResetPasswordRequest`, `ResetPasswordResponse`.
- `src/gateway/store.py` - Added `create_password_reset`, `get_password_reset_by_token_hash`, `mark_password_reset_used` to `GatewayStore`, `SupabaseGatewayStore`, and `InMemoryGatewayStore`.
- `src/gateway/auth.py` - Added `ResendEmailSender.send_password_reset`, `SupabaseAuthService._new_admin_client`, `find_user_id_by_email`, and `update_user_password`.
- `src/gateway/main.py` - Added `CORSMiddleware`, updated `/admin/invite`, added `POST /auth/forgot-password`, `POST /auth/reset-password`, and `GET /reset-password`.
- `src/gateway/static/login.html` - Added "Forgot password?" toggle and `#forgot-form` calling `POST /auth/forgot-password`.
- `src/gateway/static/reset-password.html` - Created password reset page reading `?token=`, stripping URL via `history.replaceState`, and calling `POST /auth/reset-password`.
- `tests/test_password_reset.py` - Added tests for `DOMN-01`, `PASS-01`, `PASS-02`, and `PASS-03`.

## Decisions Made

- Used `Settings.resolved_base_url()` to prefer `https://{app_domain}` when `app_base_url` is empty or the local default `http://localhost:8000`, keeping explicit custom `APP_BASE_URL` overrides intact.
- Used `SupabaseAuthService._new_admin_client()` with `service_role` key for `find_user_id_by_email` and `update_user_password`.

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

None.

## Next Phase Readiness

- Phase 6 complete; ready for verification and Phase 7 (`/snapshot` Usage & System Console).

## Self-Check: PASSED
