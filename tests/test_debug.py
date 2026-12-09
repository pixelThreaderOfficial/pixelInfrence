"""Tests for the out-of-the-box debugging, log ring buffer, error cache, and /debug UI."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging

from fastapi.testclient import TestClient
import jwt

from gateway.config import Settings
from gateway.main import create_app
from gateway.store import InMemoryGatewayStore

JWT_SECRET = "test-super-secret-jwt-key-32-bytes!"


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "groq_api_keys": "gsk_super_secret_groq_123456",
        "gemini_api_keys": "AIza_super_secret_gemini_123456",
        "nvidia_api_keys": "nvapi_super_secret_nvidia_123456",
        "supabase_jwt_secret": JWT_SECRET,
        "admin_secret": "admin_secret_123",
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[arg-type]


def _make_jwt(*, user_id: str = "dev-user-1", email: str = "dev@example.com", aal: str = "aal2") -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "email": email,
        "aud": "authenticated",
        "aal": aal,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def test_debug_html_page_and_dashboard_link() -> None:
    app = create_app(settings=_make_settings(), store=InMemoryGatewayStore())
    client = TestClient(app)

    resp = client.get("/debug")
    assert resp.status_code == 200
    assert "Developer Debug Console" in resp.text
    assert "/debug/overview" in resp.text
    assert "/debug/logs" in resp.text
    assert "/debug/errors" in resp.text
    assert "GatewayUI.requireAuth()" in resp.text

    dash = client.get("/dashboard")
    assert dash.status_code == 200
    assert 'href="/debug"' in dash.text


def test_debug_endpoints_require_login_and_totp_aal2() -> None:
    app = create_app(settings=_make_settings(), store=InMemoryGatewayStore())
    client = TestClient(app)

    for path in ("/debug/overview", "/debug/logs", "/debug/errors"):
        assert client.get(path).status_code == 401
        aal1 = _make_jwt(aal="aal1")
        r_aal1 = client.get(path, headers={"Authorization": f"Bearer {aal1}"})
        assert r_aal1.status_code == 403

    assert client.post("/debug/clear").status_code == 401

    aal2 = _make_jwt(email="friend@example.com", aal="aal2")
    r_ok = client.get("/debug/overview", headers={"Authorization": f"Bearer {aal2}"})
    assert r_ok.status_code == 200
    data = r_ok.json()
    assert data["user"]["email"] == "friend@example.com"
    assert data["user"]["aal"] == "aal2"
    assert set(data["providers"].keys()) == {"groq", "gemini", "nvidia"}
    assert data["providers"]["groq"][0]["status"] == "active"
    assert "gsk_super_secret_groq_123456" not in r_ok.text


def test_debug_logs_capture_correlation_id_filters_and_redacts_secrets() -> None:
    app = create_app(settings=_make_settings(), store=InMemoryGatewayStore())
    client = TestClient(app)
    aal2 = _make_jwt(aal="aal2")

    r_health = client.get("/health", headers={"X-Request-ID": "req_custom_99"})
    assert r_health.status_code == 200
    assert r_health.headers["X-Request-ID"] == "req_custom_99"

    logging.getLogger("gateway.test").warning(
        "Simulated leak gsk_super_secret_groq_123456 in warning"
    )

    r_logs = client.get(
        "/debug/logs?level=WARNING&search=Simulated",
        headers={"Authorization": f"Bearer {aal2}"},
    )
    assert r_logs.status_code == 200
    logs = r_logs.json()["logs"]
    assert len(logs) == 1
    assert logs[0]["level"] == "WARNING"
    assert "[REDACTED]" in logs[0]["message"]
    assert "gsk_super_secret_groq_123456" not in logs[0]["message"]

    r_req = client.get(
        "/debug/logs?search=req_custom_99",
        headers={"Authorization": f"Bearer {aal2}"},
    )
    assert r_req.status_code == 200
    assert any(entry["request_id"] == "req_custom_99" for entry in r_req.json()["logs"])


def test_debug_error_cache_deduplicates_redacts_and_clears() -> None:
    app = create_app(settings=_make_settings(), store=InMemoryGatewayStore())

    @app.get("/_boom")
    def _boom() -> None:
        raise RuntimeError("Upstream failed with AIza_super_secret_gemini_123456")

    client = TestClient(app, raise_server_exceptions=False)
    aal2 = _make_jwt(aal="aal2")

    r1 = client.get("/_boom", headers={"X-Request-ID": "req_err_1"})
    r2 = client.get("/_boom", headers={"X-Request-ID": "req_err_2"})
    assert r1.status_code == 500
    assert r2.status_code == 500
    body = r2.json()
    assert body["detail"] == "Internal server error"
    assert body["error_id"].startswith("err_")
    assert body["request_id"] == "req_err_2"

    r_errs = client.get("/debug/errors", headers={"Authorization": f"Bearer {aal2}"})
    assert r_errs.status_code == 200
    errors = r_errs.json()["errors"]
    assert len(errors) == 1
    assert errors[0]["count"] == 2
    assert errors[0]["error_type"] == "RuntimeError"
    assert errors[0]["path"] == "/_boom"
    assert "AIza_super_secret_gemini_123456" not in errors[0]["message"]
    assert "AIza_super_secret_gemini_123456" not in errors[0]["traceback"]
    assert "[REDACTED]" in errors[0]["message"]

    r_clear = client.post("/debug/clear", headers={"Authorization": f"Bearer {aal2}"})
    assert r_clear.status_code == 200
    assert r_clear.json() == {"status": "cleared"}

    r_after = client.get("/debug/errors", headers={"Authorization": f"Bearer {aal2}"})
    assert r_after.json()["errors"] == []
