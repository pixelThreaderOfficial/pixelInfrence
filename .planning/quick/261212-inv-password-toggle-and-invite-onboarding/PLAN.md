---
quick_id: "261212-inv"
slug: "password-toggle-and-invite-onboarding"
date: "2026-12-12"
status: "complete"
---

# Quick Plan: Password Visibility Toggles, Dashboard UI Invite, and Supabase Invite Onboarding

## Goal
Add show/hide password toggle buttons across all password inputs in the UI, add an authenticated Dashboard UI invite flow (`POST /auth/invite`) that auto-confirms users with the default password `<first_5_chars_before_at>-12345`, and handle Supabase direct invite onboarding (`/login` callback + auto-confirmed default-password onboarding) forcing a mandatory password reset and 2FA TOTP enrollment before dashboard access.

## Tasks
1. **Backend onboarding & invite endpoints (`src/gateway/auth.py`, `src/gateway/schemas.py`, `src/gateway/main.py`):**
   - Add `derive_default_password(email)` (`<first 5 chars before '@'>-12345`).
   - Add `create_invited_user`, `complete_onboarding_password`, `resolve_supabase_session`, and `verify_supabase_invite` to `AuthService` / `SupabaseAuthService`.
   - Track `must_reset_password` in `app_metadata` and JWT claims (`AuthenticatedUser`, `get_current_user`, `LoginResponse`), blocking AAL2 console access until the user completes onboarding password reset.
   - Support auto-confirming pending unconfirmed Supabase-invited users on `/auth/login` when signing in with their derived default password, and support Supabase invite redirect tokens via `POST /auth/supabase/session` and `POST /auth/supabase/callback`.
   - Add `POST /auth/invite` (AAL2 protected) for Dashboard UI invites + `POST /auth/onboarding/password` (`get_current_user_any_aal`).
   - Preserve query parameters on `GET /` redirect to `/login`.
2. **UI password toggles & onboarding flows (`src/gateway/static/`):**
   - Add `.password-field` + eye toggle button styles (`styles.css?v=18`) and `GatewayUI.initPasswordToggles()` (`app.js?v=10`) with accessible `16px` inline SVGs (`stroke-width: 1.5`).
   - Add show/hide toggles to all password inputs in `login.html`, `signup.html`, and `reset-password.html`.
   - Update `login.html` to handle Supabase `#access_token` / `?token_hash` invite callbacks and `must_reset_password: true` (forced new password -> TOTP enrollment/verification -> `/dashboard`).
   - Add the **Invite User** `.card` form to `dashboard.html` calling `POST /auth/invite`.
   - Update asset cache-busting query versions across all static HTML pages.
3. **Tests & Docs (`tests/test_auth.py`, `tests/test_ui.py`, `src/gateway/docs_data.py`, `README.md`):**
   - Add comprehensive tests for default password derivation, UI `/auth/invite`, forced onboarding password reset + AAL2 gating, Supabase invite session/OTP callbacks, pending Supabase invite auto-confirm login, and UI password toggle hooks.
   - Run `uv run pytest -v` and verify all tests pass.
