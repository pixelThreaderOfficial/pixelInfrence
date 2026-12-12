"""Persistence layer for invites, API keys, and usage logs."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import threading
from typing import Any, Protocol
import uuid

from supabase import Client, create_client

from gateway.config import Settings, redact_text

logger = logging.getLogger("gateway.store")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class GatewayStore(Protocol):
    """Storage protocol for invites, personal API keys, and usage logs."""

    def create_invite(
        self, *, email: str, token_hash: str, expires_at: str
    ) -> dict[str, Any]:
        """Persist a new invite record."""
        ...

    def get_invite_by_token_hash(self, token_hash: str) -> dict[str, Any] | None:
        """Fetch an invite by its SHA-256 token hash."""
        ...

    def mark_invite_used(self, invite_id: str, used_at: str) -> bool:
        """Atomically mark an unused invite as used. Returns False if already used."""
        ...

    def create_password_reset(
        self, *, user_id: str, email: str, token_hash: str, expires_at: str
    ) -> dict[str, Any]:
        """Persist a new password reset token record."""
        ...

    def get_password_reset_by_token_hash(
        self, token_hash: str
    ) -> dict[str, Any] | None:
        """Fetch a password reset record by its SHA-256 token hash."""
        ...

    def mark_password_reset_used(self, reset_id: str, used_at: str) -> bool:
        """Atomically mark an unused password reset as used. Returns False if already used."""
        ...

    def create_api_key(
        self, *, user_id: str, name: str, key_prefix: str, key_hash: str
    ) -> dict[str, Any]:
        """Persist a new hashed API key."""
        ...

    def list_api_keys(self, user_id: str) -> list[dict[str, Any]]:
        """List all API keys owned by user_id."""
        ...

    def revoke_api_key(
        self, *, user_id: str, key_id: str, revoked_at: str
    ) -> bool:
        """Revoke an active API key owned by user_id. Returns False if not found."""
        ...

    def get_active_api_key_by_hash(self, key_hash: str) -> dict[str, Any] | None:
        """Fetch an unrevoked API key matching key_hash."""
        ...

    def touch_api_key_last_used(self, key_id: str, last_used_at: str) -> None:
        """Update last_used_at timestamp for an API key."""
        ...

    def log_usage(
        self,
        *,
        user_id: str,
        api_key_id: str,
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        status_code: int,
    ) -> None:
        """Record a completion usage log entry."""
        ...

    def list_usage_logs(
        self,
        limit: int = 200,
        *,
        user_id: str | None = None,
        api_key_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """List recent usage log entries ordered newest-first, optionally scoped by user/key."""
        ...

    def get_rate_limit_config(self) -> dict[str, Any] | None:
        """Fetch persisted rate-limit configuration, or None if not set."""
        ...

    def upsert_rate_limit_config(
        self,
        *,
        enabled: bool,
        global_rpm: int,
        per_user_rpm: int,
        max_concurrent: int,
        updated_by: str | None = None,
    ) -> dict[str, Any]:
        """Persist updated rate-limit and concurrency configuration."""
        ...


class SupabaseGatewayStore:
    """Supabase Postgres-backed store using the service_role client."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: Client | None = None
        self._lock = threading.Lock()

    def _get_client(self) -> Client:
        if self._client is not None:
            return self._client
        with self._lock:
            if self._client is None:
                url = self._settings.supabase_url.strip()
                service_key = self._settings.resolved_supabase_secret_key()
                if not url or not service_key:
                    raise RuntimeError(
                        "SUPABASE_URL and SUPABASE_SECRET_KEY must be configured."
                    )
                self._client = create_client(url, service_key)
        return self._client

    def create_invite(
        self, *, email: str, token_hash: str, expires_at: str
    ) -> dict[str, Any]:
        client = self._get_client()
        response = (
            client.table("invites")
            .insert(
                {
                    "email": email,
                    "token_hash": token_hash,
                    "expires_at": expires_at,
                }
            )
            .execute()
        )
        return dict(response.data[0])

    def get_invite_by_token_hash(self, token_hash: str) -> dict[str, Any] | None:
        client = self._get_client()
        response = (
            client.table("invites")
            .select("*")
            .eq("token_hash", token_hash)
            .limit(1)
            .execute()
        )
        if not response.data:
            return None
        return dict(response.data[0])

    def mark_invite_used(self, invite_id: str, used_at: str) -> bool:
        client = self._get_client()
        response = (
            client.table("invites")
            .update({"used_at": used_at})
            .eq("id", invite_id)
            .is_("used_at", "null")
            .execute()
        )
        return bool(response.data)

    def create_password_reset(
        self, *, user_id: str, email: str, token_hash: str, expires_at: str
    ) -> dict[str, Any]:
        client = self._get_client()
        response = (
            client.table("password_resets")
            .insert(
                {
                    "user_id": user_id,
                    "email": email,
                    "token_hash": token_hash,
                    "expires_at": expires_at,
                }
            )
            .execute()
        )
        return dict(response.data[0])

    def get_password_reset_by_token_hash(
        self, token_hash: str
    ) -> dict[str, Any] | None:
        client = self._get_client()
        response = (
            client.table("password_resets")
            .select("*")
            .eq("token_hash", token_hash)
            .limit(1)
            .execute()
        )
        if not response.data:
            return None
        return dict(response.data[0])

    def mark_password_reset_used(self, reset_id: str, used_at: str) -> bool:
        client = self._get_client()
        response = (
            client.table("password_resets")
            .update({"used_at": used_at})
            .eq("id", reset_id)
            .is_("used_at", "null")
            .execute()
        )
        return bool(response.data)

    def create_api_key(
        self, *, user_id: str, name: str, key_prefix: str, key_hash: str
    ) -> dict[str, Any]:
        client = self._get_client()
        response = (
            client.table("api_keys")
            .insert(
                {
                    "user_id": user_id,
                    "name": name,
                    "key_prefix": key_prefix,
                    "key_hash": key_hash,
                }
            )
            .execute()
        )
        return dict(response.data[0])

    def list_api_keys(self, user_id: str) -> list[dict[str, Any]]:
        client = self._get_client()
        response = (
            client.table("api_keys")
            .select("id, user_id, name, key_prefix, created_at, revoked_at, last_used_at")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .execute()
        )
        return [dict(row) for row in (response.data or [])]

    def get_rate_limit_config(self) -> dict[str, Any] | None:
        try:
            client = self._get_client()
            response = (
                client.table("gateway_rate_limits")
                .select("enabled, global_rpm, per_user_rpm, max_concurrent, updated_at")
                .eq("id", "default")
                .limit(1)
                .execute()
            )
            if not response.data:
                return None
            return dict(response.data[0])
        except Exception as exc:
            logger.warning(
                "Unable to load gateway_rate_limits config (falling back to defaults): %s",
                redact_text(str(exc), self._settings),
            )
            return None

    def upsert_rate_limit_config(
        self,
        *,
        enabled: bool,
        global_rpm: int,
        per_user_rpm: int,
        max_concurrent: int,
        updated_by: str | None = None,
    ) -> dict[str, Any]:
        client = self._get_client()
        payload: dict[str, Any] = {
            "id": "default",
            "enabled": bool(enabled),
            "global_rpm": int(global_rpm),
            "per_user_rpm": int(per_user_rpm),
            "max_concurrent": int(max_concurrent),
            "updated_at": _utc_now_iso(),
            "updated_by": updated_by,
        }
        response = (
            client.table("gateway_rate_limits")
            .upsert(payload, on_conflict="id")
            .execute()
        )
        if response.data:
            return dict(response.data[0])
        return payload

    def revoke_api_key(
        self, *, user_id: str, key_id: str, revoked_at: str
    ) -> bool:
        client = self._get_client()
        response = (
            client.table("api_keys")
            .update({"revoked_at": revoked_at})
            .eq("id", key_id)
            .eq("user_id", user_id)
            .is_("revoked_at", "null")
            .execute()
        )
        return bool(response.data)

    def get_active_api_key_by_hash(self, key_hash: str) -> dict[str, Any] | None:
        client = self._get_client()
        response = (
            client.table("api_keys")
            .select("id, user_id, name, key_prefix, created_at, revoked_at, last_used_at")
            .eq("key_hash", key_hash)
            .is_("revoked_at", "null")
            .limit(1)
            .execute()
        )
        if not response.data:
            return None
        return dict(response.data[0])

    def touch_api_key_last_used(self, key_id: str, last_used_at: str) -> None:
        client = self._get_client()
        (
            client.table("api_keys")
            .update({"last_used_at": last_used_at})
            .eq("id", key_id)
            .execute()
        )

    def log_usage(
        self,
        *,
        user_id: str,
        api_key_id: str,
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        status_code: int,
    ) -> None:
        client = self._get_client()
        (
            client.table("usage_logs")
            .insert(
                {
                    "user_id": user_id,
                    "api_key_id": api_key_id,
                    "provider": provider,
                    "model": model,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": total_tokens,
                    "status_code": status_code,
                }
            )
            .execute()
        )

    def list_usage_logs(
        self,
        limit: int = 200,
        *,
        user_id: str | None = None,
        api_key_id: str | None = None,
    ) -> list[dict[str, Any]]:
        client = self._get_client()
        query = client.table("usage_logs").select(
            "id, user_id, api_key_id, provider, model, prompt_tokens, "
            "completion_tokens, total_tokens, status_code, created_at"
        )
        if user_id:
            query = query.eq("user_id", user_id)
        if api_key_id:
            query = query.eq("api_key_id", api_key_id)
        response = query.order("created_at", desc=True).limit(limit).execute()
        return [dict(row) for row in (response.data or [])]

    def get_rate_limit_config(self) -> dict[str, Any] | None:
        try:
            client = self._get_client()
            response = (
                client.table("gateway_rate_limits")
                .select("enabled, global_rpm, per_user_rpm, max_concurrent, updated_at")
                .eq("id", "default")
                .limit(1)
                .execute()
            )
            if not response.data:
                return None
            return dict(response.data[0])
        except Exception as exc:
            logger.warning(
                "Unable to load gateway_rate_limits config (falling back to defaults): %s",
                redact_text(str(exc), self._settings),
            )
            return None

    def upsert_rate_limit_config(
        self,
        *,
        enabled: bool,
        global_rpm: int,
        per_user_rpm: int,
        max_concurrent: int,
        updated_by: str | None = None,
    ) -> dict[str, Any]:
        client = self._get_client()
        payload: dict[str, Any] = {
            "id": "default",
            "enabled": bool(enabled),
            "global_rpm": int(global_rpm),
            "per_user_rpm": int(per_user_rpm),
            "max_concurrent": int(max_concurrent),
            "updated_at": _utc_now_iso(),
            "updated_by": updated_by,
        }
        response = (
            client.table("gateway_rate_limits")
            .upsert(payload, on_conflict="id")
            .execute()
        )
        if response.data:
            return dict(response.data[0])
        return payload


