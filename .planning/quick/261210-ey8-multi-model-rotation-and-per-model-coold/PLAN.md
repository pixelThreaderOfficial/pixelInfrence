---
quick_id: "261210-ey8"
slug: "multi-model-rotation-and-per-model-coold"
date: "2026-12-10"
status: "in_progress"
---

# Quick Plan: Multi-Model Rotation & Per-(Key, Model) Cooldown

## Goal
Support multiple models per provider (`GROQ_MODELS`, `GEMINI_MODELS`, `NVIDIA_MODELS`) in `.env` / `Settings`, rotate across both API keys and models in `KeyPoolManager` + LangGraph `GatewayRouter`, and cool down `(provider, key_index, model)` individually on 429/quota errors so a single key can switch models seamlessly.

## Tasks
1. Add `groq_models`, `gemini_models`, `nvidia_models` + `provider_models_for()` to `Settings` (`src/gateway/config.py`) and `.env.example`.
2. Update `KeyPoolManager` and `GatewayRouter` (`src/gateway/router.py`) for `(key, model)` round-robin rotation and per-`(provider, key_index, model)` cooldowns while preserving backward compatibility for direct `mark_cooldown(provider, index)` and `select_next()`.
3. Add `tests/test_model_rotation.py` verifying multi-model env parsing, round-robin rotation across models on the same key, per-`(key, model)` 429 cooldown + model fallback on the same key, and explicit `model` override pinning; run `uv run pytest -v`.
