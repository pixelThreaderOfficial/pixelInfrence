---
phase: 07-snapshot-usage-system-console
plan: 01
subsystem: api, ui, store
tags: [fastapi, snapshot, usage-logs, aal2, mcp, dark-ui, pytest]
requires:
  - phase: 04-debug-console
    provides: DebugLogStore summary/errors buffer and KeyPoolManager.snapshot_slots()
  - phase: 05-usage-logging-and-completions
    provides: usage_logs persistence in GatewayStore
provides:
  - list_usage_logs(limit=200) on GatewayStore, SupabaseGatewayStore, and InMemoryGatewayStore
  - _aggregate_usage and _build_connections_snapshot helpers in src/gateway/main.py
  - AAL2-protected GET /snapshot/data endpoint returning usage, cache, and connections
  - GET /snapshot console page (snapshot.html) with auto-refresh and safe DOM rendering
  - Topbar navigation links to /snapshot in dashboard.html and debug.html
affects: [dashboard, debug-console, usage-monitoring]
tech-stack:
  added: []
  patterns:
    - Safe DOM construction via createElement/textContent/replaceChildren
    - Secret-free system/MCP inspection from Settings, KeyPoolManager, MCP_SERVERS, and .mcp.json
key-files:
  created:
    - src/gateway/static/snapshot.html
    - tests/test_snapshot.py
  modified:
    - src/gateway/store.py
    - src/gateway/main.py
    - src/gateway/static/dashboard.html
    - src/gateway/static/debug.html
    - src/gateway/static/styles.css
decisions:
  - Read MCP server metadata strictly as names and transport/type from MCP_SERVERS env var and .mcp.json, omitting env/command secrets
  - Reuse existing .error-card and .health-grid CSS patterns alongside new .stats-grid/.stat-card classes in styles.css
metrics:
  duration: 3m
  completed: "2026-12-09"
status: complete
commits: 3
plan_head_before: ab753a921c4fa85524fc480ddb5172317e4c0a24
plan_head_after: d9c54b76820bd0b83de9f2c68da72b58fbead00a
---

# Phase 7 Plan 01: /snapshot Usage & System Console Summary

**Built the AAL2-protected `/snapshot` Usage & System Console with per-model usage aggregation, live cache/key-pool diagnostics, and secret-free provider/service/MCP connection status.**

## Performance

- **Duration:** 3m
- **Completed:** 2026-12-09
- **Tasks:** 3
- **Files modified:** 7 (2 created, 5 modified)

## Accomplishments

- Added `list_usage_logs(limit=200)` to `GatewayStore`, `SupabaseGatewayStore`, and `InMemoryGatewayStore` returning newest-first usage records.
- Implemented `_aggregate_usage`, `_collect_mcp_connections`, `_build_connections_snapshot`, `GET /snapshot`, and AAL2-protected `GET /snapshot/data` in `src/gateway/main.py`.
- Built `src/gateway/static/snapshot.html` with `GatewayUI.requireAuth()`, 5s auto-refresh toggle, summary cards, usage-by-model table, connected tools/providers/MCPs cards, cache & key-pool snapshot, and recent usage history using safe DOM APIs (`createElement`, `textContent`, `replaceChildren`).
- Added `/snapshot` navigation links in `dashboard.html` and `debug.html`, plus `.stats-grid` / `.stat-card` styles in `styles.css`.
- Added `tests/test_snapshot.py` covering AAL2 enforcement, usage aggregation & history ordering, cache & connections with zero secret leakage, and HTML/navigation checks (`uv run pytest -v`: 47 passed).

## Task Commits

1. **Task 1: End-to-end /snapshot tracer slice** — `18859df` (`feat(07-01): add /snapshot tracer slice with usage aggregation, cache, and connections`)
2. **Task 2: Complete /snapshot console UI, navigation links, and styles** — `e495054` (`feat(07-01): complete /snapshot UI, navigation links, and stats grid styles`)
3. **Task 3: Add tests/test_snapshot.py and run full pytest suite** — `d9c54b7` (`test(07-01): add tests/test_snapshot.py covering SNAP-01, SNAP-02, SNAP-03`)

## Deviations from Plan

- In `src/gateway/static/snapshot.html`, updated cached error item classes from `.debug-error-item`/`.debug-error-head` to `.error-card`/`.error-card-head` to match the existing rules in `src/gateway/static/styles.css`.

## Self-Check: PASSED

- Verified created/modified files exist on disk (`src/gateway/store.py`, `src/gateway/main.py`, `src/gateway/static/snapshot.html`, `src/gateway/static/dashboard.html`, `src/gateway/static/debug.html`, `src/gateway/static/styles.css`, `tests/test_snapshot.py`).
- Verified commits `18859df`, `e495054`, and `d9c54b7` are ancestors of `HEAD`.
- Verified `uv run pytest -v` passes all 47 tests after the final edit.
