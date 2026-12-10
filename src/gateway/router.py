"""LangGraph routing & cooldown fallback engine with round-robin key pool management."""

from __future__ import annotations

from dataclasses import dataclass
import inspect
import logging
import threading
import time
from typing import Any, Callable, TypedDict
import uuid

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langgraph.graph import END, StateGraph
from pydantic import SecretStr

from gateway.config import Settings, redact_text
from gateway.providers import (
    SUPPORTED_PROVIDERS,
    build_chat_model,
    convert_messages,
    extract_metrics,
    extract_usage,
)
from gateway.schemas import (
    ChatCompletionChoice,
    ChatCompletionMessage,
    ChatCompletionRequest,
    ChatCompletionResponse,
    ProviderName,
)

logger = logging.getLogger("gateway.router")

_RETRYABLE_STATUS_CODES = {429, 502, 503, 504}
_RETRYABLE_MARKERS = (
    "429",
    "rate limit",
    "rate_limit",
    "ratelimit",
    "too many requests",
    "toomanyrequests",
    "quota",
    "resourceexhausted",
    "resource exhausted",
    "insufficient_quota",
)


class AllKeysExhaustedError(Exception):
    """Raised when no eligible active API keys remain for a completion request."""


class UpstreamProviderError(Exception):
    """Raised when an upstream provider fails with a non-retryable error."""


def is_retryable_provider_error(exc: Exception) -> bool:
    """Determine whether an upstream exception warrants key cooldown and retry.

    Args:
        exc: Exception raised by a LangChain chat model invocation.

    Returns:
        `True` for HTTP 429/502/503/504 status codes or quota/rate-limit error
        messages; `False` for permanent client/validation errors.
    """
    for attr in ("status_code", "code"):
        val = getattr(exc, attr, None)
        if isinstance(val, int) and val in _RETRYABLE_STATUS_CODES:
            return True

    response = getattr(exc, "response", None)
    if response is not None:
        status = getattr(response, "status_code", None)
        if isinstance(status, int) and status in _RETRYABLE_STATUS_CODES:
            return True

    exc_name = type(exc).__name__.lower()
    message = str(exc).lower()
    combined = f"{exc_name} {message}"
    return any(marker in combined for marker in _RETRYABLE_MARKERS)


@dataclass
class KeySlot:
    """Single API key entry with cooldown expiration timestamp."""

    provider: ProviderName
    index: int
    secret: SecretStr
    cooldown_until: float = 0.0


