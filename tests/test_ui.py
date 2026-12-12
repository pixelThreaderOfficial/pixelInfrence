"""Integration tests for FastAPI static web UI routes and assets."""

from __future__ import annotations

from fastapi.testclient import TestClient

from gateway.config import Settings
from gateway.main import create_app


def _make_client() -> TestClient:
    app = create_app(settings=Settings(_env_file=None))
    return TestClient(app)


def test_root_redirects_to_login() -> None:
    client = _make_client()
    response = client.get("/", follow_redirects=False)
    assert response.status_code in (302, 307)
    assert response.headers["location"] == "/login"

    with_query = client.get("/?token_hash=abc&type=invite", follow_redirects=False)
    assert with_query.status_code in (302, 307)
    assert with_query.headers["location"] == "/login?token_hash=abc&type=invite"


def test_signup_page_served_with_invite_hooks() -> None:
    client = _make_client()
    response = client.get("/signup?token=invite-123")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "/static/styles.css" in response.text
    assert "/static/app.js" in response.text
    assert "/auth/signup" in response.text
    assert 'data-password-toggle="password"' in response.text


def test_login_page_served_with_mfa_hooks() -> None:
    client = _make_client()
    response = client.get("/login")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "/auth/login" in response.text
    assert "/auth/mfa/enroll" in response.text
    assert "/auth/mfa/challenge" in response.text
    assert "/auth/mfa/verify" in response.text
    assert "/auth/onboarding/password" in response.text
    assert "/auth/supabase/session" in response.text
    assert "/auth/supabase/callback" in response.text
    assert 'data-password-toggle="password"' in response.text
    assert 'data-password-toggle="onboarding-new-password"' in response.text
    assert 'data-password-toggle="onboarding-confirm-password"' in response.text
    assert "inner" + "HTML" not in response.text


def test_dashboard_page_served_with_key_management_and_health_hooks() -> None:
    client = _make_client()
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "/health" in response.text
    assert "/auth/mfa/enroll" in response.text
    assert "/auth/invite" in response.text
    assert "invite-user-form" in response.text
    assert "/usage/logs" in response.text
    assert 'id="usage-tbody"' in response.text
    assert 'id="usage-key-filter"' in response.text
    assert "/keys" in response.text
    assert "/v1/chat/completions" in response.text
    assert "Sign Out" in response.text


def test_static_assets_served() -> None:
    client = _make_client()
    css_resp = client.get("/static/styles.css")
    assert css_resp.status_code == 200
    assert "text/css" in css_resp.headers["content-type"]
    assert ".auth-card" in css_resp.text
    assert ".password-toggle-btn" in css_resp.text

    js_resp = client.get("/static/app.js")
    assert js_resp.status_code == 200
    assert "javascript" in js_resp.headers["content-type"]
    assert "GatewayUI" in js_resp.text
    assert "initPasswordToggles" in js_resp.text
    assert "sessionStorage" in js_resp.text
    assert "inner" + "HTML" not in js_resp.text

    reset_resp = client.get("/reset-password")
    assert reset_resp.status_code == 200
    assert 'data-password-toggle="new-password"' in reset_resp.text
    assert 'data-password-toggle="confirm-password"' in reset_resp.text
