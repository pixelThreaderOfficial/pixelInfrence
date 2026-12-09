---
phase: 02
slug: langgraph-router-fallback-engine
status: draft
nyquist_compliant: true
wave_0_complete: false
created: 2026-12-09
---

# Phase 2 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest >= 8.3.0 + httpx >= 0.27.0 |
| **Config file** | `pyproject.toml` (`testpaths = ["tests"]`, `pythonpath = ["src"]`) |
| **Quick run command** | `uv run pytest tests/test_router.py -v` |
| **Full suite command** | `uv run pytest -v` |
| **Estimated runtime** | ~1 second (mocked LangChain models, no live upstream calls) |

---

## Sampling Rate

- **After every task commit:** Run task-specific `<verify>` command (`uv run pytest ...`)
- **After every plan wave:** Run `uv run pytest -v`
- **Before `/gsd-verify-work`:** Full suite must be green (`uv run pytest -v` exits 0)

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|-----------|-------------------|-------------|--------|
| 02-01-01 | 01 | 1 | ROUT-01, ROUT-05 | tracer / smoke | `uv run pytest tests/test_health.py tests/test_config.py -v` + inline `TestClient` tracer | partial | ⬜ pending |
| 02-01-02 | 01 | 1 | ROUT-02, ROUT-03, ROUT-04 | unit | `uv run pytest tests/test_router.py -v` | ❌ W0 (created in Task 2) | ⬜ pending |
| 02-01-03 | 01 | 1 | ROUT-04, ROUT-05 | integration | `uv run pytest -v` | ❌ W0 (created in Task 3) | ⬜ pending |

---

## Wave 0 Requirements

- [x] `pyproject.toml` pytest configuration (`testpaths = ["tests"]`, `pythonpath = ["src"]`) — already present from Phase 1
- [ ] `tests/test_router.py` — created in Task 2 (TDD)
- [ ] `tests/test_completions.py` — created in Task 3 (TDD)

---

## Manual-Only Verifications

All Phase 2 requirements (`ROUT-01` through `ROUT-05`) are verified via mocked LangChain chat models and FastAPI `TestClient` / `httpx.AsyncClient` integration tests without requiring live upstream API keys.

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify commands and `<fails_when>` failure signals
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] No watch-mode flags
- [x] `nyquist_compliant: true` set in frontmatter
