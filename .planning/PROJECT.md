# LLM Inference Gateway

## What This Is

A self-hosted, single-container FastAPI LLM inference gateway built with `uv`, LangChain, and LangGraph for personal projects and a small circle of up to 5 trusted friends. It routes non-streaming completion requests across Groq, Google Gemini, and NVIDIA Nemotron using multiple API keys per provider with round-robin balancing, automatic cooldown/fallback on quota or rate-limit errors, global & per-user rate limiting, and full operator consoles (`/dashboard`, `/debug`, `/snapshot`, `/docs`).

## Core Value

Reliable, zero-downtime LLM completions across Groq, Gemini, and NVIDIA Nemotron by automatically rotating API keys and falling back when quotas or rate limits are hit, behind invite-only authentication.

## Current State

- **Shipped Version:** `v1.1` (2026-12-12)
- **Production Domain:** `infrence.pixelthreader.pro`
- **Test Suite:** 85/85 passing (`uv run pytest`)
- **Phases Shipped:** Phases 1–9 (all verified)

## Requirements

### Validated (Shipped in v1.1)

- [x] `uv`-managed Python project with FastAPI, LangChain, and LangGraph (Phase 1)
- [x] Support exactly 3 upstream providers: Groq, Gemini, and NVIDIA Nemotron (Phase 2)
- [x] Multiple API keys per provider configured via `.env`, with round-robin balancing and per-request provider/model selection (Phases 1–2)
- [x] Automatic cooldown and fallback across keys/providers on 429 / quota errors (Phase 2)
- [x] Non-streaming completion endpoint (`POST /v1/chat/completions`) honoring `max_tokens`, `temperature`, `messages`, `provider`/`model` (Phase 2)
- [x] Invite-only user onboarding via Resend + password reset flow on `infrence.pixelthreader.pro` (Phases 3, 6)
- [x] Supabase Auth (JWT + 2FA TOTP AAL2) + Supabase Postgres for hashed API keys, invites, password resets, and usage logs (Phases 3, 6)
- [x] Static Web UI for `/signup`, `/login`, `/reset-password`, `/dashboard`, `/debug`, `/snapshot`, and `/docs` (Phases 4, 6–9)
- [x] Single-container `Dockerfile` + `.env.example` + VPS deployment guide (Phase 5)
- [x] Global & per-user rate limiting shared across all user API keys, concurrent routing hardening, `/dashboard` Config sheet, and `/snapshot` SVG Requests-vs-Time chart (Phase 9)

### Active

*(None — run `/gsd-new-milestone` to define next milestone requirements.)*

### Next Milestone Goals

- Evaluate SSE streaming support (`STRM-01`) if needed for client apps.

### Out of Scope

- Additional LLM providers beyond Groq, Gemini, and NVIDIA Nemotron — explicitly excluded
- Manual HTTP/REST provider clients — LangChain and LangGraph only
- Public open registration — invite-only for owner and up to ~5 friends
- Multi-container orchestration — must run in one Docker container

## Constraints

- **Tech stack**: `uv`, FastAPI, LangChain, LangGraph — explicitly requested by owner
- **Providers**: Groq, Gemini, NVIDIA Nemotron only — explicitly scoped
- **Auth & Email**: Supabase Auth (JWT + 2FA TOTP) + Supabase Postgres + Resend — explicitly requested
- **Deployment**: Single Docker container — must bundle FastAPI + static UI in one `Dockerfile`

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| LangChain + LangGraph for routing & fallback | Models stateful key rotation, cooldowns, and fallback cleanly | ✓ Validated (Phase 2) |
| Round-robin default with per-request provider override | Balances load across keys/providers while allowing targeted calls | ✓ Validated (Phase 2) |
| Non-streaming completions only in v1/v1.1 | Simplifies gateway and respects `max_tokens` directly | ✓ Validated (Phase 2) |
| Supabase Auth (JWT + 2FA TOTP AAL2) + Postgres + Resend | Offloads auth/2FA security while keeping invite-only control | ✓ Validated (Phases 3, 6) |
| Single-container `uv` Dockerfile | Entire app + static UI deployed in one container on VPS | ✓ Validated (Phase 5) |
| Design Booklet pure static UI (zero `innerHTML`, pure SVG) | Fast, secure, dependency-free operator consoles | ✓ Validated (Phases 7–9) |

---
*Last updated: 2026-12-12 after shipping v1.1*