class InMemoryGatewayStore:
    """Thread-safe in-memory GatewayStore for deterministic testing."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.invites: dict[str, dict[str, Any]] = {}
        self.password_resets: dict[str, dict[str, Any]] = {}
        self.api_keys: dict[str, dict[str, Any]] = {}
        self.usage_logs: list[dict[str, Any]] = []
        self.rate_limit_config: dict[str, Any] | None = None

    def create_invite(
        self, *, email: str, token_hash: str, expires_at: str
    ) -> dict[str, Any]:
        with self._lock:
            record = {
                "id": str(uuid.uuid4()),
                "email": email,
                "token_hash": token_hash,
                "expires_at": expires_at,
                "used_at": None,
                "created_at": _utc_now_iso(),
            }
            self.invites[record["id"]] = record
            return dict(record)

    def get_invite_by_token_hash(self, token_hash: str) -> dict[str, Any] | None:
        with self._lock:
            for record in self.invites.values():
                if record["token_hash"] == token_hash:
                    return dict(record)
            return None

    def mark_invite_used(self, invite_id: str, used_at: str) -> bool:
        with self._lock:
            record = self.invites.get(invite_id)
            if record is None or record["used_at"] is not None:
                return False
            record["used_at"] = used_at
            return True

    def create_password_reset(
        self, *, user_id: str, email: str, token_hash: str, expires_at: str
    ) -> dict[str, Any]:
        with self._lock:
            record = {
                "id": str(uuid.uuid4()),
                "user_id": user_id,
                "email": email,
                "token_hash": token_hash,
                "expires_at": expires_at,
                "used_at": None,
                "created_at": _utc_now_iso(),
            }
            self.password_resets[record["id"]] = record
            return dict(record)

    def get_password_reset_by_token_hash(
        self, token_hash: str
    ) -> dict[str, Any] | None:
        with self._lock:
            for record in self.password_resets.values():
                if record["token_hash"] == token_hash:
                    return dict(record)
            return None

    def mark_password_reset_used(self, reset_id: str, used_at: str) -> bool:
        with self._lock:
            record = self.password_resets.get(reset_id)
            if record is None or record["used_at"] is not None:
                return False
            record["used_at"] = used_at
            return True

    def create_api_key(
        self, *, user_id: str, name: str, key_prefix: str, key_hash: str
    ) -> dict[str, Any]:
        with self._lock:
            record = {
                "id": str(uuid.uuid4()),
                "user_id": user_id,
                "name": name,
                "key_prefix": key_prefix,
                "key_hash": key_hash,
                "created_at": _utc_now_iso(),
                "revoked_at": None,
                "last_used_at": None,
            }
            self.api_keys[record["id"]] = record
            return dict(record)

    def list_api_keys(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = [
                dict(record)
                for record in self.api_keys.values()
                if record["user_id"] == user_id
            ]
            rows.sort(key=lambda item: item["created_at"], reverse=True)
            return rows

    def revoke_api_key(
        self, *, user_id: str, key_id: str, revoked_at: str
    ) -> bool:
        with self._lock:
            record = self.api_keys.get(key_id)
            if (
                record is None
                or record["user_id"] != user_id
                or record["revoked_at"] is not None
            ):
                return False
            record["revoked_at"] = revoked_at
            return True

    def get_active_api_key_by_hash(self, key_hash: str) -> dict[str, Any] | None:
        with self._lock:
            for record in self.api_keys.values():
                if (
                    record["key_hash"] == key_hash
                    and record["revoked_at"] is None
                ):
                    return dict(record)
            return None

    def touch_api_key_last_used(self, key_id: str, last_used_at: str) -> None:
        with self._lock:
            record = self.api_keys.get(key_id)
            if record is not None:
                record["last_used_at"] = last_used_at

    def log_usage(
        self,
        *,
        user_id: str,
        api_key_id: str,
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        status_code: int,
    ) -> None:
        with self._lock:
            self.usage_logs.append(
                {
                    "id": str(uuid.uuid4()),
                    "user_id": user_id,
                    "api_key_id": api_key_id,
                    "provider": provider,
                    "model": model,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": total_tokens,
                    "status_code": status_code,
                    "created_at": _utc_now_iso(),
                }
            )

    def list_usage_logs(
        self,
        limit: int = 200,
        *,
        user_id: str | None = None,
        api_key_id: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            rows = [
                dict(row)
                for row in reversed(self.usage_logs)
                if (not user_id or row.get("user_id") == user_id)
                and (not api_key_id or row.get("api_key_id") == api_key_id)
            ]
            return rows[:limit]

    def get_rate_limit_config(self) -> dict[str, Any] | None:
        with self._lock:
            if self.rate_limit_config is None:
                return None
            return dict(self.rate_limit_config)

    def upsert_rate_limit_config(
        self,
        *,
        enabled: bool,
        global_rpm: int,
        per_user_rpm: int,
        max_concurrent: int,
        updated_by: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            record = {
                "id": "default",
                "enabled": bool(enabled),
                "global_rpm": int(global_rpm),
                "per_user_rpm": int(per_user_rpm),
                "max_concurrent": int(max_concurrent),
                "updated_at": _utc_now_iso(),
                "updated_by": updated_by,
            }
            self.rate_limit_config = record
            return dict(record)
