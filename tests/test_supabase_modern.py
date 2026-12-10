"""Tests for modern Supabase keys (sb_secret_/sb_publishable_) and JWKS ES256 JWTs."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from cryptography.hazmat.primitives.asymmetric import ec
import jwt

from gateway.auth import decode_supabase_jwt
from gateway.config import Settings, redact_text


def test_modern_supabase_secret_key_only_config() -> None:
    settings = Settings(
        _env_file=None,
        supabase_url="https://example.supabase.co",
        supabase_secret_key="sb_secret_modern_123456",
    )
    assert settings.resolved_supabase_secret_key() == "sb_secret_modern_123456"
    assert settings.resolved_supabase_client_key() == "sb_secret_modern_123456"
    assert redact_text("leak sb_secret_modern_123456", settings) == "leak [REDACTED]"


def test_decode_supabase_jwt_supports_es256_jwks_without_jwt_secret(
    monkeypatch: object,
) -> None:
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_key = private_key.public_key()
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "user-es256-1",
            "email": "modern@example.com",
            "aud": "authenticated",
            "aal": "aal2",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        private_key,
        algorithm="ES256",
        headers={"kid": "kid-1"},
    )

    fake_jwks = SimpleNamespace(
        get_signing_key_from_jwt=lambda _tok: SimpleNamespace(key=public_key)
    )
    monkeypatch.setattr("gateway.auth._get_jwks_client", lambda _url: fake_jwks)  # type: ignore[attr-defined]

    settings = Settings(
        _env_file=None,
        supabase_url="https://example.supabase.co",
        supabase_secret_key="sb_secret_modern_123456",
    )
    user = decode_supabase_jwt(token, settings)
    assert user.user_id == "user-es256-1"
    assert user.email == "modern@example.com"
    assert user.aal == "aal2"