class KeyPoolManager:
    """Thread-safe round-robin API key pool with per-key cooldown tracking."""

    def __init__(
        self,
        settings: Settings,
        clock: Callable[[], float] = time.monotonic,
        on_change: Callable[[dict[str, dict[str, int]]], None] | None = None,
    ) -> None:
        self._settings = settings
        self._clock = clock
        self._cooldown_seconds = settings.key_cooldown_seconds
        self._on_change = on_change
        self._lock = threading.Lock()
        self._provider_cursor = 0
        self._key_cursors: dict[str, int] = {p: 0 for p in SUPPORTED_PROVIDERS}
        self._model_cursors: dict[str, int] = {p: 0 for p in SUPPORTED_PROVIDERS}
        self._model_cooldowns: dict[tuple[str, int, str], float] = {}
        self._slots: dict[str, list[KeySlot]] = {
            provider: [
                KeySlot(provider=provider, index=idx, secret=secret)
                for idx, secret in enumerate(settings.provider_keys_for(provider))
            ]
            for provider in SUPPORTED_PROVIDERS
        }

    def _expire_elapsed_locked(self, now: float) -> bool:
        changed = False
        for slots in self._slots.values():
            for slot in slots:
                if slot.cooldown_until > 0.0 and now >= slot.cooldown_until:
                    slot.cooldown_until = 0.0
                    changed = True
        expired_models = [
            key for key, until in self._model_cooldowns.items() if now >= until
        ]
        for key in expired_models:
            del self._model_cooldowns[key]
            changed = True
        return changed

    def _is_pair_active_locked(self, slot: KeySlot, model: str, now: float) -> bool:
        if slot.cooldown_until > now:
            return False
        return self._model_cooldowns.get((slot.provider, slot.index, model), 0.0) <= now

    def _is_slot_in_cooldown_locked(self, slot: KeySlot, now: float) -> bool:
        if slot.cooldown_until > now:
            return True
        models = self._settings.provider_models_for(slot.provider)
        return bool(models) and all(
            self._model_cooldowns.get((slot.provider, slot.index, m), 0.0) > now
            for m in models
        )

    def _counts_locked(self, now: float) -> dict[str, dict[str, int]]:
        counts: dict[str, dict[str, int]] = {}
        for provider in SUPPORTED_PROVIDERS:
            slots = self._slots[provider]
            cooldown = sum(
                1 for slot in slots if self._is_slot_in_cooldown_locked(slot, now)
            )
            active = len(slots) - cooldown
            counts[provider] = {"active": active, "cooldown": cooldown}
        return counts

    def _pick_route_for_provider_locked(
        self,
        provider: ProviderName,
        now: float,
        requested_model: str | None,
        excluded: set[tuple[Any, ...]],
    ) -> tuple[KeySlot, str] | None:
        slots = self._slots[provider]
        if not slots:
            return None
        models = (
            [requested_model]
            if requested_model
            else self._settings.provider_models_for(provider)
        )
        total_keys = len(slots)
        total_models = len(models)
        start_key = self._key_cursors[provider] % total_keys
        start_model = self._model_cursors[provider] % total_models

        # Advance across (key, model) pairs so both keys and models rotate evenly.
        for step in range(total_keys * total_models):
            k_idx = (start_key + step) % total_keys
            m_idx = (start_model + step) % total_models
            slot = slots[k_idx]
            model = models[m_idx]
            if (provider, slot.index) in excluded or (
                provider,
                slot.index,
                model,
            ) in excluded:
                continue
            if self._is_pair_active_locked(slot, model, now):
                self._key_cursors[provider] = (k_idx + 1) % total_keys
                if not requested_model:
                    self._model_cursors[provider] = (m_idx + 1) % total_models
                return slot, model
        return None

    def select_route(
        self,
        pinned_provider: ProviderName | None = None,
        requested_model: str | None = None,
        excluded: set[tuple[Any, ...]] | None = None,
    ) -> tuple[KeySlot, str] | None:
        """Select the next eligible `(KeySlot, model)` pair using round-robin balancing.

        Args:
            pinned_provider: Optional provider name to restrict selection to.
            requested_model: Optional explicit model override requested by caller.
            excluded: Set of `(provider, key_index)` or `(provider, key_index, model)`
                tuples already attempted in the current request.

        Returns:
            A `(KeySlot, model)` tuple if an eligible pair is active, else `None`.
        """
        excluded_set: set[tuple[Any, ...]] = excluded or set()
        with self._lock:
            now = self._clock()
            expired_changed = self._expire_elapsed_locked(now)
            if expired_changed and self._on_change is not None:
                self._on_change(self._counts_locked(now))

            if pinned_provider is not None:
                return self._pick_route_for_provider_locked(
                    pinned_provider, now, requested_model, excluded_set
                )

            num_providers = len(SUPPORTED_PROVIDERS)
            start_provider = self._provider_cursor % num_providers
            for offset in range(num_providers):
                p_idx = (start_provider + offset) % num_providers
                provider = SUPPORTED_PROVIDERS[p_idx]
                picked = self._pick_route_for_provider_locked(
                    provider, now, requested_model, excluded_set
                )
                if picked is not None:
                    self._provider_cursor = (p_idx + 1) % num_providers
                    return picked
            return None

    def select_next(
        self,
        pinned_provider: ProviderName | None = None,
        excluded: set[tuple[Any, ...]] | None = None,
    ) -> KeySlot | None:
        """Select the next eligible active `KeySlot` using round-robin balancing.

        Args:
            pinned_provider: Optional provider name to restrict selection to.
            excluded: Set of `(provider, key_index)` pairs already attempted in
                the current request.

        Returns:
            An active `KeySlot` if one is available, or `None` when all eligible
            keys are in cooldown or unconfigured.
        """
        picked = self.select_route(pinned_provider=pinned_provider, excluded=excluded)
        return picked[0] if picked is not None else None

    def mark_cooldown(
        self,
        provider: ProviderName,
        key_index: int,
        model: str | None = None,
    ) -> None:
        """Place a key or `(key, model)` pair into temporary cooldown.

        Args:
            provider: Upstream provider identifier.
            key_index: Zero-based index of the key slot.
            model: Optional model name; when provided, only `(provider, key_index, model)`
                is cooled down so the same key can continue serving other models.
        """
        with self._lock:
            now = self._clock()
            self._expire_elapsed_locked(now)
            slots = self._slots.get(provider, [])
            if 0 <= key_index < len(slots):
                if model:
                    self._model_cooldowns[(provider, key_index, model)] = (
                        now + self._cooldown_seconds
                    )
                else:
                    slots[key_index].cooldown_until = now + self._cooldown_seconds
            if self._on_change is not None:
                self._on_change(self._counts_locked(now))

    def has_active_cooldowns(self) -> bool:
        """Return True if any slot or `(slot, model)` pair currently has a cooldown."""
        with self._lock:
            return bool(self._model_cooldowns) or any(
                slot.cooldown_until > 0.0
                for slots in self._slots.values()
                for slot in slots
            )

    def get_health_counts(self) -> dict[str, dict[str, int]]:
        """Expire elapsed cooldowns and return active/cooldown counts per provider."""
        with self._lock:
            now = self._clock()
            self._expire_elapsed_locked(now)
            return self._counts_locked(now)

    def snapshot_slots(self) -> dict[str, list[dict[str, Any]]]:
        """Return safe per-provider slot diagnostics without exposing raw secrets.

        Returns:
            Mapping from provider name to a list of slot status dictionaries
            (`index`, `status`, `cooldown_remaining_seconds`).
        """
        with self._lock:
            now = self._clock()
            self._expire_elapsed_locked(now)
            snapshot: dict[str, list[dict[str, Any]]] = {}
            for provider in SUPPORTED_PROVIDERS:
                models = self._settings.provider_models_for(provider)
                snapshot[provider] = [
                    {
                        "index": slot.index,
                        "status": (
                            "cooldown"
                            if self._is_slot_in_cooldown_locked(slot, now)
                            else "active"
                        ),
                        "cooldown_remaining_seconds": round(
                            max(0.0, slot.cooldown_until - now), 1
                        ),
                        "models": {
                            m: (
                                "cooldown"
                                if not self._is_pair_active_locked(slot, m, now)
                                else "active"
                            )
                            for m in models
                        },
                    }
                    for slot in self._slots[provider]
                ]
            return snapshot


