---
quick_id: "261212-usr"
slug: "per-user-usage-logs"
date: "2026-12-12"
status: "complete"
---

# Quick Plan: Per-User Usage Logs & Personal Usage View

## Goal
Scope usage log queries, `/snapshot/data`, `/snapshot/email`, and a new `GET /usage/logs` endpoint strictly to the authenticated user (`user_id`), enrich logs with the user's API key name/prefix, and display per-user usage logs in `/dashboard` and `/snapshot`.

## Tasks
1. **Store & Backend Scoping (`src/gateway/store.py`, `src/gateway/main.py`):**
   - Add `user_id` and `api_key_id` filtering to `GatewayStore.list_usage_logs`, `SupabaseGatewayStore.list_usage_logs`, and `InMemoryGatewayStore.list_usage_logs`.
   - Pass `user_id=user.user_id` in `_build_snapshot_payload(user)` and enrich usage rows with `api_key_name` and `api_key_prefix` from `list_api_keys(user.user_id)`.
   - Add `GET /usage/logs` (AAL2 protected) returning the authenticated user's own `totals`, `by_model`, `logs`, and `api_keys` with optional `api_key_id` and `limit` query filters.
2. **UI Usage Logs (`src/gateway/static/snapshot.html`, `src/gateway/static/dashboard.html`):**
   - Update `/snapshot` to label usage sections as user-scoped, display an `API Key` column in Recent Usage History, and add an API key filter dropdown (`#history-key-filter`).
   - Add a **Your Usage Logs** section in `/dashboard` backed by `GET /usage/logs?limit=10` (borderless `.page-section` per `.planning/DESIGN-BOOKLET.md`, zero `innerHTML`).
3. **Tests & Docs (`tests/test_snapshot.py`, `tests/test_ui.py`, `src/gateway/docs_data.py`):**
   - Add multi-user isolation tests for `/snapshot/data`, `/usage/logs`, and `SupabaseGatewayStore.list_usage_logs`, update `docs_data.py`, and run `uv run pytest -v`.
