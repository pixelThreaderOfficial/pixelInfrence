---
phase: 05
slug: single-container-docker-vps-docs
status: draft
nyquist_compliant: true
wave_0_complete: true
created: 2026-12-09
---

# Phase 5 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.x + Docker CLI 29.x + curl |
| **Config file** | `pyproject.toml` (`[tool.pytest.ini_options]`) |
| **Quick run command** | `uv run pytest -v` |
| **Full suite command** | `uv run pytest -v` |
| **Estimated runtime** | ~2 seconds (pytest) + ~30 seconds (docker build & smoke) |

---

## Sampling Rate

- **After every task commit:** Run the task's `<automated>` verification command
- **After every plan wave:** Run `uv run pytest -v`
- **Before `/gsd-verify-work`:** Full suite + Docker smoke check must be green
- **Max feedback latency:** 35 seconds

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|-----------|-------------------|-------------|--------|
| 05-01-01 | 01 | 1 | DEPL-01 | container smoke | `docker build -t llm-gateway:test . && CID=$(docker run -d --rm -p 18000:8000 llm-gateway:test) && ...` | ✅ (created in task) | ⬜ pending |
| 05-01-02 | 01 | 1 | DEPL-02 | config drift check | `uv run python -c "... Settings.model_fields ..."` | ✅ (`.env.example`, `README.md`) | ⬜ pending |
| 05-01-03 | 01 | 1 | DEPL-01, DEPL-02 | full pytest suite | `uv run pytest -v` | ✅ (`tests/`) | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

Existing infrastructure covers all phase requirements (`tests/` + `docker` 29.10.1 + `uv`). No Wave 0 test scaffold needed.

---

## Manual-Only Verifications

All phase behaviors have automated verification.

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 covers all MISSING references
- [x] No watch-mode flags
- [x] Feedback latency < 35s
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** ready
