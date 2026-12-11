"""Application configuration loader with multi-key parsing and secret redaction."""

from __future__ import annotations

from functools import lru_cache
import os
import re
from typing import Annotated, Any

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import (
    BaseSettings,
    NoDecode,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

_PROVIDER_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("groq", "groq_api_keys", "GROQ_API_KEY_"),
    ("gemini", "gemini_api_keys", "GEMINI_API_KEY_"),
    ("nvidia", "nvidia_api_keys", "NVIDIA_API_KEY_"),
)


def _extract_raw_keys(value: Any) -> list[str]:
    """Normalize a comma-separated string or sequence into raw key strings.

    Args:
        value: Raw environment value (string, sequence, or `None`).

    Returns:
        List of stripped, non-empty key strings.
    """
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, (list, tuple, set)):
        extracted: list[str] = []
        for item in value:
            if isinstance(item, SecretStr):
                raw = item.get_secret_value().strip()
            else:
                raw = str(item).strip()
            if raw:
                extracted.append(raw)
        return extracted
    return []


def _collect_indexed_env_keys(
    prefix: str, extra_env: dict[str, Any] | None = None
) -> list[str]:
    """Collect singular and indexed keys (e.g. `GROQ_API_KEY` and `GROQ_API_KEY_1..N`).

    Reads from `os.environ` and optional `.env` key-value mappings (`extra_env`).

    Args:
        prefix: Environment variable prefix ending with an underscore.
        extra_env: Optional mapping of variables loaded from `.env`.

    Returns:
        Ordered list of non-empty key strings sorted by numeric suffix.
    """
    singular_name = prefix.rstrip("_").lower()
    pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$", re.IGNORECASE)
    matches: list[tuple[int, str]] = []

    merged_sources: list[tuple[str, Any]] = []
    if extra_env:
        merged_sources.extend(extra_env.items())
    merged_sources.extend(os.environ.items())

    for env_name, env_value in merged_sources:
        if env_value is None:
            continue
        cleaned = str(env_value).strip()
        if not cleaned:
            continue
        if env_name.lower() == singular_name:
            matches.append((0, cleaned))
            continue
        match = pattern.match(env_name)
        if match:
            matches.append((int(match.group(1)), cleaned))
    matches.sort(key=lambda pair: pair[0])
    return [val for _, val in matches]


class _IndexedDotEnvKeysSource(PydanticBaseSettingsSource):
    """Settings source that extracts indexed/singular provider keys from `.env`."""

    def __init__(
        self,
        settings_cls: type[BaseSettings],
        dotenv_source: PydanticBaseSettingsSource,
    ) -> None:
        super().__init__(settings_cls)
        self._dotenv_source = dotenv_source

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        env_vars = getattr(self._dotenv_source, "env_vars", None) or {}
        if not env_vars:
            return {}
        out: dict[str, Any] = {}
        for _, field_name, indexed_prefix in _PROVIDER_FIELDS:
            combined = _extract_raw_keys(env_vars.get(field_name))
            combined.extend(_collect_indexed_env_keys(indexed_prefix, extra_env=env_vars))
            if combined:
                out[field_name] = combined
        return out


def _deduplicate_secret_keys(raw_keys: list[str]) -> list[SecretStr]:
    """Trim, deduplicate preserving order, and wrap keys in `SecretStr`.

    Args:
        raw_keys: Unvalidated raw API key strings.

    Returns:
        Ordered list of unique `SecretStr` instances.
    """
    seen: set[str] = set()
    result: list[SecretStr] = []
    for key in raw_keys:
        cleaned = key.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(SecretStr(cleaned))
    return result


