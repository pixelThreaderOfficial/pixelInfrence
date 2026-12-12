---
quick_id: "261212-inv"
slug: "password-toggle-and-invite-onboarding"
date: "2026-12-12"
status: "complete"
---

# Quick Summary: Password Visibility Toggles, Dashboard UI Invite, and Supabase Invite Onboarding

## Implemented
- **`src/gateway/auth.py`, `src/gateway/schemas.py`, `src/gateway/main.py`:**
  - Added `derive_default_password(email)` producing `<first 5 chars before '@'>-12345`.
  - Added `POST /auth/invite` (AAL2-protected) for Dashboard UI invites: auto-confirms users (`email_confirm=True`), sets the derived default password + `app_metadata.must_reset_password=True`, and emails `/login` onboarding instructions via Resend.
  - Added `POST /auth/onboarding/password` (`get_current_user_any_aal`) to enforce changing from the temporary password, clear `must_reset_password`, and return a fresh session ready for TOTP setup; updated `get_current_user` to block AAL2 console routes while `must_reset_password` is true.
  - Added `POST /auth/supabase/session` and `POST /auth/supabase/callback` to verify Supabase direct invite redirects (`#access_token=...&type=invite` or `?token_hash=...&type=invite`), plus pending-invite auto-confirmation on `/auth/login` when signing in with the derived default password, and preserved query params on `GET /` redirects.
- **Static Web UI (`src/gateway/static/`):**
  - Added accessible show/hide password eye toggle buttons (`styles.css?v=18`, `app.js?v=10` `GatewayUI.initPasswordToggles`) across `login.html`, `signup.html`, and `reset-password.html` with zero `innerHTML`.
  - Added the `/login` forced password-reset onboarding step (`#onboarding-password-section`) and Supabase invite callback handling leading into 2FA TOTP enrollment/verification.
  - Added the **Invite User** `.card` form in `dashboard.html` wired to `POST /auth/invite`.
- **Tests & Docs (`tests/test_auth.py`, `tests/test_ui.py`, `tests/test_rate_limits.py`, `tests/test_snapshot.py`, `src/gateway/docs_data.py`, `README.md`):**
  - Added tests for default password derivation, `POST /auth/invite`, `must_reset_password` gating, `/auth/onboarding/password`, Supabase session/callback endpoints, pending Supabase invite auto-confirm login, and UI password toggle hooks.

## Verification
- `uv run pytest -v`: **89 passed** in 11.52s (0 failures, 0 skipped).
