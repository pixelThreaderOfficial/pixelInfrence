"""Security hardening tests for rate limiting, headers, TOCTOU, and redaction."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from gateway.auth import ResendEmailSender, hash_token
from gateway.config import Settings, redact_text
from gateway.main import create_app
from gateway.store import InMemoryGatewayStore


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "groq_api_keys": "gsk_test_groq",
        "gemini_api_keys": "AIza_test_gemini",
        "nvidia_api_keys": "nvapi_test_nvidia",
        "supabase_jwt_secret": "test-super-secret-jwt-key-32-bytes!",
        "admin_secret": "admin_secret_123",
        "resend_api_key": "re_test_key",
        "resend_from_email": "gateway@infrence.pixelthreader.pro",
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[arg-type]


def test_security_headers_present_on_responses() -> None:
    app = create_app(settings=_make_settings(), store=InMemoryGatewayStore())
    client = TestClient(app)
    resp = client.get("/login")
    assert resp.status_code == 200
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Referrer-Policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in resp.headers["Content-Security-Policy"]


def test_redact_text_scrubs_gw_keys_and_bearer_tokens() -> None:
    raw = "Auth failed: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig and key gw_abcDEF1234567890xyz"
    cleaned = redact_text(raw)
    assert "eyJhbGciOiJIUzI1NiJ9" not in cleaned
    assert "gw_abcDEF1234567890xyz" not in cleaned
    assert "Bearer [REDACTED]" in cleaned
    assert "[REDACTED]" in cleaned


def test_signup_consumes_invite_before_calling_auth_sign_up() -> None:
    store = InMemoryGatewayStore()
    raw_token = "tok_race_test"
    store.create_invite(
        email="friend@example.com",
        token_hash=hash_token(raw_token),
        expires_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
    )

    call_order: list[str] = []
    orig_mark = store.mark_invite_used

    def tracked_mark(invite_id: str, used_at: str) -> bool:
        call_order.append("mark_invite_used")
        return orig_mark(invite_id, used_at)

    store.mark_invite_used = tracked_mark  # type: ignore[method-assign]

    auth_svc = MagicMock()

    def tracked_signup(*, email: str, password: str) -> dict[str, str]:
        call_order.append("sign_up")
        return {"user_id": "u-1", "email": email}

    auth_svc.sign_up.side_effect = tracked_signup

    app = create_app(settings=_make_settings(), store=store, auth_service=auth_svc)
    client = TestClient(app)

    r1 = client.post(
        "/auth/signup",
        json={"token": raw_token, "email": "friend@example.com", "password": "Password123!"},
    )
    assert r1.status_code == 200
    assert call_order == ["mark_invite_used", "sign_up"]

    r2 = client.post(
        "/auth/signup",
        json={"token": raw_token, "email": "friend@example.com", "password": "Password123!"},
    )
    assert r2.status_code == 400
    assert auth_svc.sign_up.call_count == 1


def test_forgot_password_rate_limited_after_5_requests() -> None:
    auth_svc = MagicMock()
    auth_svc.find_user_id_by_email.return_value = None
    app = create_app(
        settings=_make_settings(),
        store=InMemoryGatewayStore(),
        auth_service=auth_svc,
    )
    client = TestClient(app)

    for _ in range(5):
        r = client.post("/auth/forgot-password", json={"email": "spam@example.com"})
        assert r.status_code == 200

    blocked = client.post("/auth/forgot-password", json={"email": "spam@example.com"})
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_resend_email_sender_escapes_html_attributes(monkeypatch: object) -> None:
    sent_payloads: list[dict[str, object]] = []
    monkeypatch.setattr("resend.Emails.send", lambda payload: sent_payloads.append(payload))  # type: ignore[attr-defined]
    sender = ResendEmailSender(_make_settings())
    sender.send_password_reset(
        to_email="dev@example.com",
        reset_url='https://infrence.pixelthreader.pro/reset-password?token=abc"onclick="alert(1)',
        expires_at="<2026-12-10>",
    )
    assert len(sent_payloads) == 1
    html_body = str(sent_payloads[0]["html"])
    assert '"onclick=' not in html_body
    assert "&quot;onclick=&quot;" in html_body
    assert "&lt;2026-12-10&gt;" in html_body
