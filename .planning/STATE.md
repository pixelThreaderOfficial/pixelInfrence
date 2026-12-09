# Project State: LLM Inference Gateway

**Current Phase:** 1 — Project Setup & Config
**Status:** Initialized — Ready for Phase 1 planning/execution
**Last Updated:** 2026-12-09

## Progress

- [x] Project initialized (`/gsd-new-project` + `/grill-me`)
- [ ] Phase 1: Project Setup & Config
- [ ] Phase 2: LangGraph Router & Fallback Engine
- [ ] Phase 3: Supabase Auth, 2FA TOTP & Resend Invites
- [ ] Phase 4: Static Web UI
- [ ] Phase 5: Single-Container Docker & VPS Docs

## Key Context

- **Stack:** `uv`, FastAPI, LangChain (`langchain-groq`, `langchain-google-genai`, `langchain-nvidia-ai-endpoints`), LangGraph
- **Providers:** Groq, Gemini, NVIDIA Nemotron only
- **Routing:** Round-robin default + per-request provider override + cooldown fallback on 429/quota
- **Auth:** Supabase Auth (JWT + 2FA TOTP) + Supabase Postgres (hashed API keys, invites, usage logs) + Resend invite emails
- **Deployment:** Single Docker container (`Dockerfile` + `.env.example`)
