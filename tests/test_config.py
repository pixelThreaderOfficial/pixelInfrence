"""Unit tests for multi-key configuration loading and secret redaction."""

import logging
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from gateway.config import Settings, redact_text


def test_comma_separated_provider_keys_parsed_and_deduplicated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GROQ_API_KEYS", " g1 , g2 , g1 , ")
    monkeypatch.setenv("GEMINI_API_KEYS", "m1,m2")
    monkeypatch.setenv("NVIDIA_API_KEYS", "n1")

    settings = Settings(_env_file=None)

    assert [k.get_secret_value() for k in settings.groq_api_keys] == ["g1", "g2"]
    assert [k.get_secret_value() for k in settings.gemini_api_keys] == ["m1", "m2"]
    assert [k.get_secret_value() for k in settings.nvidia_api_keys] == ["n1"]
    assert all(isinstance(k, SecretStr) for k in settings.groq_api_keys)


def test_indexed_provider_keys_merged_without_duplicates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GROQ_API_KEYS", "g1, g2")
    monkeypatch.setenv("GROQ_API_KEY_1", "g2")
    monkeypatch.setenv("GROQ_API_KEY_2", "g3")
    monkeypatch.setenv("GROQ_API_KEY_10", "g10")
    monkeypatch.setenv("GEMINI_API_KEY_1", "m1")
    monkeypatch.setenv("GEMINI_API_KEY_2", "m2")
    monkeypatch.setenv("NVIDIA_API_KEY_1", "n1")

    settings = Settings(_env_file=None)

    assert [k.get_secret_value() for k in settings.groq_api_keys] == [
        "g1",
        "g2",
        "g3",
        "g10",
    ]
    assert [k.get_secret_value() for k in settings.gemini_api_keys] == ["m1", "m2"]
    assert [k.get_secret_value() for k in settings.nvidia_api_keys] == ["n1"]


def test_supabase_resend_admin_and_cooldown_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Default startup without env vars succeeds safely
    defaults = Settings(_env_file=None)
    assert defaults.key_cooldown_seconds == 60
    assert defaults.supabase_url == ""
    assert defaults.app_env == "development"

    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "sb-anon-secret")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "sb-service-secret")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "sb-jwt-secret")
    monkeypatch.setenv("RESEND_API_KEY", "re_secret_123")
    monkeypatch.setenv("RESEND_FROM_EMAIL", "gateway@example.com")
    monkeypatch.setenv("ADMIN_SECRET", "super-admin-secret")
    monkeypatch.setenv("KEY_COOLDOWN_SECONDS", "120")

    configured = Settings(_env_file=None)
    assert configured.supabase_url == "https://example.supabase.co"
    assert configured.supabase_anon_key.get_secret_value() == "sb-anon-secret"
    assert (
        configured.supabase_service_role_key.get_secret_value()
        == "sb-service-secret"
    )
    assert configured.supabase_jwt_secret.get_secret_value() == "sb-jwt-secret"
    assert configured.resend_api_key.get_secret_value() == "re_secret_123"
    assert configured.resend_from_email == "gateway@example.com"
    assert configured.admin_secret.get_secret_value() == "super-admin-secret"
    assert configured.key_cooldown_seconds == 120

    monkeypatch.setenv("KEY_COOLDOWN_SECONDS", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_indexed_keys_loaded_from_dotenv_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "GROQ_API_KEY_1=gsk_dotenv_1\n"
        "GROQ_API_KEY_2=gsk_dotenv_2\n"
        "GEMINI_API_KEY_1=AIza_dotenv_1\n"
        "NVIDIA_API_KEY_1=nvapi_dotenv_1\n",
        encoding="utf-8",
    )
    settings = Settings(_env_file=env_file)
    assert settings.provider_key_counts() == {"groq": 2, "gemini": 1, "nvidia": 1}
    assert [k.get_secret_value() for k in settings.groq_api_keys] == [
        "gsk_dotenv_1",
        "gsk_dotenv_2",
    ]


def test_secrets_redacted_in_repr_str_summary_and_logs(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secrets = {
        "GROQ_API_KEYS": "gsk_super_secret_groq_1,gsk_super_secret_groq_2",
        "GEMINI_API_KEYS": "AIzaSySecretGeminiKey",
        "NVIDIA_API_KEYS": "nvapi-secret-nvidia-key",
        "SUPABASE_ANON_KEY": "sb-anon-secret-value",
        "SUPABASE_SERVICE_ROLE_KEY": "sb-service-role-secret-value",
        "SUPABASE_JWT_SECRET": "sb-jwt-secret-value",
        "RESEND_API_KEY": "re_resend_secret_value",
        "ADMIN_SECRET": "admin-secret-value",
    }
    for key, value in secrets.items():
        monkeypatch.setenv(key, value)

    settings = Settings(_env_file=None)
    summary = settings.safe_summary()

    assert summary["providers"] == {"groq": 2, "gemini": 1, "nvidia": 1}

    logger = logging.getLogger("gateway.test")
    with caplog.at_level(logging.INFO):
        logger.info("Loaded config: %s", settings.safe_summary())
        logger.info("Settings repr: %r", settings)
        logger.info(
            "Redacted error: %s",
            redact_text("upstream failed with gsk_super_secret_groq_1", settings),
        )

    combined_output = "\n".join(
        [repr(settings), str(settings), str(summary), caplog.text]
    )
    raw_secret_values = [
        "gsk_super_secret_groq_1",
        "gsk_super_secret_groq_2",
        "AIzaSySecretGeminiKey",
        "nvapi-secret-nvidia-key",
        "sb-anon-secret-value",
        "sb-service-role-secret-value",
        "sb-jwt-secret-value",
        "re_resend_secret_value",
        "admin-secret-value",
    ]
    for raw_secret in raw_secret_values:
        assert raw_secret not in combined_output
