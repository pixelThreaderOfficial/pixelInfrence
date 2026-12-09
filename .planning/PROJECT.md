# LLM Inference Gateway

## What This Is

A self-hosted, single-container FastAPI LLM inference gateway built with `uv`, LangChain, and LangGraph for personal projects and a small circle of up to 5 trusted friends. It routes non-streaming completion requests across Groq, Google Gemini, and NVIDIA Nemotron using multiple API keys per provider with round-robin balancing and automatic cooldown/fallback on quota or rate-limit errors.

## Core Value

Reliable, zero-downtime LLM completions across Groq, Gemini, and NVIDIA Nemotron by automatically rotating API keys and falling back when quotas or rate limits are hit, behind invite-only authentication.

## Requirements

### Validated

(None yet — ship to validate)

### Active

- [ ] `uv`-managed Python project with FastAPI, LangChain, and LangGraph (no manual provider HTTP glue)
- [ ] Support exactly 3 upstream providers: Groq, Gemini, and NVIDIA Nemotron
- [ ] Multiple API keys per provider configured via `.env`, with round-robin balancing by default and per-request provider selection
- [ ] Automatic cooldown and fallback across keys/providers when quota or rate-limit (429) errors occur
- [ ] Non-streaming completion endpoint respecting request parameters (`max_tokens`, `temperature`, `messages`, optional `provider`/`model`)
- [ ] Invite-only user onboarding: backend-generated signup links emailed via Resend (`RESEND_API_KEY`)
- [ ] Supabase Auth (JWT) with 2FA TOTP enabled, plus Supabase Postgres for storing hashed API keys, invites, and usage logs
- [ ] Static HTML/JS pages served by FastAPI for signup, login (with 2FA TOTP), and API key management
- [ ] Single-container `Dockerfile` + `.env.example` for VPS deployment

### Out of Scope

- Streaming (SSE) responses — deferred; non-streaming complete responses only for v1
- Additional LLM providers beyond Groq, Gemini, and NVIDIA Nemotron — explicitly excluded
- Public open registration — invite-only for owner and up to ~5 friends
- Multi-container orchestration (e.g., separate proxy/worker containers) — must run in one Docker container

## Context

- Deployed on a personal VPS in a single Docker container.
- Primary user is the owner for personal projects, with occasional access for up to 5 friends.
- All LLM interactions must go through LangChain and LangGraph (no hand-rolled provider REST clients).

## Constraints

- **Tech stack**: `uv`, FastAPI, LangChain, LangGraph — explicitly requested by owner
- **Providers**: Groq, Gemini, NVIDIA Nemotron only — explicitly scoped
- **Auth & Email**: Supabase Auth (JWT + 2FA TOTP) + Supabase Postgres + Resend — explicitly requested
- **Deployment**: Single Docker container — must bundle FastAPI + static UI in one `Dockerfile`

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| LangChain + LangGraph for routing & fallback | Requested by owner; models stateful key rotation, cooldowns, and fallback cleanly | — Pending |
| Round-robin default with per-request provider override | Balances load across keys/providers while allowing targeted provider calls | — Pending |
| Non-streaming completions only in v1 | Simplifies initial gateway and respects `max_tokens` directly | — Pending |
| Supabase Auth (JWT + 2FA TOTP) + Postgres + Resend invites | Offloads auth/2FA security while keeping invite-only control for <=5 users | — Pending |
| Single-container Dockerfile | Owner wants the entire app deployed in one Docker container on VPS | — Pending |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition** (via `/gsd-transition`):
1. Requirements invalidated? → Move to Out of Scope with reason
2. Requirements validated? → Move to Validated with phase reference
3. New requirements emerged? → Add to Active
4. Decisions to log? → Add to Key Decisions
5. "What This Is" still accurate? → Update if drifted

**After each milestone** (via `/gsd-complete-milestone`):
1. Full review of all sections
2. Core Value check — still the right priority?
3. Audit Out of Scope — reasons still valid?
4. Update Context with current state

---
*Last updated: 2026-12-09 after initialization*
