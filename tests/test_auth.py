"""Unit and integration tests for AUTH-01 (Admin Invite & Resend) and AUTH-02 (JWT + 2FA TOTP)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
import jwt
import pytest

from gateway.auth import derive_default_password, hash_token
from gateway.config import Settings
from gateway.main import create_app
from gateway.store import InMemoryGatewayStore

TEST_JWT_SECRET = "super-secret-jwt-key-for-testing-32bytes!"
TEST_ADMIN_SECRET = "admin-secret-value-123"


class FakeEmailSender:
    """In-memory EmailSender recording sent invites."""

    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    def send_invite(
        self, *, to_email: str, signup_url: str, expires_at: str
    ) -> None:
        self.sent.append(
            {
                "to_email": to_email,
                "signup_url": signup_url,
                "expires_at": expires_at,
            }
        )

    def send_onboarding_invite(
        self, *, to_email: str, login_url: str
    ) -> None:
        self.sent.append(
            {
                "to_email": to_email,
                "login_url": login_url,
                "kind": "onboarding",
            }
        )


def _make_jwt(
    *,
    user_id: str = "user-123",
    email: str = "friend@example.com",
    aal: str = "aal1",
    secret: str = TEST_JWT_SECRET,
    exp_delta: timedelta = timedelta(minutes=30),
    audience: str = "authenticated",
    app_metadata: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "aal": aal,
        "aud": audience,
        "iat": int(now.timestamp()),
        "exp": int((now + exp_delta).timestamp()),
    }
    if app_metadata is not None:
        payload["app_metadata"] = app_metadata
    return jwt.encode(payload, secret, algorithm="HS256")


class FakeAuthService:
    """Deterministic AuthService issuing real HS256 JWTs for AAL1 and AAL2."""

    def __init__(self, jwt_secret: str = TEST_JWT_SECRET) -> None:
        self._jwt_secret = jwt_secret
        self.signups: list[dict[str, str]] = []
        self.invited_users: list[dict[str, str]] = []
        self.password_updates: list[dict[str, str]] = []

    def sign_up(self, *, email: str, password: str) -> dict[str, Any]:
        self.signups.append({"email": email, "password": password})
        return {"user_id": "user-123", "email": email}

    def sign_in_with_password(self, *, email: str, password: str) -> dict[str, Any]:
        aal1_token = _make_jwt(
            user_id="user-123",
            email=email,
            aal="aal1",
            secret=self._jwt_secret,
        )
        return {
            "access_token": aal1_token,
            "refresh_token": "refresh-aal1",
            "aal": "aal1",
            "mfa_enrolled": False,
            "factors": [],
        }

    def mfa_enroll(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        friendly_name: str,
    ) -> dict[str, Any]:
        return {
            "factor_id": "factor-totp-1",
            "qr_code": "<svg>qr</svg>",
            "secret": "JBSWY3DPEHPK3PXP",
            "uri": "otpauth://totp/Gateway:friend@example.com?secret=JBSWY3DPEHPK3PXP",
        }

    def mfa_challenge(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        factor_id: str,
    ) -> dict[str, Any]:
        return {
            "challenge_id": f"challenge-{factor_id}",
            "expires_at": 1893456000,
        }

    def mfa_verify(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        factor_id: str,
        challenge_id: str,
        code: str,
    ) -> dict[str, Any]:
        decoded = jwt.decode(
            access_token,
            self._jwt_secret,
            algorithms=["HS256"],
            audience="authenticated",
        )
        aal2_token = _make_jwt(
            user_id=decoded["sub"],
            email=decoded.get("email", "friend@example.com"),
            aal="aal2",
            secret=self._jwt_secret,
        )
        return {
            "access_token": aal2_token,
            "refresh_token": "refresh-aal2",
            "aal": "aal2",
        }

    def create_invited_user(
        self, *, email: str, default_password: str
    ) -> dict[str, Any]:
        self.invited_users.append({"email": email, "default_password": default_password})
        return {
            "user_id": "invited-123",
            "email": email,
            "confirmed": True,
            "must_reset_password": True,
        }

    def complete_onboarding_password(
        self, *, user_id: str, email: str | None, new_password: str
    ) -> dict[str, Any]:
        self.password_updates.append(
            {"user_id": user_id, "email": email or "", "new_password": new_password}
        )
        fresh_aal1 = _make_jwt(
            user_id=user_id,
            email=email or "friend@example.com",
            aal="aal1",
            secret=self._jwt_secret,
            app_metadata={"must_reset_password": False},
        )
        return {
            "access_token": fresh_aal1,
            "refresh_token": "refresh-fresh-aal1",
            "aal": "aal1",
            "mfa_enrolled": False,
            "factors": [],
            "must_reset_password": False,
            "email": email or "friend@example.com",
        }

    def resolve_supabase_session(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        flow_type: str | None = None,
    ) -> dict[str, Any]:
        decoded = jwt.decode(
            access_token,
            self._jwt_secret,
            algorithms=["HS256"],
            audience="authenticated",
        )
        return {
            "access_token": access_token,
            "refresh_token": refresh_token or "",
            "aal": decoded.get("aal", "aal1"),
            "mfa_enrolled": False,
            "factors": [],
            "must_reset_password": flow_type in {"invite", "recovery"},
            "email": decoded.get("email"),
        }

    def verify_supabase_invite(
        self, *, token_hash: str, otp_type: str = "invite"
    ) -> dict[str, Any]:
        aal1 = _make_jwt(
            user_id="otp-user-1",
            email="otp@example.com",
            aal="aal1",
            secret=self._jwt_secret,
            app_metadata={"must_reset_password": True},
        )
        return {
            "access_token": aal1,
            "refresh_token": "refresh-otp",
            "aal": "aal1",
            "mfa_enrolled": False,
            "factors": [],
            "must_reset_password": otp_type in {"invite", "recovery"},
            "email": "otp@example.com",
        }


def _make_settings(
    monkeypatch: pytest.MonkeyPatch,
    *,
    admin_secret: str = TEST_ADMIN_SECRET,
    app_base_url: str = "https://gw.example.com",
) -> Settings:
    monkeypatch.setenv("ADMIN_SECRET", admin_secret)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("APP_BASE_URL", app_base_url)
    return Settings(_env_file=None)


def test_admin_invite_rejects_missing_wrong_or_unconfigured_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = InMemoryGatewayStore()
    email_sender = FakeEmailSender()
    settings = _make_settings(monkeypatch)
    app = create_app(
        settings=settings,
        store=store,
        auth_service=FakeAuthService(),
        email_sender=email_sender,
    )
    client = TestClient(app)

    res_missing = client.post("/admin/invite", json={"email": "friend@example.com"})
    assert res_missing.status_code == 401

    res_wrong = client.post(
        "/admin/invite",
        headers={"X-Admin-Secret": "wrong-secret"},
        json={"email": "friend@example.com"},
    )
    assert res_wrong.status_code == 403

    # Unconfigured ADMIN_SECRET must also reject
    unconfigured_settings = _make_settings(monkeypatch, admin_secret="")
    unconfigured_app = create_app(
        settings=unconfigured_settings,
        store=store,
        auth_service=FakeAuthService(),
        email_sender=email_sender,
    )
    unconfigured_client = TestClient(unconfigured_app)
    res_unconfigured = unconfigured_client.post(
        "/admin/invite",
        headers={"X-Admin-Secret": "anything"},
        json={"email": "friend@example.com"},
    )
    assert res_unconfigured.status_code in (401, 403)
    assert len(store.invites) == 0
    assert len(email_sender.sent) == 0


def test_admin_invite_hashes_token_and_sends_signup_link(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = InMemoryGatewayStore()
    email_sender = FakeEmailSender()
    settings = _make_settings(monkeypatch, app_base_url="https://gw.example.com/")
    app = create_app(
        settings=settings,
        store=store,
        auth_service=FakeAuthService(),
        email_sender=email_sender,
    )
    client = TestClient(app)

    res = client.post(
        "/admin/invite",
        headers={"X-Admin-Secret": TEST_ADMIN_SECRET},
        json={"email": "  Friend@Example.com "},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "sent"
    assert body["email"] == "friend@example.com"
    assert body["expires_at"]

    assert len(email_sender.sent) == 1
    sent = email_sender.sent[0]
    assert sent["to_email"] == "friend@example.com"
    assert sent["signup_url"].startswith("https://gw.example.com/signup?token=")

    parsed = urlparse(sent["signup_url"])
    raw_token = parse_qs(parsed.query)["token"][0]
    assert len(raw_token) >= 20

    assert len(store.invites) == 1
    stored_invite = next(iter(store.invites.values()))
    assert stored_invite["token_hash"] == hash_token(raw_token)
    assert raw_token not in str(stored_invite)


def test_signup_validates_and_atomically_consumes_single_use_invite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = InMemoryGatewayStore()
    email_sender = FakeEmailSender()
    auth_service = FakeAuthService()
    settings = _make_settings(monkeypatch)
    app = create_app(
        settings=settings,
        store=store,
        auth_service=auth_service,
        email_sender=email_sender,
    )
    client = TestClient(app)

    # Unknown token -> 400
    res_unknown = client.post(
        "/auth/signup",
        json={
            "token": "does-not-exist",
            "email": "friend@example.com",
            "password": "password123",
        },
    )
    assert res_unknown.status_code == 400

    # Expired token -> 400
    expired_raw = "expired-token-123"
    store.create_invite(
        email="expired@example.com",
        token_hash=hash_token(expired_raw),
        expires_at=(datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
    )
    res_expired = client.post(
        "/auth/signup",
        json={
            "token": expired_raw,
            "email": "expired@example.com",
            "password": "password123",
        },
    )
    assert res_expired.status_code == 400

    # Create valid invite via /admin/invite
    invite_res = client.post(
        "/admin/invite",
        headers={"X-Admin-Secret": TEST_ADMIN_SECRET},
        json={"email": "friend@example.com"},
    )
    assert invite_res.status_code == 200
    raw_token = parse_qs(urlparse(email_sender.sent[0]["signup_url"]).query)["token"][0]

    # Email mismatch -> 403
    res_mismatch = client.post(
        "/auth/signup",
        json={
            "token": raw_token,
            "email": "intruder@example.com",
            "password": "password123",
        },
    )
    assert res_mismatch.status_code == 403

    # Valid signup -> 200 and consumes invite
    res_ok = client.post(
        "/auth/signup",
        json={
            "token": raw_token,
            "email": "FRIEND@example.com",
            "password": "password123",
        },
    )
    assert res_ok.status_code == 200
    assert res_ok.json() == {
        "user_id": "user-123",
        "email": "friend@example.com",
        "mfa_required": True,
    }
    assert len(auth_service.signups) == 1

    # Second use of the same invite -> 400
    res_reuse = client.post(
        "/auth/signup",
        json={
            "token": raw_token,
            "email": "friend@example.com",
            "password": "password123",
        },
    )
    assert res_reuse.status_code == 400


def test_login_and_mfa_totp_flow_upgrades_aal1_to_aal2(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = InMemoryGatewayStore()
    auth_service = FakeAuthService()
    settings = _make_settings(monkeypatch)
    app = create_app(
        settings=settings,
        store=store,
        auth_service=auth_service,
        email_sender=FakeEmailSender(),
    )
    client = TestClient(app)

    login_res = client.post(
        "/auth/login",
        json={"email": "friend@example.com", "password": "password123"},
    )
    assert login_res.status_code == 200
    login_body = login_res.json()
    assert login_body["aal"] == "aal1"
    assert login_body["mfa_enrolled"] is False
    aal1_token = login_body["access_token"]
    refresh_token = login_body["refresh_token"]

    enroll_res = client.post(
        "/auth/mfa/enroll",
        headers={
            "Authorization": f"Bearer {aal1_token}",
            "X-Refresh-Token": refresh_token,
        },
        json={"friendly_name": "My Authenticator"},
    )
    assert enroll_res.status_code == 200
    factor_id = enroll_res.json()["factor_id"]
    assert factor_id == "factor-totp-1"
    assert enroll_res.json()["secret"]

    challenge_res = client.post(
        "/auth/mfa/challenge",
        headers={
            "Authorization": f"Bearer {aal1_token}",
            "X-Refresh-Token": refresh_token,
        },
        json={"factor_id": factor_id},
    )
    assert challenge_res.status_code == 200
    challenge_id = challenge_res.json()["challenge_id"]

    verify_res = client.post(
        "/auth/mfa/verify",
        headers={
            "Authorization": f"Bearer {aal1_token}",
            "X-Refresh-Token": refresh_token,
        },
        json={
            "factor_id": factor_id,
            "challenge_id": challenge_id,
            "code": "123456",
        },
    )
    assert verify_res.status_code == 200
    verify_body = verify_res.json()
    assert verify_body["aal"] == "aal2"
    decoded_aal2 = jwt.decode(
        verify_body["access_token"],
        TEST_JWT_SECRET,
        algorithms=["HS256"],
        audience="authenticated",
    )
    assert decoded_aal2["aal"] == "aal2"


def test_protected_keys_endpoint_enforces_valid_aal2_jwt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = InMemoryGatewayStore()
    settings = _make_settings(monkeypatch)
    app = create_app(
        settings=settings,
        store=store,
        auth_service=FakeAuthService(),
        email_sender=FakeEmailSender(),
    )
    client = TestClient(app)

    # Missing JWT -> 401
    assert client.get("/keys").status_code == 401

    # Invalid signature -> 401
    bad_sig = _make_jwt(aal="aal2", secret="wrong-secret-key-for-testing-32bytes!")
    assert (
        client.get("/keys", headers={"Authorization": f"Bearer {bad_sig}"}).status_code
        == 401
    )

    # Expired JWT -> 401
    expired = _make_jwt(aal="aal2", exp_delta=timedelta(minutes=-5))
    assert (
        client.get("/keys", headers={"Authorization": f"Bearer {expired}"}).status_code
        == 401
    )

    # Valid AAL1 JWT -> 403
    aal1 = _make_jwt(aal="aal1")
    res_aal1 = client.get("/keys", headers={"Authorization": f"Bearer {aal1}"})
    assert res_aal1.status_code == 403
    assert "AAL2" in res_aal1.json()["detail"]

    # Valid AAL2 JWT -> 200
    aal2 = _make_jwt(aal="aal2")
    res_aal2 = client.get("/keys", headers={"Authorization": f"Bearer {aal2}"})
    assert res_aal2.status_code == 200
    assert res_aal2.json() == {"keys": []}


def test_supabase_mfa_verify_retries_on_ip_mismatch_and_handles_invalid_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace
    from fastapi import HTTPException
    from gateway.auth import SupabaseAuthService

    settings = _make_settings(monkeypatch)
    service = SupabaseAuthService(settings)

    class _FakeMFA:
        def __init__(self, mode: str) -> None:
            self.mode = mode
            self.verify_calls: list[dict[str, str]] = []
            self.challenge_calls: list[dict[str, str]] = []

        def challenge(self, payload: dict[str, str]) -> SimpleNamespace:
            self.challenge_calls.append(payload)
            return SimpleNamespace(id="ch_fresh_123")

        def verify(self, payload: dict[str, str]) -> SimpleNamespace:
            self.verify_calls.append(payload)
            if self.mode == "ip_mismatch_then_ok" and len(self.verify_calls) == 1:
                raise RuntimeError("Challenge and verify IP addresses mismatch.")
            if self.mode == "invalid_code":
                raise RuntimeError("Invalid TOTP code")
            return SimpleNamespace(access_token="tok_aal2", refresh_token="ref_aal2")

    # Case 1: IP mismatch triggers fresh challenge on same client and succeeds
    fake_mfa_ok = _FakeMFA("ip_mismatch_then_ok")
    fake_client_ok = SimpleNamespace(auth=SimpleNamespace(mfa=fake_mfa_ok))
    monkeypatch.setattr(service, "_new_authed_client", lambda *_a, **_kw: fake_client_ok)

    res = service.mfa_verify(
        access_token="tok_aal1",
        refresh_token="ref_1",
        factor_id="fac_1",
        challenge_id="ch_old",
        code="123456",
    )
    assert res == {"access_token": "tok_aal2", "refresh_token": "ref_aal2", "aal": "aal2"}
    assert fake_mfa_ok.challenge_calls == [{"factor_id": "fac_1"}]
    assert [c["challenge_id"] for c in fake_mfa_ok.verify_calls] == ["ch_old", "ch_fresh_123"]

    # Case 2: Invalid TOTP code raises 400 HTTPException instead of 500
    fake_mfa_bad = _FakeMFA("invalid_code")
    fake_client_bad = SimpleNamespace(auth=SimpleNamespace(mfa=fake_mfa_bad))
    monkeypatch.setattr(service, "_new_authed_client", lambda *_a, **_kw: fake_client_bad)

    with pytest.raises(HTTPException) as exc_info:
        service.mfa_verify(
            access_token="tok_aal1",
            refresh_token="ref_1",
            factor_id="fac_1",
            challenge_id="ch_old",
            code="000000",
        )
    assert exc_info.value.status_code == 400


def test_derive_default_password_uses_first_five_chars_before_at() -> None:
    assert derive_default_password("johndoe@gmail.com") == "johnd-12345"
    assert derive_default_password("  Amy@x.com ") == "amy-12345"
    assert derive_default_password("a@b.com") == "a-12345"


def test_ui_invite_requires_aal2_and_provisions_autoconfirmed_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = InMemoryGatewayStore()
    email_sender = FakeEmailSender()
    auth_service = FakeAuthService()
    settings = _make_settings(monkeypatch, app_base_url="https://gw.example.com")
    app = create_app(
        settings=settings,
        store=store,
        auth_service=auth_service,
        email_sender=email_sender,
    )
    client = TestClient(app)

    assert client.post("/auth/invite", json={"email": "johndoe@gmail.com"}).status_code == 401

    aal1 = _make_jwt(aal="aal1")
    assert (
        client.post(
            "/auth/invite",
            headers={"Authorization": f"Bearer {aal1}"},
            json={"email": "johndoe@gmail.com"},
        ).status_code
        == 403
    )

    # Even AAL2 is blocked while must_reset_password is true
    must_reset_aal2 = _make_jwt(aal="aal2", app_metadata={"must_reset_password": True})
    assert (
        client.get("/keys", headers={"Authorization": f"Bearer {must_reset_aal2}"}).status_code
        == 403
    )

    aal2 = _make_jwt(aal="aal2")
    res = client.post(
        "/auth/invite",
        headers={"Authorization": f"Bearer {aal2}"},
        json={"email": "JohnDoe@gmail.com"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "invited"
    assert body["email"] == "johndoe@gmail.com"
    assert body["email_sent"] is True
    assert body["login_url"] == "https://gw.example.com/login?email=johndoe%40gmail.com"
    assert auth_service.invited_users == [
        {"email": "johndoe@gmail.com", "default_password": "johnd-12345"}
    ]
    assert len(email_sender.sent) == 1
    assert email_sender.sent[0]["kind"] == "onboarding"


def test_onboarding_password_and_supabase_invite_callbacks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = InMemoryGatewayStore()
    auth_service = FakeAuthService()
    settings = _make_settings(monkeypatch)
    app = create_app(
        settings=settings,
        store=store,
        auth_service=auth_service,
        email_sender=FakeEmailSender(),
    )
    client = TestClient(app)

    invite_jwt = _make_jwt(
        user_id="sb-user-1",
        email="amy@x.com",
        aal="aal1",
        app_metadata={"must_reset_password": True},
    )
    session_res = client.post(
        "/auth/supabase/session",
        json={
            "access_token": invite_jwt,
            "refresh_token": "ref-invite",
            "type": "invite",
        },
    )
    assert session_res.status_code == 200
    assert session_res.json()["must_reset_password"] is True
    assert session_res.json()["email"] == "amy@x.com"

    otp_res = client.post(
        "/auth/supabase/callback",
        json={"token_hash": "hash-abc", "type": "invite"},
    )
    assert otp_res.status_code == 200
    assert otp_res.json()["must_reset_password"] is True

    pw_res = client.post(
        "/auth/onboarding/password",
        headers={"Authorization": f"Bearer {invite_jwt}"},
        json={"new_password": "new-strong-password-99"},
    )
    assert pw_res.status_code == 200
    pw_body = pw_res.json()
    assert pw_body["must_reset_password"] is False
    assert pw_body["aal"] == "aal1"
    assert auth_service.password_updates == [
        {
            "user_id": "sb-user-1",
            "email": "amy@x.com",
            "new_password": "new-strong-password-99",
        }
    ]


def test_supabase_pending_invite_autoconfirms_on_default_password_login(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace
    from gateway.auth import SupabaseAuthService

    settings = _make_settings(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_test")
    settings = Settings(_env_file=None)
    service = SupabaseAuthService(settings)

    pending_user = SimpleNamespace(
        id="u-pending-1",
        email="johndoe@gmail.com",
        invited_at="2026-12-12T00:00:00Z",
        email_confirmed_at=None,
        last_sign_in_at=None,
        app_metadata={},
        factors=[],
    )
    updated_calls: list[tuple[str, dict[str, Any]]] = []
    attempt = {"count": 0}

    class _FakeAdmin:
        def list_users(self, **_kwargs: Any) -> list[Any]:
            return [pending_user]

        def update_user_by_id(self, uid: str, attrs: dict[str, Any]) -> SimpleNamespace:
            updated_calls.append((uid, attrs))
            pending_user.email_confirmed_at = "2026-12-12T00:01:00Z"
            pending_user.app_metadata = attrs.get("app_metadata", {})
            return SimpleNamespace(user=pending_user)

    class _FakeAuth:
        admin = _FakeAdmin()

        def sign_in_with_password(self, payload: dict[str, str]) -> SimpleNamespace:
            attempt["count"] += 1
            if attempt["count"] == 1:
                raise RuntimeError("Invalid login credentials")
            token = _make_jwt(
                user_id="u-pending-1",
                email=payload["email"],
                aal="aal1",
                app_metadata={"must_reset_password": True},
            )
            return SimpleNamespace(
                session=SimpleNamespace(
                    access_token=token,
                    refresh_token="ref-1",
                    aal="aal1",
                ),
                user=pending_user,
            )

    fake_client = SimpleNamespace(auth=_FakeAuth())
    monkeypatch.setattr(service, "_new_client", lambda: fake_client)
    monkeypatch.setattr(service, "_new_admin_client", lambda: fake_client)

    res = service.sign_in_with_password(
        email="JohnDoe@gmail.com",
        password="johnd-12345",
    )
    assert res["must_reset_password"] is True
    assert res["aal"] == "aal1"
    assert updated_calls == [
        (
            "u-pending-1",
            {
                "password": "johnd-12345",
                "email_confirm": True,
                "app_metadata": {"must_reset_password": True},
            },
        )
    ]
