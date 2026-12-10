---
quick_id: "261210-ey8"
slug: "multi-model-rotation-and-per-model-coold"
date: "2026-12-10"
status: "complete"
---

# Quick Summary: Multi-Model Rotation & Per-(Key, Model) Cooldown

## Implemented
- **`src/gateway/config.py` & `.env.example`:** Added comma-separated `GROQ_MODELS`, `GEMINI_MODELS`, and `NVIDIA_MODELS` fields on `Settings` with deduplication and `provider_models_for(provider)` (falling back to `*_default_model` when unset).
- **`src/gateway/router.py`:** Updated `KeyPoolManager` and `GatewayRouter` to round-robin across `(key, model)` pairs when `model` is not pinned in the request, and track per-`(provider, key_index, model)` cooldowns (`_model_cooldowns`) so a 429/quota error on one model lets the same API key immediately rotate to another configured model. Kept backward compatibility for `mark_cooldown(provider, index)` and `select_next()`.
- **`tests/test_model_rotation.py`:** Added 4 tests covering `*_MODELS` parsing/deduplication, single-key multi-model round-robin rotation, per-`(key, model)` 429 cooldown + same-key model fallback, and explicit `model` override pinning.

## Verification
- `uv run pytest -v`: **56 passed** in 2.48s (0 failures, 0 skipped).