class RouterState(TypedDict):
    """State passed through the LangGraph routing/fallback StateGraph."""

    messages: list[BaseMessage]
    pinned_provider: ProviderName | None
    requested_model: str | None
    temperature: float | None
    max_tokens: int | None
    think: bool
    selected_provider: ProviderName | None
    selected_key_index: int | None
    selected_secret: SecretStr | None
    selected_model: str | None
    attempted_keys: list[tuple[str, int, str]]
    exhausted: bool
    ai_message: BaseMessage | None
    error: str | None


class GatewayRouter:
    """LangGraph-powered completion router with round-robin balancing and 429 fallback."""

    def __init__(
        self,
        settings: Settings,
        key_pool: KeyPoolManager,
        model_factory: Callable[..., BaseChatModel] = build_chat_model,
    ) -> None:
        self._settings = settings
        self._key_pool = key_pool
        self._model_factory = model_factory
        sig = inspect.signature(model_factory)
        self._factory_accepts_think = (
            "think" in sig.parameters
            or any(
                p.kind == inspect.Parameter.VAR_KEYWORD
                for p in sig.parameters.values()
            )
        )
        self._graph = self._compile_graph()

    def _compile_graph(self) -> Any:
        graph = StateGraph(RouterState)
        graph.add_node("select_route", self._select_route_node)
        graph.add_node("invoke_model", self._invoke_model_node)
        graph.set_entry_point("select_route")
        graph.add_conditional_edges(
            "select_route",
            self._route_after_select,
            {"invoke": "invoke_model", "end": END},
        )
        graph.add_conditional_edges(
            "invoke_model",
            self._route_after_invoke,
            {"retry": "select_route", "end": END},
        )
        return graph.compile()

    def _select_route_node(self, state: RouterState) -> dict[str, Any]:
        excluded: set[tuple[Any, ...]] = set(state.get("attempted_keys", []))
        pinned = state.get("pinned_provider")
        requested_model = state.get("requested_model")
        picked = self._key_pool.select_route(
            pinned_provider=pinned,
            requested_model=requested_model,
            excluded=excluded,
        )
        if picked is None:
            return {
                "selected_provider": None,
                "selected_key_index": None,
                "selected_secret": None,
                "selected_model": None,
                "exhausted": True,
            }
        slot, model_name = picked
        return {
            "selected_provider": slot.provider,
            "selected_key_index": slot.index,
            "selected_secret": slot.secret,
            "selected_model": model_name,
            "exhausted": False,
        }

    def _route_after_select(self, state: RouterState) -> str:
        return "end" if state.get("exhausted") else "invoke"

    async def _invoke_model_node(self, state: RouterState) -> dict[str, Any]:
        provider = state["selected_provider"]
        key_index = state["selected_key_index"]
        secret = state["selected_secret"]
        model_name = state["selected_model"]
        assert provider is not None and key_index is not None and secret is not None and model_name is not None

        attempted = list(state.get("attempted_keys", []))
        attempted.append((provider, key_index, model_name))

        try:
            factory_kwargs: dict[str, Any] = {
                "provider": provider,
                "api_key": secret,
                "model": model_name,
                "temperature": state.get("temperature"),
                "max_tokens": state.get("max_tokens"),
            }
            if self._factory_accepts_think:
                factory_kwargs["think"] = bool(state.get("think", False))
            llm = self._model_factory(**factory_kwargs)
            ai_message = await llm.ainvoke(state["messages"])
            return {
                "ai_message": ai_message,
                "attempted_keys": attempted,
                "error": None,
            }
        except Exception as exc:
            redacted_msg = redact_text(str(exc), self._settings)
            if is_retryable_provider_error(exc):
                self._key_pool.mark_cooldown(provider, key_index, model=model_name)
                logger.warning(
                    "Provider %s key[%d] model=%s hit retryable error (%s); placed in cooldown",
                    provider,
                    key_index,
                    model_name,
                    redacted_msg,
                )
                return {
                    "attempted_keys": attempted,
                    "ai_message": None,
                    "error": None,
                }
            logger.error(
                "Provider %s key[%d] failed with non-retryable error: %s",
                provider,
                key_index,
                redacted_msg,
            )
            return {
                "attempted_keys": attempted,
                "ai_message": None,
                "error": redacted_msg,
            }

    def _route_after_invoke(self, state: RouterState) -> str:
        if state.get("ai_message") is not None or state.get("error") is not None:
            return "end"
        return "retry"

    async def complete(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        """Execute a non-streaming chat completion request via the LangGraph router.

        Args:
            request: Validated OpenAI-compatible completion request.

        Returns:
            Completed `ChatCompletionResponse` including provider, model, and
            token usage metadata.

        Raises:
            UpstreamProviderError: If the upstream provider fails with a
                non-retryable error.
            AllKeysExhaustedError: If all eligible API keys are in cooldown or
                unconfigured.
        """
        initial_state: RouterState = {
            "messages": convert_messages(request.messages),
            "pinned_provider": request.provider,
            "requested_model": request.model,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "think": request.think,
            "selected_provider": None,
            "selected_key_index": None,
            "selected_secret": None,
            "selected_model": None,
            "attempted_keys": [],
            "exhausted": False,
            "ai_message": None,
            "error": None,
        }
        final_state: RouterState = await self._graph.ainvoke(initial_state)

        if final_state.get("error") is not None:
            raise UpstreamProviderError(final_state["error"])

        ai_message = final_state.get("ai_message")
        selected_provider = final_state.get("selected_provider")
        selected_model = final_state.get("selected_model")
        if final_state.get("exhausted") or ai_message is None or selected_provider is None or selected_model is None:
            scope = f"provider '{request.provider}'" if request.provider else "all configured providers"
            raise AllKeysExhaustedError(
                f"No active API keys available for {scope}. Please retry after cooldown."
            )

        raw_content = ai_message.content
        if isinstance(raw_content, str):
            content = raw_content
        elif isinstance(raw_content, list):
            parts = [
                str(block["text"])
                for block in raw_content
                if isinstance(block, dict) and block.get("type") == "text" and "text" in block
            ]
            content = "\n".join(parts) if parts else str(raw_content)
        else:
            content = str(raw_content)
        usage = extract_usage(ai_message)
        metrics = extract_metrics(ai_message)
        return ChatCompletionResponse(
            id=f"chatcmpl-{uuid.uuid4().hex[:24]}",
            created=int(time.time()),
            model=selected_model,
            provider=selected_provider,
            choices=[
                ChatCompletionChoice(
                    index=0,
                    message=ChatCompletionMessage(content=content),
                    finish_reason="stop",
                )
            ],
            usage=usage,
            metrics=metrics,
        )
