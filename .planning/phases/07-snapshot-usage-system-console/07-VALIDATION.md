---
phase: 07
slug: snapshot-usage-system-console
status: draft
nyquist_compliant: true
wave_0_complete: true
created: 2026-12-09
---

# Phase 7 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.x + FastAPI TestClient |
| **Config file** | `pyproject.toml` (`[tool.pytest.ini_options]`) |
| **Quick run command** | `uv run pytest tests/test_snapshot.py -v` |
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
| 07-01-01 | 01 | 1 | SNAP-01, SNAP-02, SNAP-03 | tracer smoke | `uv run python -c "from fastapi.testclient import TestClient; ... c.get('/snapshot') ... c.get('/snapshot/data')"` | ✅ (`src/gateway/store.py`, `src/gateway/main.py`, `src/gateway/static/snapshot.html`) | ⬜ pending |
| 07-01-02 | 01 | 1 | SNAP-03 | static UI & nav check | `uv run python -c "from pathlib import Path; ..."` | ✅ (`snapshot.html`, `dashboard.html`, `debug.html`) | ⬜ pending |
| 07-01-03 | 01 | 1 | SNAP-01, SNAP-02, SNAP-03 | full pytest suite | `uv run pytest -v` | ✅ (`tests/test_snapshot.py` created in task) | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

Existing `tests/` infrastructure + `uv run pytest -v` covers all requirements; `tests/test_snapshot.py` is created in Task 3 of `07-01-PLAN.md` using `InMemoryGatewayStore` and fake `model_factory` matching `tests/test_debug.py` and `tests/test_completions.py`.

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
