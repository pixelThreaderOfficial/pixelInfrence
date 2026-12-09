---
phase: 03
slug: supabase-auth-2fa-totp-resend-invites
status: draft
nyquist_compliant: true
wave_0_complete: true
created: 2026-12-09
---

# Phase 3 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest (with anyio + FastAPI TestClient / httpx ASGITransport) |
| **Config file** | `pyproject.toml` |
| **Quick run command** | `uv run pytest tests/test_auth.py tests/test_keys.py -v` |
| **Full suite command** | `uv run pytest -v` |
| **Estimated runtime** | ~2 seconds |

---

## Sampling Rate

- **After every task commit:** Run task-specific `uv run pytest` command
- **After every plan wave:** Run `uv run pytest -v`
- **Before `/gsd-verify-work`:** Full suite must be green

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------|-------------------|-------------|--------|
| 03-01-01 | 01 | 1 | AUTH-01, AUTH-02, AUTH-03, AUTH-04 | T-03-01..05 | smoke | `uv run python -c "from gateway.main import create_app; from gateway.config import Settings; app = create_app(settings=Settings(_env_file=None)); routes = {r.path for r in app.routes}; assert {'/admin/invite', '/auth/signup', '/auth/login', '/auth/mfa/enroll', '/auth/mfa/challenge', '/auth/mfa/verify', '/keys', '/keys/{key_id}', '/v1/chat/completions'}.issubset(routes)"` | ⬜ pending | ⬜ pending |
| 03-01-02 | 01 | 1 | AUTH-01, AUTH-02 | T-03-01..04 | unit+integration | `uv run pytest tests/test_auth.py -v` | ⬜ pending | ⬜ pending |
| 03-01-03 | 01 | 1 | AUTH-03, AUTH-04 | T-03-02, T-03-05 | unit+integration | `uv run pytest -v` | ⬜ pending | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

Existing `pytest` + `httpx` + `InMemoryGatewayStore` / `PyJWT` infrastructure is already installed in `.venv` (`18 passed` baseline at HEAD). No Wave 0 package installation required.

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Live Supabase Postgres DDL execution | AUTH-01..04 | Requires live Supabase project SQL editor | Run `supabase/schema.sql` in Supabase SQL Editor and verify `invites`, `api_keys`, and `usage_logs` tables + RLS policies exist |
| Live Resend email delivery | AUTH-01 | Requires live `RESEND_API_KEY` & verified sender domain | Call `POST /admin/invite` against deployed/local server with real `.env` and confirm email arrives with `{app_base_url}/signup?token=...` |

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 covers all MISSING references
- [x] No watch-mode flags
- [x] Feedback latency < 15s
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