class Settings(BaseSettings):
    """Gateway settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    groq_api_keys: Annotated[list[SecretStr], NoDecode] = Field(default_factory=list)
    gemini_api_keys: Annotated[list[SecretStr], NoDecode] = Field(default_factory=list)
    nvidia_api_keys: Annotated[list[SecretStr], NoDecode] = Field(default_factory=list)

    supabase_url: str = ""
    supabase_secret_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    supabase_publishable_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    # Legacy optional fallbacks for older Supabase projects
    supabase_anon_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    supabase_service_role_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    supabase_jwt_secret: SecretStr = Field(default_factory=lambda: SecretStr(""))

    resend_api_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    resend_from_email: str = ""

    admin_secret: SecretStr = Field(default_factory=lambda: SecretStr(""))
    key_cooldown_seconds: int = Field(default=60, ge=1)

    groq_default_model: str = "llama-3.3-70b-versatile"
    gemini_default_model: str = "gemini-2.5-flash"
    nvidia_default_model: str = "nvidia/llama-3.1-nemotron-70b-instruct"

    groq_models: Annotated[list[str], NoDecode] = Field(default_factory=list)
    gemini_models: Annotated[list[str], NoDecode] = Field(default_factory=list)
    nvidia_models: Annotated[list[str], NoDecode] = Field(default_factory=list)

    app_env: str = "development"
    log_level: str = "INFO"
    debug_log_buffer_size: int = Field(default=500, ge=50, le=5000)
    app_base_url: str = "http://localhost:8000"
    app_domain: str = ""
    allowed_origins: str = ""
    invite_ttl_hours: int = Field(default=48, ge=1)
    reset_ttl_minutes: int = Field(default=60, ge=5)

    global_rate_limit_per_min: int = Field(default=120, ge=1)
    per_user_rate_limit_per_min: int = Field(default=60, ge=1)
    max_concurrent_requests: int = Field(default=50, ge=1)
    rate_limits_enabled: bool = True

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Include indexed/singular provider keys parsed from `.env`."""
        return (
            init_settings,
            env_settings,
            _IndexedDotEnvKeysSource(settings_cls, dotenv_settings),
            dotenv_settings,
            file_secret_settings,
        )

    @model_validator(mode="before")
    @classmethod
    def _merge_provider_keys(cls, data: Any) -> Any:
        """Merge comma-separated and indexed provider API keys without duplicates."""
        if not isinstance(data, dict):
            return data

        updated = dict(data)
        for _, field_name, indexed_prefix in _PROVIDER_FIELDS:
            raw_primary = updated.get(field_name)
            combined = _extract_raw_keys(raw_primary)
            combined.extend(_collect_indexed_env_keys(indexed_prefix))
            updated[field_name] = _deduplicate_secret_keys(combined)

        for model_field in ("groq_models", "gemini_models", "nvidia_models"):
            raw_models = _extract_raw_keys(updated.get(model_field))
            seen_models: set[str] = set()
            deduped_models: list[str] = []
            for m in raw_models:
                if m not in seen_models:
                    seen_models.add(m)
                    deduped_models.append(m)
            updated[model_field] = deduped_models
        return updated

    def provider_key_counts(self) -> dict[str, int]:
        """Return configured key counts per provider."""
        return {
            "groq": len(self.groq_api_keys),
            "gemini": len(self.gemini_api_keys),
            "nvidia": len(self.nvidia_api_keys),
        }

    def provider_models_for(self, provider: str) -> list[str]:
        """Return the ordered list of rotatable models for a supported provider.

        Args:
            provider: Provider identifier (`groq`, `gemini`, or `nvidia`).

        Returns:
            Configured `*_models` list if non-empty, otherwise a single-item
            list containing `*_default_model`.

        Raises:
            ValueError: If `provider` is unsupported.
        """
        models_map = {
            "groq": self.groq_models,
            "gemini": self.gemini_models,
            "nvidia": self.nvidia_models,
        }
        defaults_map = {
            "groq": self.groq_default_model,
            "gemini": self.gemini_default_model,
            "nvidia": self.nvidia_default_model,
        }
        if provider not in models_map:
            raise ValueError(f"Unsupported provider: {provider!r}")
        configured = list(models_map[provider])
        return configured if configured else [defaults_map[provider]]

    def default_model_for(self, provider: str) -> str:
        """Return the configured default model name for a supported provider.

        Args:
            provider: Provider identifier (`groq`, `gemini`, or `nvidia`).

        Returns:
            First configured model for `provider` (from `*_models` or `*_default_model`).

        Raises:
            ValueError: If `provider` is unsupported.
        """
        return self.provider_models_for(provider)[0]

    def provider_keys_for(self, provider: str) -> list[SecretStr]:
        """Return a copy of the `SecretStr` API key list for a supported provider.

        Args:
            provider: Provider identifier (`groq`, `gemini`, or `nvidia`).

        Returns:
            List of `SecretStr` keys configured for `provider`.

        Raises:
            ValueError: If `provider` is unsupported.
        """
        mapping = {
            "groq": self.groq_api_keys,
            "gemini": self.gemini_api_keys,
            "nvidia": self.nvidia_api_keys,
        }
        if provider not in mapping:
            raise ValueError(f"Unsupported provider: {provider!r}")
        return list(mapping[provider])

    def resolved_supabase_secret_key(self) -> str:
        """Return modern `SUPABASE_SECRET_KEY` or legacy `SUPABASE_SERVICE_ROLE_KEY`."""
        return (
            self.supabase_secret_key.get_secret_value().strip()
            or self.supabase_service_role_key.get_secret_value().strip()
        )

    def resolved_supabase_client_key(self) -> str:
        """Return `SUPABASE_PUBLISHABLE_KEY`, legacy `SUPABASE_ANON_KEY`, or secret key."""
        return (
            self.supabase_publishable_key.get_secret_value().strip()
            or self.supabase_anon_key.get_secret_value().strip()
            or self.resolved_supabase_secret_key()
        )

    def resolved_base_url(self) -> str:
        """Resolve public base URL from `app_domain` or `app_base_url`.

        Returns:
            Canonical HTTPS/HTTP base URL without a trailing slash.
        """
        domain = re.sub(r"^https?://", "", self.app_domain.strip(), flags=re.IGNORECASE).strip("/")
        base = self.app_base_url.strip().rstrip("/")
        # Prefer https://<APP_DOMAIN> when APP_BASE_URL is still the local dev default.
        if domain and base in {"", "http://localhost:8000"}:
            return f"https://{domain}"
        return base or "http://localhost:8000"

    def resolved_allowed_origins(self) -> list[str]:
        """Return deduplicated CORS allowed origins including resolved_base_url()."""
        origins: list[str] = []
        seen: set[str] = set()
        for part in self.allowed_origins.split(","):
            origin = part.strip().rstrip("/")
            if origin and origin not in seen:
                seen.add(origin)
                origins.append(origin)
        base_url = self.resolved_base_url()
        if base_url not in seen:
            origins.append(base_url)
        return origins

    def safe_summary(self) -> dict[str, Any]:
        """Return non-sensitive configuration summary safe for logs and diagnostics."""
        return {
            "app_env": self.app_env,
            "app_domain": self.app_domain,
            "base_url": self.resolved_base_url(),
            "log_level": self.log_level,
            "key_cooldown_seconds": self.key_cooldown_seconds,
            "providers": self.provider_key_counts(),
            "supabase_configured": bool(self.supabase_url),
            "resend_configured": bool(self.resend_api_key.get_secret_value()),
            "admin_configured": bool(self.admin_secret.get_secret_value()),
        }

    def all_secret_values(self) -> list[str]:
        """Return all non-empty raw secret strings for redaction."""
        secrets: list[str] = []
        for _, field_name, _ in _PROVIDER_FIELDS:
            for item in getattr(self, field_name):
                val = item.get_secret_value()
                if val:
                    secrets.append(val)

        for secret_field in (
            self.supabase_secret_key,
            self.supabase_publishable_key,
            self.supabase_anon_key,
            self.supabase_service_role_key,
            self.supabase_jwt_secret,
            self.resend_api_key,
            self.admin_secret,
        ):
            val = secret_field.get_secret_value()
            if val:
                secrets.append(val)

        # Sort longest-first so partial substrings don't leave fragments behind
        secrets.sort(key=len, reverse=True)
        return secrets

    def __repr__(self) -> str:
        return (
            f"Settings(app_env={self.app_env!r}, "
            f"providers={self.provider_key_counts()}, "
            f"key_cooldown_seconds={self.key_cooldown_seconds})"
        )

    def __str__(self) -> str:
        return self.__repr__()


_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{12,}")
_GW_KEY_RE = re.compile(r"\bgw_[A-Za-z0-9_-]{16,}\b")


def redact_text(text: str, settings: Settings | None = None) -> str:
    """Replace configured raw secrets, Bearer tokens, and `gw_` keys with `[REDACTED]`.

    Args:
        text: Arbitrary log, error, or traceback string.
        settings: Optional `Settings` instance supplying configured raw secrets.

    Returns:
        Sanitized string with sensitive tokens replaced by `[REDACTED]`.
    """
    if not text:
        return text
    redacted = text
    if settings is not None:
        for secret in settings.all_secret_values():
            redacted = redacted.replace(secret, "[REDACTED]")
    redacted = _BEARER_RE.sub("Bearer [REDACTED]", redacted)
    redacted = _GW_KEY_RE.sub("[REDACTED]", redacted)
    return redacted


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
