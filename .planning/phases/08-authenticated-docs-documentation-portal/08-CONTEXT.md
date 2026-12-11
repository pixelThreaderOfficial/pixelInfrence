# Phase 8: Authenticated `/docs` Documentation Portal — Context

**Gathered:** 2026-12-11
**Source:** User request (`/gsd-plan-phase`)

## User Intent & Requirements

1. **Authenticated `/docs` Route:**
   - Replace FastAPI's default unauthenticated `/docs` (and disable/protect `/redoc` and `/openapi.json` so unauthenticated callers cannot access API docs or schemas).
   - `GET /docs` serves `src/gateway/static/docs.html` which enforces login via `GatewayUI.requireAuth()` (redirecting to `/login` when no `gw_session` is present).
   - `GET /docs/data` is protected by `Depends(get_current_user)` (Supabase JWT + 2FA TOTP `aal2`, returning `401` when unauthenticated) and supplies the documentation payload, live base URL, active provider/model catalog, and endpoint reference so that even the documentation content/schema is gated server-side.

2. **Comprehensive Coverage ("document everything"):**
   - **Overview & Architecture:** Single-container FastAPI + LangGraph router, round-robin key-pool balancing, automatic cooldown/fallback on 429/quota errors, Supabase Auth + Postgres, Resend email.
   - **Authentication & 2FA TOTP:** Invite-only signup (`/admin/invite`, `/auth/signup`), login (`/auth/login`), MFA TOTP enroll/challenge/verify (`/auth/mfa/*`), password reset (`/auth/forgot-password`, `/auth/reset-password`), `aal2` JWT vs personal `gw_...` API keys.
   - **API Key Management:** `/keys` (`GET`, `POST`, `DELETE`) and `/dashboard` usage.
   - **Chat Completions (`POST /v1/chat/completions`):** Full schema, parameters (`messages`, `provider`, `model`, `temperature`, `max_tokens`), response format (`choices`, `usage`, `provider`, `model`, `request_id`, `thinking` if present), error codes (`401`, `422`, `429`, `502`, `503`).
   - **Providers, Models & Routing:** Groq, Google Gemini, NVIDIA Nemotron models, default round-robin, explicit `provider`/`model` targeting, cooldown & fallback mechanics.
   - **Operations & Consoles:** `/health`, `/dashboard`, `/snapshot` (`/snapshot/data`), `/debug` (`/debug/overview`, `/debug/logs`, `/debug/errors`, `/debug/clear`), `/admin/invite`.
   - **Deployment & Environment:** Key `.env` variables, Docker single-container run, CORS & `APP_DOMAIN`.

3. **Rich, Example-Filled Experience with Copyable Code & Fuzzy Search (`/unslop` Craft):**
   - Multi-language tabbed code blocks (`cURL`, `Python (httpx)`, `Python (LangChain)`, `JavaScript (fetch)`) with one-click **Copy** buttons and `"Copied"` confirmation (no exclamation marks).
   - **Fuzzy Search:** Scored fuzzy subsequence + prefix/substring matching in `#docs-search-input` across section titles, summaries, endpoint paths, HTTP methods, parameter names, and error codes (e.g., `chtcmp` → `/v1/chat/completions`, `totp` → MFA endpoints). Includes `/` keycap shortcut to focus, `Esc` to clear, `Enter` to jump to top match, `tabular-nums` result count, and a calm empty state.
   - **Unslop Design Direction:**
     - *Character:* `exact, calm, technical` (graphite neutral ramp, 3 text roles, 1 restrained accent, quiet `6%–10%` hairlines).
     - *Layout & Spacing:* Strict 4px grid; `260px` sticky sidebar (`16px` padding, `32–36px` nav rows) + fluid main content capped at `1440px`; nested radii (`outer - padding`).
     - *Zero Slop:* No emoji, no hue gradients, no glows/colored shadows, no decorative eyebrow tags or uppercase tracked labels, no `transition-all` (named property transitions only), sentence case everywhere, weights `400–500` (`600` max), `tabular-nums` for all numbers/status codes, surface-step hover states (not border-only).
     - *Signature Detail:* Keycap shortcuts (`/`, `Esc`) and quiet status dots for active provider slots.
   - **Modern UI & Page Transitions:**
     - Cross-document MPA View Transitions (`@view-transition { navigation: auto; }`) in `styles.css` for smooth `opacity` + `translateY` transitions when navigating between `/docs`, `/dashboard`, `/debug`, and `/snapshot`.
     - In-page transitions using a single easing curve (`cubic-bezier(0.22, 1, 0.36, 1)`): coordinated initial content fade-and-rise, `IntersectionObserver` scroll-spy highlighting active sidebar items, smooth anchor scrolling, and crisp `opacity` + `translateY(2px)` code-tab cross-fades.
     - Only GPU-composited/named properties (`opacity`, `transform`, `background-color`, `border-color`, `color` — never `transition-all` or layout properties) and full `@media (prefers-reduced-motion: reduce)` support.
   - Navigation links added to/from `/dashboard`, `/debug`, and `/snapshot`.
   - **Security/XSS invariant:** Follow project convention in `snapshot.html` / `app.js` — build DOM safely without unsafe `innerHTML` string interpolation of untrusted data; use `textContent` / `createElement` / `GatewayUI.escapeHtml`.
