"""LangChain chat model factory and message/usage converters for supported providers."""

from __future__ import annotations

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from langchain_nvidia_ai_endpoints import ChatNVIDIA
from pydantic import SecretStr

from gateway.schemas import ChatMessage, ProviderName, UsageInfo

SUPPORTED_PROVIDERS: tuple[ProviderName, ...] = ("groq", "gemini", "nvidia")


def build_chat_model(
    provider: ProviderName,
    api_key: SecretStr,
    model: str,
    temperature: float | None = None,
    max_tokens: int | None = None,
    think: bool = False,
) -> BaseChatModel:
    """Instantiate a LangChain chat model for the given provider and credentials.

    Args:
        provider: Target upstream provider identifier (`groq`, `gemini`, or `nvidia`).
        api_key: Secret API key for the selected provider.
        model: Upstream model identifier to invoke.
        temperature: Optional sampling temperature override.
        max_tokens: Optional maximum completion token limit (ignored when
            `think=True` so reasoning does not exhaust the answer budget).
        think: Whether to enable model thinking/reasoning (defaults to `False`).

    Returns:
        Configured LangChain `BaseChatModel` instance.

    Raises:
        ValueError: If `provider` is not one of the supported providers.
    """
    kwargs: dict[str, Any] = {"model": model}
    if temperature is not None:
        kwargs["temperature"] = temperature

    # When think=True, omit max_tokens so thinking does not starve final output.
    effective_max_tokens = None if think else max_tokens

    if provider == "groq":
        if effective_max_tokens is not None:
            kwargs["max_tokens"] = effective_max_tokens
        if not think and "gpt-oss" in model.lower():
            kwargs["reasoning_effort"] = "low"
            kwargs["reasoning_format"] = "hidden"
        return ChatGroq(groq_api_key=api_key, **kwargs)

    if provider == "gemini":
        if effective_max_tokens is not None:
            # Gemini's LangChain wrapper uses `max_output_tokens` rather than `max_tokens`.
            kwargs["max_output_tokens"] = effective_max_tokens
        if "gemini" in model.lower():
            if think:
                kwargs["include_thoughts"] = True
            else:
                kwargs["reasoning_effort"] = "minimal"
        return ChatGoogleGenerativeAI(google_api_key=api_key, **kwargs)

    if provider == "nvidia":
        if effective_max_tokens is not None:
            kwargs["max_completion_tokens"] = effective_max_tokens
        kwargs["model_kwargs"] = {
            "chat_template_kwargs": {"enable_thinking": bool(think)}
        }
        return ChatNVIDIA(nvidia_api_key=api_key.get_secret_value(), **kwargs)

    raise ValueError(f"Unsupported provider: {provider!r}")


def convert_messages(messages: list[ChatMessage]) -> list[BaseMessage]:
    """Convert OpenAI-style `ChatMessage` objects into LangChain messages.

    Args:
        messages: Ordered list of role/content messages from the API request.

    Returns:
        Equivalent list of LangChain `BaseMessage` instances.
    """
    role_map = {
        "system": SystemMessage,
        "user": HumanMessage,
        "assistant": AIMessage,
    }
    converted: list[BaseMessage] = []
    for msg in messages:
        message_cls = role_map[msg.role]
        converted.append(message_cls(content=msg.content))
    return converted


def extract_usage(ai_message: BaseMessage) -> UsageInfo:
    """Extract token usage counts from a LangChain `AIMessage`.

    Checks LangChain's normalized `usage_metadata` first, then falls back to
    provider-specific `response_metadata["token_usage"]`. Missing values default
    to `0`.

    Args:
        ai_message: Response message returned by a LangChain chat model.

    Returns:
        Normalized `UsageInfo` with prompt, completion, and total token counts.
    """
    usage_meta = getattr(ai_message, "usage_metadata", None)
    if isinstance(usage_meta, dict) and usage_meta:
        prompt_tokens = int(usage_meta.get("input_tokens") or 0)
        completion_tokens = int(usage_meta.get("output_tokens") or 0)
        total_tokens = int(
            usage_meta.get("total_tokens") or (prompt_tokens + completion_tokens)
        )
        return UsageInfo(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )

    response_meta = getattr(ai_message, "response_metadata", None)
    if isinstance(response_meta, dict):
        token_usage = response_meta.get("token_usage")
        if isinstance(token_usage, dict):
            prompt_tokens = int(token_usage.get("prompt_tokens") or 0)
            completion_tokens = int(token_usage.get("completion_tokens") or 0)
            total_tokens = int(
                token_usage.get("total_tokens") or (prompt_tokens + completion_tokens)
            )
            return UsageInfo(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
            )

    return UsageInfo()


def extract_metrics(ai_message: BaseMessage) -> dict[str, Any]:
    """Return raw LangChain and provider metadata/metrics as-is.

    Args:
        ai_message: Response message returned by a LangChain chat model.

    Returns:
        Dictionary containing `usage_metadata`, `response_metadata`, and
        `additional_kwargs` when present.
    """
    metrics: dict[str, Any] = {}
    usage_meta = getattr(ai_message, "usage_metadata", None)
    if isinstance(usage_meta, dict) and usage_meta:
        metrics["usage_metadata"] = dict(usage_meta)
    response_meta = getattr(ai_message, "response_metadata", None)
    if isinstance(response_meta, dict) and response_meta:
        metrics["response_metadata"] = dict(response_meta)
    additional = getattr(ai_message, "additional_kwargs", None)
    if isinstance(additional, dict) and additional:
        metrics["additional_kwargs"] = dict(additional)
    return metrics
