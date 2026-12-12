---
quick_id: "261212-usr"
slug: "per-user-usage-logs"
date: "2026-12-12"
status: "complete"
---

# Quick Summary: Per-User Usage Logs & Personal Usage View

## Implemented
- **`src/gateway/store.py`:** Added `user_id` and `api_key_id` filtering parameters to `GatewayStore.list_usage_logs`, `SupabaseGatewayStore.list_usage_logs` (applying `.eq("user_id", ...)` and `.eq("api_key_id", ...)`), and `InMemoryGatewayStore.list_usage_logs`.
- **`src/gateway/main.py` & `src/gateway/docs_data.py`:**
  - Scoped `_build_snapshot_payload(user)` (backing `/snapshot/data` and `/snapshot/email`) strictly to `user.user_id`.
  - Added `_enrich_user_usage` to attach `api_key_name` and `api_key_prefix` from `list_api_keys(user.user_id)` and include `api_keys` metadata.
  - Added `GET /usage/logs` (AAL2 protected) returning the signed-in user's own `totals`, `by_model`, `logs`, and `api_keys` with optional `api_key_id` and `limit` filters.
  - Documented `GET /usage/logs` and user-scoped `/snapshot/data` in `docs_data.py`.
- **`src/gateway/static/snapshot.html` & `src/gateway/static/dashboard.html`:**
  - Updated `/snapshot` usage sections to display user-scoped metrics, an `API Key` column in `Your Recent Usage History`, and a `#history-key-filter` dropdown.
  - Added a **Your Usage Logs** section in `/dashboard` showing `Your Requests`, `Your Tokens`, `Your Errors`, an `#usage-key-filter` dropdown, and the user's latest usage rows from `GET /usage/logs?limit=15` (zero `innerHTML`).
- **`tests/test_snapshot.py` & `tests/test_ui.py`:** Added multi-user isolation tests for `/snapshot/data` and `/usage/logs`, `SupabaseGatewayStore.list_usage_logs` filter verification, and dashboard usage UI hook checks.

## Verification
- `uv run pytest -v`: **91 passed** in 11.30s (0 failures, 0 skipped).
