"""Tests for the AAL2-protected /docs documentation portal and /docs/data API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import jwt

from gateway.config import Settings
from gateway.main import create_app
from gateway.store import InMemoryGatewayStore

JWT_SECRET = "test-super-secret-jwt-key-32-bytes!"


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "groq_api_keys": "gsk_super_secret_groq_docs",
        "gemini_api_keys": "AIza_super_secret_gemini_docs",
        "nvidia_api_keys": "nvapi_super_secret_nvidia_docs",
        "supabase_url": "https://example.supabase.co",
        "supabase_service_role_key": "srk_super_secret_supabase_docs",
        "supabase_jwt_secret": JWT_SECRET,
        "resend_api_key": "re_super_secret_resend_docs",
        "resend_from_email": "gateway@example.com",
        "admin_secret": "admin_super_secret_docs",
        "app_domain": "infrence.pixelthreader.pro",
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[arg-type]


def _make_jwt(
    *,
    user_id: str = "docs-user-1",
    email: str = "owner@example.com",
    aal: str = "aal2",
) -> str:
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


def test_default_fastapi_docs_and_schema_disabled() -> None:
    app = create_app(settings=_make_settings(), store=InMemoryGatewayStore())
    client = TestClient(app)

    assert client.get("/openapi.json").status_code == 404
    assert client.get("/redoc").status_code == 404


def test_docs_data_requires_login_and_totp_aal2() -> None:
    app = create_app(settings=_make_settings(), store=InMemoryGatewayStore())
    client = TestClient(app)

    assert client.get("/docs/data").status_code == 401

    aal1 = _make_jwt(aal="aal1")
    r_aal1 = client.get("/docs/data", headers={"Authorization": f"Bearer {aal1}"})
    assert r_aal1.status_code == 403

    aal2 = _make_jwt(email="friend@example.com", aal="aal2")
    r_ok = client.get("/docs/data", headers={"Authorization": f"Bearer {aal2}"})
    assert r_ok.status_code == 200
    data = r_ok.json()
    assert data["user"]["email"] == "friend@example.com"
    assert data["user"]["aal"] == "aal2"
    assert "generated_at" in data


def test_docs_data_payload_and_zero_secret_leakage() -> None:
    settings = _make_settings()
    app = create_app(settings=settings, store=InMemoryGatewayStore())
    client = TestClient(app)

    aal2 = _make_jwt(aal="aal2")
    resp = client.get("/docs/data", headers={"Authorization": f"Bearer {aal2}"})
    assert resp.status_code == 200

    data = resp.json()
    assert data["base_url"] == "https://infrence.pixelthreader.pro"

    provider_ids = {p["id"] for p in data["providers"]}
    assert provider_ids == {"groq", "gemini", "nvidia"}

    section_ids = [s["id"] for s in data["sections"]]
    assert section_ids == [
        "overview",
        "authentication",
        "api-keys",
        "completions",
        "providers-routing",
        "operations",
        "deployment",
    ]

    documented_paths = {
        ep["path"]
        for sec in data["sections"]
        for ep in sec.get("endpoints", [])
    }
    for required_path in (
        "/v1/chat/completions",
        "/auth/login",
        "/keys",
        "/snapshot/data",
        "/debug/overview",
        "/admin/invite",
    ):
        assert required_path in documented_paths

    completions_sec = next(s for s in data["sections"] if s["id"] == "completions")
    examples = completions_sec["examples"]
    for lang in ("curl", "python_httpx", "python_langchain", "javascript_fetch"):
        assert lang in examples
        assert "https://infrence.pixelthreader.pro" in examples[lang]

    raw_text = resp.text
    for secret in settings.all_secret_values():
        assert secret not in raw_text


def test_docs_html_page_and_navigation_links() -> None:
    app = create_app(settings=_make_settings(), store=InMemoryGatewayStore())
    client = TestClient(app)

    docs_resp = client.get("/docs")
    assert docs_resp.status_code == 200
    assert docs_resp.headers["content-type"].startswith("text/html")
    assert "GatewayUI.requireAuth()" in docs_resp.text
    assert "/docs/data" in docs_resp.text
    assert "inner" + "HTML" not in docs_resp.text

    for route in ("/dashboard", "/debug", "/snapshot"):
        page_resp = client.get(route)
        assert page_resp.status_code == 200
        assert 'href="/docs"' in page_resp.text
