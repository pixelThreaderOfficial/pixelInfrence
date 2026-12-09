# Roadmap: LLM Inference Gateway

**Project:** LLM Inference Gateway
**Core Value:** Reliable, zero-downtime LLM completions across Groq, Gemini, and NVIDIA Nemotron by automatically rotating API keys and falling back when quotas or rate limits are hit, behind invite-only authentication.

## Phases Overview

| # | Phase | Goal | Requirements | Success Criteria |
|---|-------|------|--------------|------------------|
| 1 | Project Setup & Config | Initialize `uv` + FastAPI skeleton, `.env` multi-key config, and `/health` | CORE-01, CORE-02, CORE-03 | 3 |
| 2 | LangGraph Router & Fallback Engine | Build LangChain/LangGraph routing, round-robin balancing, cooldown fallback, and `/v1/chat/completions` | ROUT-01, ROUT-02, ROUT-03, ROUT-04, ROUT-05 | 4 |
| 3 | Supabase Auth, 2FA TOTP & Resend Invites | Implement Resend invite emails, Supabase JWT + 2FA TOTP auth, and Postgres API key management | AUTH-01, AUTH-02, AUTH-03, AUTH-04 | 4 |
| 4 | Static Web UI | Serve FastAPI static HTML/JS pages for invite signup, 2FA login, and API key dashboard | UI-01, UI-02 | 3 |
| 5 | Single-Container Docker & VPS Docs | Package app + static UI in one `uv`-based `Dockerfile` with `.env.example` and VPS guide | DEPL-01, DEPL-02 | 3 |

---

### Phase 1: Project Setup & Config
**Goal:** Initialize the `uv` project, FastAPI application skeleton, multi-key environment configuration, and health check endpoint.
**Requirements:** CORE-01, CORE-02, CORE-03
**Success Criteria:**
1. `uv sync` installs FastAPI, LangChain (`langchain-groq`, `langchain-google-genai`, `langchain-nvidia-ai-endpoints`), LangGraph, Supabase, and Resend cleanly.
2. Settings loader parses comma-separated/indexed multi-key env vars for Groq, Gemini, and NVIDIA Nemotron without exposing secrets in logs.
3. `GET /health` returns 200 OK with per-provider active and cooldown key counts.

### Phase 2: LangGraph Router & Fallback Engine
**Goal:** Implement the stateful LangGraph routing and fallback engine over LangChain chat models and expose the non-streaming completion endpoint.
**Requirements:** ROUT-01, ROUT-02, ROUT-03, ROUT-04, ROUT-05
**Success Criteria:**
1. Default requests round-robin across Groq, Gemini, and NVIDIA Nemotron keys to balance load.
2. Requests specifying `provider` (`groq`, `gemini`, or `nvidia`) and/or `model` route to that target while still rotating across its keys.
3. Simulated or real 429/quota errors place the failing key in temporary cooldown and seamlessly retry on the next available key/provider.
4. `POST /v1/chat/completions` honors `max_tokens`, `temperature`, and `messages`, returning a complete non-streaming JSON response.

### Phase 3: Supabase Auth, 2FA TOTP & Resend Invites
**Goal:** Secure the gateway with invite-only onboarding via Resend, Supabase Auth (JWT + 2FA TOTP), and Supabase Postgres API key persistence & usage logging.
**Requirements:** AUTH-01, AUTH-02, AUTH-03, AUTH-04
**Success Criteria:**
1. `POST /admin/invite` (with admin secret) generates a single-use invite token and sends a signup email via Resend.
2. Users can sign up from the invite link, log in via Supabase Auth JWT, and enroll/verify 2FA TOTP.
3. Authenticated users can create, list, and revoke personal API keys stored hashed in Supabase Postgres.
4. `POST /v1/chat/completions` rejects missing/invalid Bearer keys with 401 and logs valid requests to Supabase Postgres.

### Phase 4: Static Web UI
**Goal:** Build and serve clean static HTML/JS pages from FastAPI for invite signup, 2FA TOTP login, and personal API key management.
**UI hint**: yes
**Requirements:** UI-01, UI-02
**Success Criteria:**
1. Visiting `/signup?token=...` lets an invited friend complete account creation.
2. Visiting `/login` supports Supabase email/password login plus 2FA TOTP challenge/enrollment.
3. Visiting `/dashboard` lets an authenticated user create, copy (shown once), list, and revoke personal gateway API keys.

### Phase 5: Single-Container Docker & VPS Docs
**Goal:** Package the entire FastAPI application and static UI into a single production `Dockerfile` with complete VPS deployment documentation.
**Requirements:** DEPL-01, DEPL-02
**Success Criteria:**
1. `docker build .` produces a single self-contained image using `uv` that starts FastAPI and serves both `/v1/chat/completions` and static UI routes.
2. Container passes `/health` check with environment variables injected via `--env-file .env`.
3. `.env.example`, Supabase SQL schema migration, and `README.md` provide step-by-step VPS setup instructions.

---
*Roadmap created: 2026-12-09*
