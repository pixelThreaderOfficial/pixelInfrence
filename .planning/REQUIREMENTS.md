# Requirements: LLM Inference Gateway

**Defined:** 2026-12-09
**Core Value:** Reliable, zero-downtime LLM completions across Groq, Gemini, and NVIDIA Nemotron by automatically rotating API keys and falling back when quotas or rate limits are hit, behind invite-only authentication.

## v1 Requirements

Requirements for initial release. Each maps to roadmap phases.

### Core Project & Configuration

- [x] **CORE-01**: Project is initialized as a `uv`-managed Python project with FastAPI, LangChain, LangGraph, Supabase, and Resend dependencies
- [x] **CORE-02**: Environment configuration loads multiple API keys per provider (`GROQ_API_KEYS`, `GEMINI_API_KEYS`, `NVIDIA_API_KEYS`), Supabase credentials, Resend API key, and admin secret from `.env`
- [x] **CORE-03**: Service exposes a `/health` endpoint reporting service status and active/cooldown key counts per provider

### LLM Routing & Fallback (LangChain / LangGraph)

- [x] **ROUT-01**: LangChain chat models are configured exclusively for Groq, Google Gemini, and NVIDIA Nemotron (no manual provider HTTP clients)
- [x] **ROUT-02**: LangGraph state machine orchestrates round-robin load balancing across providers and keys by default when no provider is specified
- [x] **ROUT-03**: Client can optionally specify a target provider (`groq`, `gemini`, `nvidia`) and/or model per request to override default provider rotation
- [x] **ROUT-04**: When an upstream key returns a 429 / quota / rate-limit error, the graph marks that key in temporary cooldown and automatically retries with the next available key/provider
- [x] **ROUT-05**: Non-streaming completion endpoint (`POST /v1/chat/completions`) accepts `messages`, `max_tokens`, `temperature`, and optional `provider`/`model`, returning a complete JSON response

### Authentication, Invites & API Keys

- [x] **AUTH-01**: Admin endpoint (`POST /admin/invite`) protected by admin secret generates a single-use signup link and emails it to the invited user via Resend
- [x] **AUTH-02**: Supabase Auth manages user signup, login, and JWT session issuance with 2FA TOTP enrollment and verification required
- [x] **AUTH-03**: Authenticated users can create, list, and revoke personal gateway API keys stored as secure hashes in Supabase Postgres
- [x] **AUTH-04**: Completion endpoint (`POST /v1/chat/completions`) authenticates incoming requests via `Authorization: Bearer <user_api_key>` against Supabase Postgres and logs request usage

### Static Web UI (FastAPI)

- [x] **UI-01**: FastAPI serves static HTML/JS pages for invite-based signup (`/signup`) and login with 2FA TOTP (`/login`)
- [x] **UI-02**: FastAPI serves an authenticated dashboard page (`/dashboard`) where users can enroll/verify 2FA TOTP and create/manage their personal API keys

### Containerization & VPS Deployment

- [x] **DEPL-01**: Single-container `Dockerfile` using `uv` packages the entire FastAPI app and static UI into one runnable image
- [x] **DEPL-02**: `.env.example` and README document all required environment variables, Supabase schema/SQL setup, and VPS Docker run instructions

## v1.1 Requirements

Requirements for v1.1 milestone (`infrence.pixelthreader.pro` domain, password reset via Resend, and `/snapshot`).

### Domain & Password Reset

- [x] **DOMN-01**: `.env` / `Settings` supports `APP_DOMAIN` (e.g. `infrence.pixelthreader.pro`) and `ALLOWED_ORIGINS` CORS configuration so APIs and invite/reset URLs resolve cleanly on the production domain
- [x] **PASS-01**: `POST /auth/forgot-password` generates a single-use reset token stored hashed in Supabase Postgres (`password_resets`) and emails `{base_url}/reset-password?token=...` via Resend
- [x] **PASS-02**: `POST /auth/reset-password` validates and atomically consumes the reset token and updates the user's password in Supabase Auth
- [x] **PASS-03**: Static UI includes a "Forgot password?" flow on `/login` and a `/reset-password` page (`reset-password.html`) served by FastAPI

### Snapshot Console

- [x] **SNAP-01**: `GET /snapshot/data` (protected by AAL2 2FA TOTP JWT) returns aggregated usage across all models/providers (requests, tokens, errors) plus recent `usage_logs` history
- [x] **SNAP-02**: `GET /snapshot/data` returns current cache state (key-pool slots + `DebugLogStore` buffer summary) and connected tools/MCPs/integrations
- [x] **SNAP-03**: FastAPI serves `/snapshot` (`snapshot.html`, linked from `/dashboard` and `/debug`) rendering model usage, history, cache, and connected tools/MCPs

## v2 Requirements

Deferred to future release. Tracked but not in current roadmap.

- **STRM-01**: Server-Sent Events (SSE) streaming support (`stream=true`) on `/v1/chat/completions`
- **RATE-01**: Per-user token/request quota limits configurable from the dashboard

## Out of Scope

| Feature | Reason |
|---------|--------|
| Additional LLM providers (OpenAI, Anthropic, etc.) | Explicitly scoped to Groq, Gemini, and NVIDIA Nemotron only |
| Manual HTTP/REST provider clients | Owner requires LangChain and LangGraph only |
| Public open registration | Invite-only for owner and up to ~5 friends |
| Multi-container orchestration | Owner requires the entire app in a single Docker container |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| CORE-01 | Phase 1 | Complete |
| CORE-02 | Phase 1 | Complete |
| CORE-03 | Phase 1 | Complete |
| ROUT-01 | Phase 2 | Complete |
| ROUT-02 | Phase 2 | Complete |
| ROUT-03 | Phase 2 | Complete |
| ROUT-04 | Phase 2 | Complete |
| ROUT-05 | Phase 2 | Complete |
| AUTH-01 | Phase 3 | Complete |
| AUTH-02 | Phase 3 | Complete |
| AUTH-03 | Phase 3 | Complete |
| AUTH-04 | Phase 3 | Complete |
| UI-01 | Phase 4 | Complete |
| UI-02 | Phase 4 | Complete |
| DEPL-01 | Phase 5 | Complete |
| DEPL-02 | Phase 5 | Complete |
| DOMN-01 | Phase 6 | Complete |
| PASS-01 | Phase 6 | Complete |
| PASS-02 | Phase 6 | Complete |
| PASS-03 | Phase 6 | Complete |
| SNAP-01 | Phase 7 | Complete |
| SNAP-02 | Phase 7 | Complete |
| SNAP-03 | Phase 7 | Complete |

**Coverage:**
- v1 requirements: 16 total (16 complete)
- v1.1 requirements: 7 total (7 mapped to Phases 6–7, 0 unmapped) ✓

---
*Requirements defined: 2026-12-09*
*Last updated: 2026-12-09 after initialization*
