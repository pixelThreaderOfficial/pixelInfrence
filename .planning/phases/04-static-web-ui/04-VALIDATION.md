---
phase: 04
slug: static-web-ui
status: draft
nyquist_compliant: true
wave_0_complete: true
created: 2026-12-09
---

# Phase 4 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest (with anyio + FastAPI TestClient) |
| **Config file** | `pyproject.toml` |
| **Quick run command** | `uv run pytest tests/test_ui.py -v` |
| **Full suite command** | `uv run pytest -v` |
| **Estimated runtime** | ~2 seconds |

---

## Sampling Rate

- **After every task commit:** Run task-specific `uv run python` / `uv run pytest` command
- **After every plan wave:** Run `uv run pytest -v`
- **Before `/gsd-verify-work`:** Full suite must be green

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------|-------------------|-------------|--------|
| 04-01-01 | 01 | 1 | UI-01 | T-04-01, T-04-02 | tracer+smoke | `uv run python -c "from fastapi.testclient import TestClient; from gateway.main import create_app; from gateway.config import Settings; c = TestClient(create_app(settings=Settings(_env_file=None))); r_root = c.get('/', follow_redirects=False); assert r_root.status_code in (302, 307) and r_root.headers['location'] == '/login'; r_s = c.get('/signup?token=abc'); assert r_s.status_code == 200 and '/auth/signup' in r_s.text; assert c.get('/static/styles.css').status_code == 200; assert c.get('/static/app.js').status_code == 200"` | ⬜ pending | ⬜ pending |
| 04-01-02 | 01 | 1 | UI-01, UI-02 | T-04-01..03 | smoke | `uv run python -c "from fastapi.testclient import TestClient; from gateway.main import create_app; from gateway.config import Settings; c = TestClient(create_app(settings=Settings(_env_file=None))); r_l = c.get('/login'); assert r_l.status_code == 200 and '/auth/login' in r_l.text and '/auth/mfa/verify' in r_l.text; r_d = c.get('/dashboard'); assert r_d.status_code == 200 and '/health' in r_d.text and '/keys' in r_d.text and '/v1/chat/completions' in r_d.text"` | ⬜ pending | ⬜ pending |
| 04-01-03 | 01 | 1 | UI-01, UI-02 | T-04-01..03 | integration | `uv run pytest -v` | ⬜ pending | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

Existing `pytest` + `httpx` + `TestClient` infrastructure is already installed in `.venv` (`28 passed` baseline at HEAD). No Wave 0 package installation required.

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| End-to-end browser login + TOTP QR scan | UI-01, UI-02 | Requires live Supabase Auth project & authenticator app | Start server with `.env`, open `/signup?token=...` from Resend email, sign up, log in at `/login`, scan TOTP QR in authenticator app, verify code, create/copy/revoke API key in `/dashboard` |

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 covers all MISSING references
- [x] No watch-mode flags
- [x] Feedback latency < 15s
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
