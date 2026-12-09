---
phase: 03-supabase-auth-2fa-totp-resend-invites
plan: 01
subsystem: auth
tags: [supabase, jwt, totp, mfa, resend, api-keys, usage-logs, fastapi]
requires:
  - phase: 02-langgraph-router-fallback-engine
    provides: GatewayRouter, KeyPoolManager, POST /v1/chat/completions, GET /health
provides:
  - supabase/schema.sql DDL for invites, api_keys, and usage_logs with RLS and indexes
  - GatewayStore protocol, SupabaseGatewayStore, and InMemoryGatewayStore
  - Invite token & API key SHA-256 hashing, constant-time admin check, ResendEmailSender, SupabaseAuthService, and JWT/API key FastAPI dependencies
  - /admin/invite, /auth/signup, /auth/login, /auth/mfa/{enroll,challenge,verify}, /keys, /keys/{key_id}, and authenticated /v1/chat/completions
affects: [04-webui-docker-packaging, 05-integration-testing-docs]
tech-stack:
  added: [PyJWT, supabase, resend]
  patterns: [sha256-token-hashing, ephemeral-supabase-auth-client-mfa, aal2-jwt-dependency, resilient-usage-logging]
key-files:
  created:
    - supabase/schema.sql
    - src/gateway/store.py
    - src/gateway/auth.py
    - tests/test_auth.py
    - tests/test_keys.py
  modified:
    - src/gateway/config.py
    - src/gateway/schemas.py
    - src/gateway/main.py
    - tests/test_completions.py
decisions:
  - Lazy Supabase client initialization in SupabaseGatewayStore and SupabaseAuthService so create_app(Settings(_env_file=None)) succeeds without live credentials
  - Ephemeral per-call Supabase client with set_session() for auth.mfa.{enroll,challenge,verify} to avoid shared mutable session state across concurrent users
  - Resilient try/except around touch_api_key_last_used and log_usage so transient Postgres errors never fail a 200 completion
metrics:
  duration: ~6m
  completed: 2026-12-09
status: complete
actuals:
  tokens: 20671
  tasks: 3
  commits: 3
  plan_head_before: 88859ea280b8adacf1b151bb9b0e4ab19a318f60
  plan_head_after: dda3eb23e8802ca57828f5cd1cc0aa7fd3ce9090
---

# Phase 03 Plan 01: Supabase Auth, 2FA TOTP & Resend Invites Summary

**Invite-only Resend onboarding, Supabase Auth JWT + AAL2 TOTP MFA flow, SHA-256 hashed personal gateway API keys, and authenticated `/v1/chat/completions` with resilient Postgres usage logging.**

## Performance

- **Duration:** ~6 min
- **Completed:** 2026-12-09
- **Tasks:** 3
- **Files modified:** 9 (5 created, 4 modified)

## Accomplishments

- Defined Postgres DDL (`supabase/schema.sql`) for `public.invites`, `public.api_keys`, and `public.usage_logs` with indexes and Row Level Security policies.
- Implemented `GatewayStore` (`SupabaseGatewayStore` + thread-safe `InMemoryGatewayStore`) with atomic single-use invite consumption (`used_at IS NULL`) and active API key lookup (`revoked_at IS NULL`).
- Implemented `src/gateway/auth.py` with SHA-256 token/key hashing, `hmac.compare_digest` admin secret verification, `ResendEmailSender`, `SupabaseAuthService` (with ephemeral per-call clients for MFA), HS256 JWT validation (`get_current_user_any_aal`, `get_current_user` requiring `aal == "aal2"`), and `authenticate_api_key`.
- Wired `/admin/invite`, `/auth/signup`, `/auth/login`, `/auth/mfa/{enroll,challenge,verify}`, `/keys`, `/keys/{key_id}`, and Bearer-authenticated `/v1/chat/completions` with `last_used_at` updates and resilient `usage_logs` persistence.
- Added full mocked unit and integration tests in `tests/test_auth.py` and `tests/test_keys.py`, and updated `tests/test_completions.py` (`28 passed in 1.54s`).

## Task Commits

1. **Task 1: End-to-end auth schema, store, JWT/TOTP/Resend services, and gateway routes** — `92c089b` (feat)
2. **Task 2: Unit and integration tests for AUTH-01 (Admin Invite & Resend) and AUTH-02 (JWT + 2FA TOTP)** — `76cf5dc` (test)
3. **Task 3: API key management tests (AUTH-03) and authenticated completion + usage logging tests (AUTH-04)** — `dda3eb2` (test)

## Deviations from Plan

None - plan executed exactly as written.

## Known Stubs

None.

## Self-Check: PASSED

All 9 created/modified files exist on disk, all 3 task commits are ancestors of `HEAD`, and `uv run pytest -v` passed all 28 tests with 0 failures.
