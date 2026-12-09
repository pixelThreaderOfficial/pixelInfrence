---
phase: 06
slug: custom-domain-password-reset
status: draft
nyquist_compliant: true
wave_0_complete: true
created: 2026-12-09
---

# Phase 6 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.x + FastAPI TestClient |
| **Config file** | `pyproject.toml` (`[tool.pytest.ini_options]`) |
| **Quick run command** | `uv run pytest tests/test_password_reset.py -v` |
| **Full suite command** | `uv run pytest -v` |
| **Estimated runtime** | ~2 seconds |

---

## Sampling Rate

- **After every task commit:** Run the task's `<automated>` verification command
- **After every plan wave:** Run `uv run pytest -v`
- **Before `/gsd-verify-work`:** Full suite must be green
- **Max feedback latency:** 5 seconds

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|-----------|-------------------|-------------|--------|
| 06-01-01 | 01 | 1 | DOMN-01, PASS-01 | tracer smoke | `uv run python -c "from gateway.config import Settings; s = Settings(_env_file=None, app_domain='infrence.pixelthreader.pro'); assert s.resolved_base_url() == 'https://infrence.pixelthreader.pro'"` | ✅ (`src/gateway/config.py`) | ⬜ pending |
| 06-01-02 | 01 | 1 | DOMN-01, PASS-01, PASS-02 | config & schema drift check | `uv run python -c "... Settings.model_fields ... password_resets ..."` | ✅ (`.env.example`, `supabase/schema.sql`) | ⬜ pending |
| 06-01-03 | 01 | 1 | DOMN-01, PASS-01, PASS-02, PASS-03 | full pytest suite | `uv run pytest -v` | ✅ (`tests/test_password_reset.py` created in task) | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

Existing `tests/` infrastructure + `uv run pytest -v` covers all requirements; `tests/test_password_reset.py` is created in Task 3 of `06-01-PLAN.md` using `InMemoryGatewayStore` and fake `AuthService`/`EmailSender` matching `tests/test_auth.py`.

---

## Manual-Only Verifications

All phase behaviors have automated verification.

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 covers all MISSING references
- [x] No watch-mode flags
- [x] Feedback latency < 5s
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** ready
