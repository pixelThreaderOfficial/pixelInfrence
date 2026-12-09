---
phase: 02-langgraph-router-fallback-engine
plan: 01
subsystem: routing
tags: [fastapi, langchain, langgraph, groq, gemini, nvidia, round-robin, cooldown]
requires:
  - phase: 01-project-setup-config
    provides: Settings multi-key loader, redact_text, and GET /health skeleton
provides:
  - LangChain chat model factory for Groq, Gemini, and NVIDIA Nemotron (src/gateway/providers.py)
  - OpenAI-compatible non-streaming chat completion schemas (src/gateway/schemas.py)
  - Thread-safe KeyPoolManager with round-robin balancing and temporary cooldowns (src/gateway/router.py)
  - LangGraph StateGraph routing and 429/quota fallback engine (GatewayRouter)
  - POST /v1/chat/completions endpoint and live /health cooldown synchronization (src/gateway/main.py)
affects: [03-supabase-auth-totp-invites, 04-static-web-ui]
tech-stack:
  added: []
  patterns:
    - LangGraph StateGraph (select_route -> invoke_model -> retry/END) with bounded attempted_keys set
    - Injectable model_factory and monotonic clock for deterministic unit and integration testing
    - Secret redaction via redact_text on all upstream error logs and HTTP error details
key-files:
  created:
    - src/gateway/schemas.py
    - src/gateway/providers.py
    - src/gateway/router.py
    - tests/test_router.py
    - tests/test_completions.py
  modified:
    - src/gateway/config.py
    - src/gateway/main.py
key-decisions:
  - "Bound LangGraph retry loop with attempted_keys (each (provider, key_index) tried at most once per request) to prevent infinite 429 retry loops."
  - "Sync KeyPoolManager cooldown counts into app.state.provider_key_counts on state change and on /health read when cooldowns are active, preserving Phase 1 direct app.state overrides."
  - "Reject stream=true on POST /v1/chat/completions with HTTP 400 in v1."
patterns-established:
  - "Provider isolation: ChatGroq, ChatGoogleGenerativeAI, and ChatNVIDIA instantiated exclusively in src/gateway/providers.py."
  - "Error hygiene: All upstream exceptions passed through redact_text(str(exc), settings) before logging or HTTP responses."
requirements-completed: [ROUT-01, ROUT-02, ROUT-03, ROUT-04, ROUT-05]
status: complete
actuals:
  tokens: 11788
  tasks: 3
  commits: 3
plan_head_before: 1a5f723ecb80b2a34b4e0120a32c369c4132a797
plan_head_after: 4ecd8921a1509dcc6de94c34fe9121987b13aac7
duration: 6m
completed: "2026-12-09"
---

# Phase 2 Plan 01: LangGraph Router & Fallback Engine Summary

**LangChain/LangGraph multi-provider completion router with round-robin key balancing, per-request provider/model overrides, automatic 429 cooldown fallback, and live `/health` key-count synchronization**

## Performance

- **Duration:** ~6m
- **Completed:** 2026-12-09
- **Tasks:** 3
- **Files modified:** 7 (5 created, 2 modified)

## Accomplishments

- Added configurable per-provider default model fields (`groq_default_model`, `gemini_default_model`, `nvidia_default_model`) and `default_model_for()` / `provider_keys_for()` helpers to `Settings` in `src/gateway/config.py`.
- Created OpenAI-compatible Pydantic request/response schemas (`ChatMessage`, `ChatCompletionRequest`, `ChatCompletionChoice`, `UsageInfo`, `ChatCompletionResponse`) in `src/gateway/schemas.py`.
- Implemented `build_chat_model()`, `convert_messages()`, and `extract_usage()` in `src/gateway/providers.py` using exclusively `ChatGroq`, `ChatGoogleGenerativeAI`, and `ChatNVIDIA` with zero manual HTTP clients.
- Built thread-safe `KeyPoolManager` (round-robin provider/key cursors, monotonic-clock cooldown expiration, `on_change` listener) and `GatewayRouter` (`LangGraph` `StateGraph` with `select_route` and `invoke_model` nodes, `is_retryable_provider_error()`, `AllKeysExhaustedError`, and `UpstreamProviderError`) in `src/gateway/router.py`.
- Wired `POST /v1/chat/completions` and live `/health` cooldown sync in `src/gateway/main.py`, returning HTTP 400 on `stream=true`, HTTP 503 with `Retry-After` when exhausted, and redacted HTTP 502 on non-retryable upstream failures.
- Added unit and integration test suites in `tests/test_router.py` and `tests/test_completions.py`; full `uv run pytest -v` suite passes (`18 passed`).

## Task Commits

1. **Task 1: End-to-end non-streaming completion tracer** — `d03853a` (`feat(02-01): add LangChain factory, schemas, and LangGraph completion tracer`)
2. **Task 2: Round-robin, provider/model override, and 429 cooldown tests** — `dfcec68` (`test(02-01): add unit tests for KeyPoolManager rotation, cooldown, and fallback`)
3. **Task 3: FastAPI /v1/chat/completions and live /health cooldown tests** — `4ecd892` (`test(02-01): add FastAPI /v1/chat/completions and live /health cooldown tests`)

## Files Created/Modified

- `src/gateway/config.py` — Default model fields and provider lookup helpers
- `src/gateway/schemas.py` — OpenAI-compatible request/response Pydantic models
- `src/gateway/providers.py` — LangChain chat model factory and message/usage converters
- `src/gateway/router.py` — `KeyPoolManager` and `GatewayRouter` LangGraph engine
- `src/gateway/main.py` — `POST /v1/chat/completions` endpoint and live `/health` sync
- `tests/test_router.py` — 6 unit tests covering rotation, overrides, 429 fallback, cooldown expiry, and exhaustion
- `tests/test_completions.py` — 5 integration tests covering parameter forwarding, live `/health` cooldown sync, 503 `Retry-After`, validation/streaming rejection, and secret redaction

## Deviations from Plan

None - plan executed as written.

## Self-Check: PASSED

- All 7 created/modified files exist on disk.
- All 3 task commits (`d03853a`, `dfcec68`, `4ecd892`) are ancestors of `HEAD`.
- `uv run pytest tests/test_router.py -v` passed (6 passed).
- `uv run pytest -v` passed (18 passed, 0 failed).
