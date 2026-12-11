# Phase 9: Global & Per-User Rate Limits, Concurrent Routing & Snapshot Time-Series — Context

## User Requirements
1. **Per-User & Global Rate Limits (Single-Container)**:
   - Scale model: 2–3 trusted users, each creating 100s of API keys (`gw_...`) for 100s of apps/projects.
   - Enforce a **global rate limit** (requests/min across all API keys & users) so the inner round-robin provider pool (at least 100+ req/min capacity) is protected from saturation.
   - Enforce a **per-user rate limit** (requests/min aggregated by `user_id` across all of a user's API keys) so one user's 100 apps cannot starve other users.
   - Enforce **bounded concurrency / backpressure** (`max_concurrent_requests` with async semaphore + clean 429/503 `Retry-After`) so concurrent bursts from 100s of apps stay rock-solid inside a single Docker container (`uvicorn`).
   - Return standard `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`, and `Retry-After` headers.
   - Persist rate-limit config in `GatewayStore` (`InMemoryGatewayStore` + `SupabaseGatewayStore` table in `supabase/schema.sql`) with safe defaults in `Settings` / `.env.example` and graceful fallback if the DB table is not yet migrated.

2. **Dashboard Config Sheet (`/dashboard`)**:
   - Add a **Config** button on `/dashboard` that opens a **slide-over Sheet** (following `.planning/DESIGN-BOOKLET.md`, zero `innerHTML`, light & dark theme, Esc/backdrop close).
   - Allows configuring Global Rate Limit (req/min), Per-User Rate Limit (req/min), Max Concurrent Requests, and enabling/disabling enforcement, backed by AAL2-protected `GET /config/rate-limits` and `PUT /config/rate-limits` endpoints with Sonner toast confirmation.

3. **Requests vs Time Graph (`/snapshot`)**:
   - Add an interactive, CSP-safe pure SVG **Requests vs Time** time-series chart on `/snapshot` (no external CDN scripts).
   - `/snapshot/data` returns bucketed time-series data (requests, errors/429s, tokens per time bucket) plus live rate-limit utilization stats.
   - Hovering data points/bars shows a colored-token custom tooltip with exact time window, request count, and error count.
