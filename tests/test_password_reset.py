"""Unit and integration tests for Phase 6: Custom Domain, CORS, and Password Reset."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from gateway.auth import hash_token
from gateway.config import Settings
from gateway.main import create_app
from gateway.store import InMemoryGatewayStore

TEST_ADMIN_SECRET = "admin-secret-value-123"
TEST_DOMAIN = "infrence.pixelthreader.pro"


class FakePasswordEmailSender:
    """In-memory EmailSender recording invite and password reset emails."""

    def __init__(self) -> None:
        self.invites: list[dict[str, str]] = []
        self.resets: list[dict[str, str]] = []

    def send_invite(
        self, *, to_email: str, signup_url: str, expires_at: str
    ) -> None:
        self.invites.append(
            {
                "to_email": to_email,
                "signup_url": signup_url,
                "expires_at": expires_at,
            }
        )

    def send_password_reset(
        self, *, to_email: str, reset_url: str, expires_at: str
    ) -> None:
        self.resets.append(
            {
                "to_email": to_email,
                "reset_url": reset_url,
                "expires_at": expires_at,
            }
        )


class FakePasswordAuthService:
    """Deterministic AuthService supporting admin lookup and password update."""

    def __init__(self, users: dict[str, str] | None = None) -> None:
        self.users: dict[str, str] = dict(users or {"friend@example.com": "user-123"})
        self.password_updates: list[dict[str, str]] = []

    def sign_up(self, *, email: str, password: str) -> dict[str, Any]:
        return {"user_id": "user-123", "email": email}

    def sign_in_with_password(self, *, email: str, password: str) -> dict[str, Any]:
        return {}

    def mfa_enroll(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        friendly_name: str,
    ) -> dict[str, Any]:
        return {}

    def mfa_challenge(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        factor_id: str,
    ) -> dict[str, Any]:
        return {}

    def mfa_verify(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        factor_id: str,
        challenge_id: str,
        code: str,
    ) -> dict[str, Any]:
        return {}

    def find_user_id_by_email(self, *, email: str) -> str | None:
        return self.users.get(email.strip().lower())

    def update_user_password(self, *, user_id: str, new_password: str) -> None:
        self.password_updates.append(
            {"user_id": user_id, "new_password": new_password}
        )


def _make_context(
    *,
    app_domain: str = TEST_DOMAIN,
    allowed_origins: str = "https://infrence.pixelthreader.pro/, https://extra.example.com",
    reset_ttl_minutes: int = 60,
) -> tuple[TestClient, InMemoryGatewayStore, FakePasswordAuthService, FakePasswordEmailSender]:
    settings = Settings(
        _env_file=None,
        admin_secret=TEST_ADMIN_SECRET,
        app_domain=app_domain,
        allowed_origins=allowed_origins,
        reset_ttl_minutes=reset_ttl_minutes,
    )
    store = InMemoryGatewayStore()
    auth_service = FakePasswordAuthService()
    email_sender = FakePasswordEmailSender()
    app = create_app(
        settings=settings,
        store=store,
        auth_service=auth_service,
        email_sender=email_sender,
    )
    return TestClient(app), store, auth_service, email_sender


def test_app_domain_and_cors_configuration() -> None:
    settings = Settings(
        _env_file=None,
        app_domain="https://infrence.pixelthreader.pro/",
        allowed_origins="https://infrence.pixelthreader.pro/, https://app.example.com/, https://app.example.com",
    )
    assert settings.resolved_base_url() == "https://infrence.pixelthreader.pro"
    assert settings.resolved_allowed_origins() == [
        "https://infrence.pixelthreader.pro",
        "https://app.example.com",
    ]
    assert settings.safe_summary()["base_url"] == "https://infrence.pixelthreader.pro"

    client, _, _, email_sender = _make_context()
    invite_resp = client.post(
        "/admin/invite",
        json={"email": "friend@example.com"},
        headers={"X-Admin-Secret": TEST_ADMIN_SECRET},
    )
    assert invite_resp.status_code == 200
    assert email_sender.invites[0]["signup_url"].startswith(
        "https://infrence.pixelthreader.pro/signup?token="
    )

    cors_resp = client.options(
        "/auth/forgot-password",
        headers={
            "Origin": "https://infrence.pixelthreader.pro",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert cors_resp.status_code == 200
    assert (
        cors_resp.headers.get("access-control-allow-origin")
        == "https://infrence.pixelthreader.pro"
    )


def test_forgot_password_non_enumeration_for_unknown_email() -> None:
    client, store, _, email_sender = _make_context()
    resp = client.post(
        "/auth/forgot-password",
        json={"email": "unknown@example.com"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert len(store.password_resets) == 0
    assert len(email_sender.resets) == 0


def test_forgot_password_creates_hashed_token_and_sends_reset_link() -> None:
    client, store, _, email_sender = _make_context()
    resp = client.post(
        "/auth/forgot-password",
        json={"email": "FRIEND@example.com"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert len(email_sender.resets) == 1
    assert len(store.password_resets) == 1

    reset_url = email_sender.resets[0]["reset_url"]
    parsed = urlparse(reset_url)
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == (
        "https://infrence.pixelthreader.pro/reset-password"
    )
    raw_token = parse_qs(parsed.query)["token"][0]
    stored = next(iter(store.password_resets.values()))
    assert stored["token_hash"] == hash_token(raw_token)
    assert stored["token_hash"] != raw_token
    assert stored["user_id"] == "user-123"
    assert stored["used_at"] is None


def test_reset_password_happy_path_and_single_use_replay_rejected() -> None:
    client, store, auth_service, email_sender = _make_context()
    forgot_resp = client.post(
        "/auth/forgot-password",
        json={"email": "friend@example.com"},
    )
    assert forgot_resp.status_code == 200

    raw_token = parse_qs(urlparse(email_sender.resets[0]["reset_url"]).query)["token"][0]
    reset_resp = client.post(
        "/auth/reset-password",
        json={"token": raw_token, "new_password": "new-secure-password-123"},
    )
    assert reset_resp.status_code == 200
    assert reset_resp.json()["status"] == "reset"
    assert auth_service.password_updates == [
        {"user_id": "user-123", "new_password": "new-secure-password-123"}
    ]
    stored = next(iter(store.password_resets.values()))
    assert stored["used_at"] is not None

    replay_resp = client.post(
        "/auth/reset-password",
        json={"token": raw_token, "new_password": "another-password-456"},
    )
    assert replay_resp.status_code == 400
    assert "already been used" in replay_resp.json()["detail"]


def test_reset_password_rejects_invalid_and_expired_tokens() -> None:
    client, store, auth_service, _ = _make_context()

    invalid_resp = client.post(
        "/auth/reset-password",
        json={"token": "nonexistent-token", "new_password": "new-secure-password-123"},
    )
    assert invalid_resp.status_code == 400
    assert "Invalid reset token" in invalid_resp.json()["detail"]

    raw_expired = "expired-reset-token"
    store.create_password_reset(
        user_id="user-123",
        email="friend@example.com",
        token_hash=hash_token(raw_expired),
        expires_at=(datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
    )
    expired_resp = client.post(
        "/auth/reset-password",
        json={"token": raw_expired, "new_password": "new-secure-password-123"},
    )
    assert expired_resp.status_code == 400
    assert "expired" in expired_resp.json()["detail"]
    assert auth_service.password_updates == []


def test_login_and_reset_password_ui_pages() -> None:
    client, _, _, _ = _make_context()

    login_resp = client.get("/login")
    assert login_resp.status_code == 200
    assert "Forgot password?" in login_resp.text
    assert "/auth/forgot-password" in login_resp.text

    reset_resp = client.get("/reset-password?token=abc")
    assert reset_resp.status_code == 200
    assert reset_resp.headers["content-type"].startswith("text/html")
    assert "/auth/reset-password" in reset_resp.text
    assert "replaceState" in reset_resp.text
