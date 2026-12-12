# Milestones: LLM Inference Gateway

## v1.1 — Production Domain, Password Reset, `/snapshot`, `/docs` & Rate-Limit Analytics

- **Shipped:** 2026-12-12
- **Closeout:** `verified_closeout` (9/9 phases verified, 47/47 must-haves, 85/85 tests passing)
- **Scope:** Phases 1–9 (10 plans + Quick 261209-vk9)
- **Git Stats:** 90 commits, 97 files changed (+23,169 / -47)
- **Archives:** [v1.1-ROADMAP.md](milestones/v1.1-ROADMAP.md) · [v1.1-REQUIREMENTS.md](milestones/v1.1-REQUIREMENTS.md)

### Key Accomplishments
1. Built the `uv`-managed FastAPI + LangChain + LangGraph gateway routing non-streaming completions across Groq, Google Gemini, and NVIDIA Nemotron with round-robin balancing and automatic cooldown/fallback on 429/quota errors.
2. Implemented invite-only onboarding via Resend, Supabase Auth (JWT + 2FA TOTP AAL2), hashed personal API keys in Supabase Postgres, and Resend-backed password reset on `infrence.pixelthreader.pro`.
3. Shipped the full static Web UI (`/signup`, `/login`, `/reset-password`, `/dashboard`, `/debug`, `/snapshot`, `/docs`) adhering to `.planning/DESIGN-BOOKLET.md` with zero `innerHTML`.
4. Added global and per-user rate limiting (shared across all user API keys), concurrent routing hardening, a `/dashboard` Config slide-over sheet, and a pure-SVG Requests-vs-Time graph on `/snapshot`.
5. Packaged the entire gateway + static UI in a single `uv`-based production `Dockerfile` with `.env.example`, Supabase SQL schema, and VPS deployment docs.
