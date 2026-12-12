"""Tests for the AAL2-protected /snapshot usage & system console."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient
import jwt
from langchain_core.messages import AIMessage
import pytest

from gateway.auth import hash_token
from gateway.config import Settings
from gateway.main import create_app
from gateway.store import InMemoryGatewayStore

JWT_SECRET = "test-super-secret-jwt-key-32-bytes!"
TEST_API_KEY = "gw_snapshot_test_key_12345"


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "groq_api_keys": "gsk_super_secret_groq_snapshot",
        "gemini_api_keys": "AIza_super_secret_gemini_snapshot",
        "nvidia_api_keys": "nvapi_super_secret_nvidia_snapshot",
        "supabase_url": "https://example.supabase.co",
        "supabase_service_role_key": "srk_super_secret_supabase_snapshot",
        "supabase_jwt_secret": JWT_SECRET,
        "resend_api_key": "re_super_secret_resend_snapshot",
        "resend_from_email": "gateway@example.com",
        "admin_secret": "admin_super_secret_snapshot",
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[arg-type]


def _make_jwt(
    *,
    user_id: str = "snap-user-1",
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


def test_snapshot_endpoints_require_login_and_totp_aal2() -> None:
    app = create_app(settings=_make_settings(), store=InMemoryGatewayStore())
    client = TestClient(app)

    assert client.get("/snapshot/data").status_code == 401

    aal1 = _make_jwt(aal="aal1")
    r_aal1 = client.get("/snapshot/data", headers={"Authorization": f"Bearer {aal1}"})
    assert r_aal1.status_code == 403

    aal2 = _make_jwt(email="friend@example.com", aal="aal2")
    r_ok = client.get("/snapshot/data", headers={"Authorization": f"Bearer {aal2}"})
    assert r_ok.status_code == 200
    data = r_ok.json()
    assert data["user"]["email"] == "friend@example.com"
    assert data["user"]["aal"] == "aal2"
    assert "generated_at" in data


def test_snapshot_usage_aggregation_and_history_from_completions() -> None:
    store = InMemoryGatewayStore()
    key_record = store.create_api_key(
        user_id="snap-user-1",
        name="Snapshot Key",
        key_prefix=TEST_API_KEY[:10],
        key_hash=hash_token(TEST_API_KEY),
    )

    def fake_model_factory(
        *,
        provider: str,
        model: str,
        api_key: str,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Any:
        del api_key, temperature, max_tokens
        mock_model = MagicMock()
        if provider == "groq":
            msg = AIMessage(
                content="groq-ok",
                usage_metadata={"input_tokens": 12, "output_tokens": 8, "total_tokens": 20},
            )
        else:
            msg = AIMessage(
                content=f"{model}-ok",
                usage_metadata={"input_tokens": 30, "output_tokens": 15, "total_tokens": 45},
            )
        mock_model.ainvoke = AsyncMock(return_value=msg)
        return mock_model

    app = create_app(
        settings=_make_settings(),
        model_factory=fake_model_factory,
        store=store,
    )
    client = TestClient(app)

    r1 = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {TEST_API_KEY}"},
        json={
            "model": "groq/llama-3.3-70b-versatile",
            "messages": [{"role": "user", "content": "hi"}],
        },
    )
    assert r1.status_code == 200

    r2 = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {TEST_API_KEY}"},
        json={
            "model": "gemini/gemini-2.5-flash",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )
    assert r2.status_code == 200

    # Simulate a >= 400 error usage entry
    store.log_usage(
        user_id="snap-user-1",
        api_key_id=key_record["id"],
        provider="nvidia",
        model="nvidia/llama-3.1-nemotron-70b-instruct",
        prompt_tokens=5,
        completion_tokens=0,
        total_tokens=5,
        status_code=503,
    )

    aal2 = _make_jwt(aal="aal2")
    snap = client.get("/snapshot/data", headers={"Authorization": f"Bearer {aal2}"})
    assert snap.status_code == 200
    payload = snap.json()

    totals = payload["usage"]["totals"]
    assert totals == {
        "requests": 3,
        "prompt_tokens": 47,
        "completion_tokens": 23,
        "total_tokens": 70,
        "errors": 1,
    }

    by_model = payload["usage"]["by_model"]
    assert len(by_model) == 3
    # Sorted by total_tokens desc: gemini (45), groq (20), nvidia (5)
    assert by_model[0]["provider"] == "gemini"
    assert by_model[0]["total_tokens"] == 45
    assert by_model[1]["provider"] == "groq"
    assert by_model[1]["total_tokens"] == 20
    assert by_model[2]["provider"] == "nvidia"
    assert by_model[2]["errors"] == 1

    history = payload["usage"]["history"]
    assert len(history) == 3
    # Newest-first ordering
    assert history[0]["provider"] == "nvidia"
    assert history[0]["status_code"] == 503
    assert history[1]["provider"] == "gemini"
    assert history[2]["provider"] == "groq"


def test_snapshot_cache_and_connections_with_zero_secret_leakage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mcp_payload = {
        "context7": {
            "type": "stdio",
            "command": "npx",
            "env": {"CONTEXT7_API_KEY": "ctx7_super_secret_env_token"},
        }
    }
    monkeypatch.setenv("MCP_SERVERS", json.dumps(mcp_payload))

    settings = _make_settings()
    app = create_app(settings=settings, store=InMemoryGatewayStore())
    client = TestClient(app)

    # Trigger a cached error in the debug store
    app.state.debug_store.record_error(
        error_type="UpstreamError",
        message="Upstream failure with key gsk_super_secret_groq_snapshot",
        path="/v1/chat/completions",
        method="POST",
        status_code=502,
        provider="groq",
    )

    aal2 = _make_jwt(aal="aal2")
    resp = client.get("/snapshot/data", headers={"Authorization": f"Bearer {aal2}"})
    assert resp.status_code == 200
    data = resp.json()

    assert "summary" in data["cache"]
    assert data["cache"]["summary"]["error_count"] >= 1
    assert set(data["cache"]["key_pool"].keys()) == {"groq", "gemini", "nvidia"}
    assert len(data["cache"]["recent_errors"]) >= 1

    conn_names = {item["name"]: item for item in data["connections"]}
    assert "Groq (ChatGroq)" in conn_names
    assert "Google Gemini (ChatGoogleGenerativeAI)" in conn_names
    assert "NVIDIA Nemotron (ChatNVIDIA)" in conn_names
    assert "LangGraph StateGraph Router" in conn_names
    assert "Supabase Auth & Postgres" in conn_names
    assert "Resend Email" in conn_names
    assert "MCP: context7" in conn_names
    assert conn_names["MCP: context7"]["status"] == "configured"

    raw_text = resp.text
    for secret in (
        "gsk_super_secret_groq_snapshot",
        "AIza_super_secret_gemini_snapshot",
        "nvapi_super_secret_nvidia_snapshot",
        "srk_super_secret_supabase_snapshot",
        JWT_SECRET,
        "re_super_secret_resend_snapshot",
        "admin_super_secret_snapshot",
        "ctx7_super_secret_env_token",
    ):
        assert secret not in raw_text


def test_snapshot_html_page_and_navigation_links() -> None:
    app = create_app(settings=_make_settings(), store=InMemoryGatewayStore())
    client = TestClient(app)

    snap = client.get("/snapshot")
    assert snap.status_code == 200
    assert "Usage &amp; System Snapshot" in snap.text
    assert "GatewayUI.requireAuth()" in snap.text
    assert "/snapshot/data" in snap.text
    assert "/snapshot/email" in snap.text
    assert "Email current Snapshot" in snap.text
    assert 'id="email-snapshot-btn"' in snap.text
    assert "inner" + "HTML" not in snap.text

    dash = client.get("/dashboard")
    assert dash.status_code == 200
    assert 'href="/snapshot"' in dash.text

    dbg = client.get("/debug")
    assert dbg.status_code == 200
    assert 'href="/snapshot"' in dbg.text


def test_snapshot_email_sends_formatted_html_and_csv_attachments() -> None:
    import csv
    import io

    store = InMemoryGatewayStore()
    store.log_usage(
        api_key_id="key-1",
        user_id="snap-user-1",
        provider="groq",
        model="openai/gpt-oss-120b",
        prompt_tokens=120,
        completion_tokens=45,
        total_tokens=165,
        status_code=200,
    )

    sent_calls: list[dict[str, Any]] = []

    class FakeEmailSender:
        def send_invite(self, **kwargs: Any) -> None:
            del kwargs

        def send_password_reset(self, **kwargs: Any) -> None:
            del kwargs

        def send_snapshot_report(
            self,
            *,
            to_email: str,
            subject: str,
            html: str,
            attachments: list[dict[str, Any]],
        ) -> None:
            sent_calls.append(
                {
                    "to_email": to_email,
                    "subject": subject,
                    "html": html,
                    "attachments": attachments,
                }
            )

    app = create_app(
        settings=_make_settings(),
        store=store,
        email_sender=FakeEmailSender(),
    )
    client = TestClient(app)

    assert client.post("/snapshot/email").status_code == 401
    aal1 = _make_jwt(aal="aal1")
    assert (
        client.post(
            "/snapshot/email", headers={"Authorization": f"Bearer {aal1}"}
        ).status_code
        == 403
    )

    aal2 = _make_jwt(email="friend@example.com", aal="aal2")
    resp = client.post(
        "/snapshot/email", headers={"Authorization": f"Bearer {aal2}"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "sent"
    assert body["to"] == "friend@example.com"
    assert len(body["attachments"]) == 4

    assert len(sent_calls) == 1
    call = sent_calls[0]
    assert call["to_email"] == "friend@example.com"
    assert "pixelInfrence Snapshot Report" in call["subject"]
    assert "Usage &amp; System Snapshot" in call["html"]
    assert "openai/gpt-oss-120b" in call["html"]
    assert "gsk_super_secret_groq_snapshot" not in call["html"]
    assert "re_super_secret_resend_snapshot" not in call["html"]

    attachments = {att["filename"]: att for att in call["attachments"]}
    assert len(attachments) == 4
    for filename, att in attachments.items():
        assert filename.endswith(".csv")
        assert att["content_type"] == "text/csv"
        csv_text = bytes(att["content"]).decode("utf-8")
        rows = list(csv.reader(io.StringIO(csv_text)))
        assert len(rows) >= 2
        assert "gsk_super_secret_groq_snapshot" not in csv_text


def test_snapshot_data_includes_timeseries_and_rate_limits_utilization() -> None:
    store = InMemoryGatewayStore()
    raw_key = "gw_snap_ts_key_1234567890"
    store.create_api_key(
        user_id="snap-user-1",
        name="TS Key",
        key_prefix=raw_key[:10],
        key_hash=hash_token(raw_key),
    )

    def fake_model_factory(
        *,
        provider: str,
        model: str,
        api_key: str,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Any:
        del provider, model, api_key, temperature, max_tokens
        mock_model = MagicMock()
        mock_model.ainvoke = AsyncMock(
            return_value=AIMessage(
                content="ok",
                usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
            )
        )
        return mock_model

    app = create_app(
        settings=_make_settings(
            per_user_rate_limit_per_min=2,
            global_rate_limit_per_min=10,
            max_concurrent_requests=25,
        ),
        model_factory=fake_model_factory,
        store=store,
    )
    client = TestClient(app)

    # 2 successful requests + 1 rate-limited (429)
    for _ in range(2):
        assert (
            client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {raw_key}"},
                json={"messages": [{"role": "user", "content": "hi"}]},
            ).status_code
            == 200
        )
    r429 = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {raw_key}"},
        json={"messages": [{"role": "user", "content": "limit"}]},
    )
    assert r429.status_code == 429

    aal2 = _make_jwt(user_id="snap-user-1", aal="aal2")
    snap = client.get("/snapshot/data", headers={"Authorization": f"Bearer {aal2}"})
    assert snap.status_code == 200
    data = snap.json()

    ts = data["timeseries"]
    assert isinstance(ts, list)
    assert len(ts) == 12
    for bucket in ts:
        assert {"bucket_start", "label", "requests", "errors", "rate_limited", "tokens"} <= set(bucket.keys())
    assert sum(b["requests"] for b in ts) == 3
    assert sum(b["errors"] for b in ts) == 1
    assert sum(b["rate_limited"] for b in ts) == 1
    assert sum(b["tokens"] for b in ts) == 30

    rl = data["rate_limits"]
    assert rl["config"]["enabled"] is True
    assert rl["config"]["global_rpm"] == 10
    assert rl["config"]["per_user_rpm"] == 2
    assert rl["config"]["max_concurrent"] == 25
    assert rl["global_used"] == 2
    assert rl["global_remaining"] == 8
    assert rl["user_used"] == 2
    assert rl["user_remaining"] == 0
    assert rl["in_flight"] == 0



def test_snapshot_html_includes_requests_chart_and_rate_limit_cards() -> None:
    app = create_app(settings=_make_settings(), store=InMemoryGatewayStore())
    client = TestClient(app)

    resp = client.get("/snapshot")
    assert resp.status_code == 200
    html = resp.text
    for hook in (
        'id="requests-chart-svg"',
        'id="rl-global-stat"',
        'id="rl-user-stat"',
        'id="rl-concurrent-stat"',
        'id="rl-mode-pill"',
        "createElementNS",
        "styles.css?v=18",
    ):
        assert hook in html
    assert "inner" + "HTML" not in html
    for cdn in ("chart.js", "cdn.jsdelivr.net", "unpkg.com", "d3js.org", "echarts"):
        assert cdn not in html.lower()


def test_usage_logs_and_snapshot_are_strictly_scoped_per_user() -> None:
    store = InMemoryGatewayStore()
    key_a1 = "gw_user_a_key_one_12345"
    key_a2 = "gw_user_a_key_two_12345"
    key_b1 = "gw_user_b_key_one_12345"

    rec_a1 = store.create_api_key(
        user_id="user-a",
        name="Alpha App",
        key_prefix=key_a1[:10],
        key_hash=hash_token(key_a1),
    )
    rec_a2 = store.create_api_key(
        user_id="user-a",
        name="Beta Script",
        key_prefix=key_a2[:10],
        key_hash=hash_token(key_a2),
    )
    rec_b1 = store.create_api_key(
        user_id="user-b",
        name="Other User App",
        key_prefix=key_b1[:10],
        key_hash=hash_token(key_b1),
    )

    store.log_usage(
        user_id="user-a",
        api_key_id=rec_a1["id"],
        provider="groq",
        model="llama-3.3-70b-versatile",
        prompt_tokens=10,
        completion_tokens=5,
        total_tokens=15,
        status_code=200,
    )
    store.log_usage(
        user_id="user-a",
        api_key_id=rec_a2["id"],
        provider="gemini",
        model="gemini-2.5-flash",
        prompt_tokens=20,
        completion_tokens=10,
        total_tokens=30,
        status_code=200,
    )
    store.log_usage(
        user_id="user-b",
        api_key_id=rec_b1["id"],
        provider="nvidia",
        model="nvidia/nemotron-secret-model",
        prompt_tokens=500,
        completion_tokens=500,
        total_tokens=1000,
        status_code=502,
    )

    app = create_app(settings=_make_settings(), store=store)
    client = TestClient(app)

    jwt_a = _make_jwt(user_id="user-a", email="a@example.com", aal="aal2")
    jwt_b = _make_jwt(user_id="user-b", email="b@example.com", aal="aal2")

    # /snapshot/data for User A only includes User A's 2 logs (45 tokens), never User B's 1000 tokens
    snap_a = client.get("/snapshot/data", headers={"Authorization": f"Bearer {jwt_a}"})
    assert snap_a.status_code == 200
    snap_a_body = snap_a.json()
    assert snap_a_body["usage"]["totals"] == {
        "requests": 2,
        "prompt_tokens": 30,
        "completion_tokens": 15,
        "total_tokens": 45,
        "errors": 0,
    }
    assert len(snap_a_body["usage"]["history"]) == 2
    assert {item["api_key_name"] for item in snap_a_body["usage"]["history"]} == {
        "Alpha App",
        "Beta Script",
    }
    assert "nvidia/nemotron-secret-model" not in snap_a.text
    assert sum(b["requests"] for b in snap_a_body["timeseries"]) == 2

    # /snapshot/data for User B only includes User B's 1 log
    snap_b = client.get("/snapshot/data", headers={"Authorization": f"Bearer {jwt_b}"})
    assert snap_b.status_code == 200
    assert snap_b.json()["usage"]["totals"]["requests"] == 1
    assert snap_b.json()["usage"]["totals"]["total_tokens"] == 1000

    # /usage/logs supports api_key_id filtering for own keys and isolates cross-user key IDs
    assert client.get("/usage/logs").status_code == 401
    logs_a_all = client.get("/usage/logs", headers={"Authorization": f"Bearer {jwt_a}"})
    assert logs_a_all.status_code == 200
    assert len(logs_a_all.json()["logs"]) == 2

    logs_a_k1 = client.get(
        f"/usage/logs?api_key_id={rec_a1['id']}",
        headers={"Authorization": f"Bearer {jwt_a}"},
    )
    assert logs_a_k1.status_code == 200
    assert len(logs_a_k1.json()["logs"]) == 1
    assert logs_a_k1.json()["logs"][0]["api_key_name"] == "Alpha App"

    # Passing User B's key ID as User A returns zero rows
    logs_cross = client.get(
        f"/usage/logs?api_key_id={rec_b1['id']}",
        headers={"Authorization": f"Bearer {jwt_a}"},
    )
    assert logs_cross.status_code == 200
    assert logs_cross.json()["logs"] == []
    assert logs_cross.json()["totals"]["requests"] == 0


def test_supabase_store_list_usage_logs_applies_user_and_key_filters() -> None:
    from gateway.store import SupabaseGatewayStore

    eq_calls: list[tuple[str, str]] = []

    class _FakeQuery:
        def select(self, *_args: Any, **_kwargs: Any) -> "_FakeQuery":
            return self

        def eq(self, col: str, val: str) -> "_FakeQuery":
            eq_calls.append((col, val))
            return self

        def order(self, *_args: Any, **_kwargs: Any) -> "_FakeQuery":
            return self

        def limit(self, *_args: Any, **_kwargs: Any) -> "_FakeQuery":
            return self

        def execute(self) -> Any:
            return MagicMock(data=[{"id": "log-1", "user_id": "u-1"}])

    fake_client = MagicMock()
    fake_client.table.return_value = _FakeQuery()

    sb_store = SupabaseGatewayStore(_make_settings())
    sb_store._client = fake_client
    rows = sb_store.list_usage_logs(limit=50, user_id="u-1", api_key_id="k-1")
    assert rows == [{"id": "log-1", "user_id": "u-1"}]
    assert eq_calls == [("user_id", "u-1"), ("api_key_id", "k-1")]
