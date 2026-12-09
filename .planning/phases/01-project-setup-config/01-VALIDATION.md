---
phase: 01
slug: project-setup-config
status: draft
nyquist_compliant: true
wave_0_complete: true
created: 2026-12-09
---

# Phase 1 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest + httpx (`FastAPI TestClient`) |
| **Config file** | `pyproject.toml` (`[tool.pytest.ini_options]`) |
| **Quick run command** | `uv run pytest -v` |
| **Full suite command** | `uv run pytest -v` |
| **Estimated runtime** | ~3 seconds |

---

## Sampling Rate

- **After every task commit:** Run task-specific `<verify>` command (`uv sync --frozen`, `uv run pytest tests/test_config.py -v`, `uv run pytest -v`)
- **After every plan wave:** Run `uv run pytest -v`
- **Before `/gsd-verify-work`:** Full suite must be green
- **Max feedback latency:** 10 seconds

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|-----------|-------------------|-------------|--------|
| 01-01-01 | 01 | 1 | CORE-01, CORE-03 | smoke / e2e | `uv sync --frozen && uv run python -c "from fastapi.testclient import TestClient; from gateway.main import app; r = TestClient(app).get('/health'); assert r.status_code == 200"` | created in task | pending |
| 01-01-02 | 01 | 1 | CORE-02 | unit | `uv run pytest tests/test_config.py -v` | created in task | pending |
| 01-01-03 | 01 | 1 | CORE-03 | integration | `uv run pytest -v` | created in task | pending |

---

## Wave 0 Requirements

Existing `pytest` and `httpx` dev dependencies are installed in Task 1 (`pyproject.toml` + `uv sync`), and test files (`tests/test_config.py`, `tests/test_health.py`) are created inline with their respective TDD tasks.

---

## Manual-Only Verifications

All Phase 1 behaviors (dependency resolution, multi-key `.env` parsing, secret redaction, and `GET /health` response) have automated verification.

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify commands with `<fails_when>` signals
- [x] Sampling continuity: every task has a runnable check
- [x] No watch-mode flags
- [x] Feedback latency < 10s
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
