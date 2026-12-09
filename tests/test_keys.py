"""Unit and integration tests for AUTH-03 (Personal Gateway API Key Management)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import jwt
import pytest

from gateway.auth import hash_token
from gateway.config import Settings
from gateway.main import create_app
from gateway.store import InMemoryGatewayStore

TEST_JWT_SECRET = "super-secret-jwt-key-for-testing-32bytes!"


def _make_aal2_jwt(user_id: str = "user-alice", email: str = "alice@example.com") -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "email": email,
        "aal": "aal2",
        "aud": "authenticated",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=30)).timestamp()),
    }
    return jwt.encode(payload, TEST_JWT_SECRET, algorithm="HS256")


def _make_settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("SUPABASE_JWT_SECRET", TEST_JWT_SECRET)
    return Settings(_env_file=None)


def test_create_and_list_api_keys_stores_only_sha256_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = InMemoryGatewayStore()
    settings = _make_settings(monkeypatch)
    app = create_app(settings=settings, store=store)
    client = TestClient(app)

    alice_token = _make_aal2_jwt(user_id="user-alice", email="alice@example.com")
    create_res = client.post(
        "/keys",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"name": "Laptop CLI"},
    )
    assert create_res.status_code == 200
    created = create_res.json()
    raw_key = created["api_key"]
    assert raw_key.startswith("gw_")
    assert created["key_prefix"] == raw_key[:10]
    assert created["name"] == "Laptop CLI"
    assert created["id"]
    assert created["created_at"]

    # Store must persist SHA-256 hash, never plaintext key
    stored = store.api_keys[created["id"]]
    assert stored["key_hash"] == hash_token(raw_key)
    assert stored["key_prefix"] == raw_key[:10]
    assert raw_key not in str(stored)

    # GET /keys lists metadata without exposing key_hash or plaintext api_key
    list_res = client.get(
        "/keys",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert list_res.status_code == 200
    keys = list_res.json()["keys"]
    assert len(keys) == 1
    assert keys[0]["id"] == created["id"]
    assert keys[0]["name"] == "Laptop CLI"
    assert keys[0]["key_prefix"] == raw_key[:10]
    assert keys[0]["revoked_at"] is None
    assert "key_hash" not in keys[0]
    assert "api_key" not in keys[0]


def test_revoke_api_key_enforces_ownership_and_sets_revoked_at(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = InMemoryGatewayStore()
    settings = _make_settings(monkeypatch)
    app = create_app(settings=settings, store=store)
    client = TestClient(app)

    alice_token = _make_aal2_jwt(user_id="user-alice", email="alice@example.com")
    bob_token = _make_aal2_jwt(user_id="user-bob", email="bob@example.com")

    create_res = client.post(
        "/keys",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"name": "Alice Key"},
    )
    assert create_res.status_code == 200
    key_id = create_res.json()["id"]

    # Bob cannot revoke Alice's key -> 404
    bob_delete = client.delete(
        f"/keys/{key_id}",
        headers={"Authorization": f"Bearer {bob_token}"},
    )
    assert bob_delete.status_code == 404
    assert store.api_keys[key_id]["revoked_at"] is None

    # Unknown key -> 404
    unknown_delete = client.delete(
        "/keys/nonexistent-id",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert unknown_delete.status_code == 404

    # Alice revokes her own key -> 200 and revoked_at set
    alice_delete = client.delete(
        f"/keys/{key_id}",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert alice_delete.status_code == 200
    assert alice_delete.json() == {"status": "revoked", "id": key_id}
    assert store.api_keys[key_id]["revoked_at"] is not None

    # Second revoke of already-revoked key -> 404
    second_delete = client.delete(
        f"/keys/{key_id}",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert second_delete.status_code == 404
