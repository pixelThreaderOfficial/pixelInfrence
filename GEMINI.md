<!-- GSD:project-start source:PROJECT.md -->

## Project

**LLM Inference Gateway**

A self-hosted, single-container FastAPI LLM inference gateway built with `uv`, LangChain, and LangGraph for personal projects and a small circle of up to 5 trusted friends. It routes non-streaming completion requests across Groq, Google Gemini, and NVIDIA Nemotron using multiple API keys per provider with round-robin balancing and automatic cooldown/fallback on quota or rate-limit errors.

**Core Value:** Reliable, zero-downtime LLM completions across Groq, Gemini, and NVIDIA Nemotron by automatically rotating API keys and falling back when quotas or rate limits are hit, behind invite-only authentication.

### Constraints

- **Tech stack**: `uv`, FastAPI, LangChain, LangGraph — explicitly requested by owner
- **Providers**: Groq, Gemini, NVIDIA Nemotron only — explicitly scoped
- **Auth & Email**: Supabase Auth (JWT + 2FA TOTP) + Supabase Postgres + Resend — explicitly requested
- **Deployment**: Single Docker container — must bundle FastAPI + static UI in one `Dockerfile`

<!-- GSD:project-end -->

<!-- GSD:stack-start source:STACK.md -->

## Technology Stack

Technology stack not yet documented. Will populate after codebase mapping or first phase.
<!-- GSD:stack-end -->

<!-- GSD:conventions-start source:CONVENTIONS.md -->

## Conventions

- **UI & Design System:** All UI pages, layouts, components, code blocks, and page transitions MUST follow `.planning/DESIGN-BOOKLET.md` (layered obsidian/zinc surfaces, 4px grid, unified topbar, multi-view `/docs`, DOM-safe syntax highlighting via `GatewayUI.highlightCode`, `@view-transition`, and zero `innerHTML`).
<!-- GSD:conventions-end -->

<!-- GSD:architecture-start source:ARCHITECTURE.md -->

## Architecture

Architecture not yet mapped. Follow existing patterns found in the codebase.
<!-- GSD:architecture-end -->

<!-- GSD:skills-start source:skills/ -->

## Project Skills

No project skills found. Add skills to any of: `.agents/skills/`, `.agents/skills/`, `.cursor/skills/`, `.github/skills/`, or `.codex/skills/` with a `SKILL.md` index file.
<!-- GSD:skills-end -->

<!-- GSD:workflow-start source:GSD defaults -->

## GSD Workflow Enforcement

Before using Edit, Write, or other file-changing tools, start work through a GSD command so planning artifacts and execution context stay in sync.

Use these entry points:
- `/gsd-fast` for a trivial task inline, with no subagents and no PLAN.md
- `/gsd-quick` for small fixes, doc updates, and ad-hoc tasks
- `/gsd-debug` for investigation and bug fixing
- `/gsd-execute-phase` for planned phase work

Do not make direct repo edits outside a GSD workflow unless the user explicitly asks to bypass it.
<!-- GSD:workflow-end -->

<!-- GSD:profile-start -->

## Developer Profile

> Profile not yet configured. Run `/gsd-profile-user` to generate your developer profile.
> This section is managed by `generate-claude-profile` -- do not edit manually.
<!-- GSD:profile-end -->
