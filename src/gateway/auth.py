"""Authentication, hashing, JWT/TOTP verification, and Resend email services."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import hmac
import html as html_lib
import logging
import math
import secrets
import threading
import time
from typing import Any, Callable, Protocol

from fastapi import Depends, HTTPException, Request, status
import jwt
import resend
from supabase import Client, create_client

from gateway.config import Settings, redact_text

logger = logging.getLogger("gateway.auth")


def hash_token(raw: str) -> str:
    """Compute the lowercase SHA-256 hex digest of a raw token or API key.

    Args:
        raw: Plaintext invite token, reset token, or gateway API key.

    Returns:
        64-character lowercase hexadecimal SHA-256 digest.
    """
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_invite_token() -> str:
    """Generate a cryptographically random URL-safe invite token."""
    return secrets.token_urlsafe(32)


def generate_gateway_api_key() -> tuple[str, str, str]:
    """Generate a personal gateway API key, its display prefix, and SHA-256 hash.

    Returns:
        Tuple of `(raw_key, key_prefix, key_hash)` where `raw_key` is shown to
        the user once and only `key_prefix` + `key_hash` are persisted.
    """
    raw = f"gw_{secrets.token_urlsafe(32)}"
    prefix = raw[:10]
    key_hash = hash_token(raw)
    return raw, prefix, key_hash


def verify_admin_secret(provided: str | None, expected: str) -> bool:
    """Perform constant-time verification of the `X-Admin-Secret` header.

    Args:
        provided: Secret header supplied by the caller.
        expected: Configured `ADMIN_SECRET` value.

    Returns:
        `True` if both are non-empty and match in constant time; `False` otherwise.
    """
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


class EmailSender(Protocol):
    """Protocol for sending transactional emails."""

    def send_invite(
        self, *, to_email: str, signup_url: str, expires_at: str
    ) -> None:
        """Send an invitation email containing the single-use signup link."""
        ...

    def send_password_reset(
        self, *, to_email: str, reset_url: str, expires_at: str
    ) -> None:
        """Send a password reset email containing the single-use reset link."""
        ...

    def send_snapshot_report(
        self,
        *,
        to_email: str,
        subject: str,
        html: str,
        attachments: list[dict[str, Any]],
    ) -> None:
        """Send a formatted snapshot report email with CSV attachments."""
        ...


class ResendEmailSender:
    """Resend-backed invite email sender."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send_invite(
        self, *, to_email: str, signup_url: str, expires_at: str
    ) -> None:
        api_key = self._settings.resend_api_key.get_secret_value().strip()
        from_email = self._settings.resend_from_email.strip()
        if not api_key or not from_email:
            raise RuntimeError(
                "RESEND_API_KEY and RESEND_FROM_EMAIL must be configured."
            )
        resend.api_key = api_key
        safe_url = html_lib.escape(signup_url, quote=True)
        safe_exp = html_lib.escape(expires_at, quote=True)
        html = (
            "<p>You have been invited to the LLM Inference Gateway.</p>"
            f'<p><a href="{safe_url}">Click here to create your account</a></p>'
            f"<p>This single-use link expires at {safe_exp}.</p>"
        )
        try:
            resend.Emails.send(
                {
                    "from": from_email,
                    "to": [to_email],
                    "subject": "Your LLM Inference Gateway Invite",
                    "html": html,
                }
            )
        except Exception as exc:
            logger.error(
                "Failed to send invite email: %s",
                redact_text(str(exc), self._settings),
            )
            raise

    def send_password_reset(
        self, *, to_email: str, reset_url: str, expires_at: str
    ) -> None:
        api_key = self._settings.resend_api_key.get_secret_value().strip()
        from_email = self._settings.resend_from_email.strip()
        if not api_key or not from_email:
            raise RuntimeError(
                "RESEND_API_KEY and RESEND_FROM_EMAIL must be configured."
            )
        resend.api_key = api_key
        safe_url = html_lib.escape(reset_url, quote=True)
        safe_exp = html_lib.escape(expires_at, quote=True)
        html = (
            "<p>A password reset was requested for your LLM Inference Gateway account.</p>"
            f'<p><a href="{safe_url}">Click here to reset your password</a></p>'
            f"<p>This single-use link expires at {safe_exp}.</p>"
        )
        try:
            resend.Emails.send(
                {
                    "from": from_email,
                    "to": [to_email],
                    "subject": "Reset your LLM Inference Gateway password",
                    "html": html,
                }
            )
        except Exception as exc:
            logger.error(
                "Failed to send password reset email: %s",
                redact_text(str(exc), self._settings),
            )
            raise

    def send_snapshot_report(
        self,
        *,
        to_email: str,
        subject: str,
        html: str,
        attachments: list[dict[str, Any]],
    ) -> None:
        api_key = self._settings.resend_api_key.get_secret_value().strip()
        from_email = self._settings.resend_from_email.strip()
        if not api_key or not from_email:
            raise RuntimeError(
                "RESEND_API_KEY and RESEND_FROM_EMAIL must be configured."
            )
        resend.api_key = api_key
        try:
            resend.Emails.send(
                {
                    "from": from_email,
                    "to": [to_email],
                    "subject": subject,
                    "html": html,
                    "attachments": attachments,
                }
            )
        except Exception as exc:
            logger.error(
                "Failed to send snapshot report email: %s",
                redact_text(str(exc), self._settings),
            )
            raise


class AuthService(Protocol):
    """Protocol wrapping Supabase Auth signup, login, and TOTP MFA operations."""

    def sign_up(self, *, email: str, password: str) -> dict[str, Any]:
        """Create a new user account."""
        ...

    def sign_in_with_password(self, *, email: str, password: str) -> dict[str, Any]:
        """Sign in with email and password."""
        ...

    def mfa_enroll(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        friendly_name: str,
    ) -> dict[str, Any]:
        """Enroll a new TOTP factor for the authenticated user."""
        ...

    def mfa_challenge(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        factor_id: str,
    ) -> dict[str, Any]:
        """Create a TOTP challenge for an enrolled factor."""
        ...

    def mfa_verify(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        factor_id: str,
        challenge_id: str,
        code: str,
    ) -> dict[str, Any]:
        """Verify a TOTP code and upgrade the session to AAL2."""
        ...

    def find_user_id_by_email(self, *, email: str) -> str | None:
        """Look up a user ID by email via admin API."""
        ...

    def update_user_password(self, *, user_id: str, new_password: str) -> None:
        """Update a user's password via admin API."""
        ...


class SupabaseAuthService:
    """Supabase Auth client wrapper using ephemeral per-call clients for MFA."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _new_client(self) -> Client:
        url = self._settings.supabase_url.strip()
        client_key = self._settings.resolved_supabase_client_key()
        if not url or not client_key:
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY (or SUPABASE_SECRET_KEY) must be configured."
            )
        return create_client(url, client_key)

    def _new_authed_client(
        self, access_token: str, refresh_token: str | None
    ) -> Client:
        client = self._new_client()
        client.auth.set_session(access_token, refresh_token or "")
        return client

    def _new_admin_client(self) -> Client:
        url = self._settings.supabase_url.strip()
        service_key = self._settings.resolved_supabase_secret_key()
        if not url or not service_key:
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_SECRET_KEY must be configured."
            )
        return create_client(url, service_key)

    def sign_up(self, *, email: str, password: str) -> dict[str, Any]:
        client = self._new_client()
        try:
            response = client.auth.sign_up({"email": email, "password": password})
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning(
                "Supabase sign_up failed: %s",
                redact_text(str(exc), self._settings),
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unable to create user account",
            ) from exc
        user = getattr(response, "user", None)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Supabase signup did not return a user",
            )
        return {
            "user_id": str(user.id),
            "email": getattr(user, "email", email) or email,
        }

    def sign_in_with_password(self, *, email: str, password: str) -> dict[str, Any]:
        client = self._new_client()
        try:
            response = client.auth.sign_in_with_password(
                {"email": email, "password": password}
            )
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning(
                "Supabase sign_in_with_password failed: %s",
                redact_text(str(exc), self._settings),
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            ) from exc
        session = getattr(response, "session", None)
        user = getattr(response, "user", None)
        if session is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )
        raw_factors = getattr(user, "factors", None) or []
        factors: list[dict[str, Any]] = []
        for factor in raw_factors:
            if isinstance(factor, dict):
                factors.append(factor)
            else:
                factors.append(
                    {
                        "id": getattr(factor, "id", ""),
                        "friendly_name": getattr(factor, "friendly_name", None),
                        "factor_type": getattr(factor, "factor_type", "totp"),
                        "status": getattr(factor, "status", "unverified"),
                    }
                )
        verified_factors = [f for f in factors if f.get("status") == "verified"]
        aal = getattr(session, "aal", None)
        if not aal:
            try:
                decoded = jwt.decode(
                    session.access_token,
                    options={"verify_signature": False},
                )
                aal = str(decoded.get("aal", "aal1"))
            except Exception:
                aal = "aal1"
        return {
            "access_token": session.access_token,
            "refresh_token": session.refresh_token or "",
            "aal": aal,
            "mfa_enrolled": bool(verified_factors),
            "factors": factors,
        }

    def mfa_enroll(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        friendly_name: str,
    ) -> dict[str, Any]:
        client = self._new_authed_client(access_token, refresh_token)
        try:
            response = client.auth.mfa.enroll(
                {"factor_type": "totp", "friendly_name": friendly_name}
            )
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning(
                "Supabase mfa_enroll failed: %s",
                redact_text(str(exc), self._settings),
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unable to enroll 2FA TOTP",
            ) from exc
        totp = getattr(response, "totp", None)
        return {
            "factor_id": str(getattr(response, "id", "")),
            "qr_code": str(getattr(totp, "qr_code", "")),
            "secret": str(getattr(totp, "secret", "")),
            "uri": str(getattr(totp, "uri", "")),
        }

    def mfa_challenge(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        factor_id: str,
    ) -> dict[str, Any]:
        client = self._new_authed_client(access_token, refresh_token)
        try:
            response = client.auth.mfa.challenge({"factor_id": factor_id})
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning(
                "Supabase mfa_challenge failed: %s",
                redact_text(str(exc), self._settings),
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unable to create 2FA challenge",
            ) from exc
        return {
            "challenge_id": str(getattr(response, "id", "")),
            "expires_at": getattr(response, "expires_at", None),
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
        client = self._new_authed_client(access_token, refresh_token)
        try:
            response = client.auth.mfa.verify(
                {
                    "factor_id": factor_id,
                    "challenge_id": challenge_id,
                    "code": code,
                }
            )
        except HTTPException:
            raise
        except Exception as exc:
            msg = str(exc)
            if "ip addresses mismatch" in msg.lower():
                logger.warning(
                    "Supabase mfa_verify IP mismatch; re-challenging on same client"
                )
                try:
                    fresh = client.auth.mfa.challenge({"factor_id": factor_id})
                    fresh_id = str(getattr(fresh, "id", ""))
                    response = client.auth.mfa.verify(
                        {
                            "factor_id": factor_id,
                            "challenge_id": fresh_id,
                            "code": code,
                        }
                    )
                except HTTPException:
                    raise
                except Exception as retry_exc:
                    logger.warning(
                        "Supabase mfa_verify retry failed: %s",
                        redact_text(str(retry_exc), self._settings),
                    )
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Invalid or expired 2FA TOTP code",
                    ) from retry_exc
            else:
                logger.warning(
                    "Supabase mfa_verify failed: %s",
                    redact_text(msg, self._settings),
                )
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid or expired 2FA TOTP code",
                ) from exc
        return {
            "access_token": str(getattr(response, "access_token", "")),
            "refresh_token": str(getattr(response, "refresh_token", "")),
            "aal": "aal2",
        }

    def find_user_id_by_email(self, *, email: str) -> str | None:
        normalized = email.strip().lower()
        client = self._new_admin_client()
        response = client.auth.admin.list_users(page=1, per_page=1000)
        users = response if isinstance(response, list) else getattr(response, "users", []) or []
        for user in users:
            user_email = str(getattr(user, "email", "") or "").strip().lower()
            if user_email == normalized:
                return str(user.id)
        return None

    def update_user_password(self, *, user_id: str, new_password: str) -> None:
        client = self._new_admin_client()
        client.auth.admin.update_user_by_id(user_id, {"password": new_password})


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified Supabase JWT identity."""

    user_id: str
    email: str | None
    aal: str
    access_token: str = ""


@lru_cache(maxsize=8)
def _get_jwks_client(jwks_url: str) -> jwt.PyJWKClient:
    """Return a cached PyJWKClient for a Supabase project's JWKS endpoint."""
    return jwt.PyJWKClient(jwks_url, cache_keys=True)


def decode_supabase_jwt(token: str, settings: Settings) -> AuthenticatedUser:
    """Validate a Supabase JWT via JWKS (ES256/RS256) or legacy HS256 secret.

    Args:
        token: Raw Bearer JWT string.
        settings: Application `Settings` containing `supabase_url` and/or
            legacy `supabase_jwt_secret`.

    Returns:
        `AuthenticatedUser` populated with `user_id`, `email`, and `aal`.

    Raises:
        HTTPException: With status `401` if verification is unconfigured, the
            signature/audience is invalid, or the `sub` claim is missing.
    """
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    alg = str(header.get("alg", "")).upper()
    secret = settings.supabase_jwt_secret.get_secret_value().strip()
    supabase_url = settings.supabase_url.strip().rstrip("/")

    try:
        if alg == "HS256":
            if not secret:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="JWT verification is not configured",
                )
            payload = jwt.decode(
                token,
                secret,
                algorithms=["HS256"],
                audience="authenticated",
            )
        elif supabase_url:
            jwks_url = f"{supabase_url}/auth/v1/.well-known/jwks.json"
            signing_key = _get_jwks_client(jwks_url).get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=["ES256", "RS256"],
                audience="authenticated",
            )
        elif secret:
            payload = jwt.decode(
                token,
                secret,
                algorithms=["HS256"],
                audience="authenticated",
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="JWT verification is not configured",
            )
    except HTTPException:
        raise
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    sub = payload.get("sub")
    if not sub or not isinstance(sub, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing subject",
        )

    return AuthenticatedUser(
        user_id=sub,
        email=payload.get("email"),
        aal=str(payload.get("aal", "aal1")),
        access_token=token,
    )


def _extract_bearer_token(request: Request) -> str:
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header",
        )
    parts = auth_header.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Authorization header format",
        )
    return parts[1].strip()


def get_current_user_any_aal(request: Request) -> AuthenticatedUser:
    """FastAPI dependency validating a Supabase JWT at any AAL (aal1 or aal2)."""
    token = _extract_bearer_token(request)
    return decode_supabase_jwt(token, request.app.state.settings)


def get_current_user(
    user: AuthenticatedUser = Depends(get_current_user_any_aal),
) -> AuthenticatedUser:
    """FastAPI dependency requiring an AAL2 (2FA TOTP verified) Supabase JWT.

    Args:
        user: Verified user extracted from the Bearer JWT.

    Returns:
        The authenticated AAL2 user.

    Raises:
        HTTPException: With status `403` if `user.aal != "aal2"`.
    """
    if user.aal != "aal2":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="2FA TOTP verification (AAL2) required",
        )
    return user


def authenticate_api_key(request: Request) -> dict[str, Any]:
    """FastAPI dependency authenticating a personal gateway Bearer API key."""
    raw_key = _extract_bearer_token(request)
    key_hash = hash_token(raw_key)
    record = request.app.state.store.get_active_api_key_by_hash(key_hash)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked API key",
        )
    return record


@dataclass(frozen=True)
class RateLimitResult:
    """Result metadata for a sliding-window rate-limit check or peek."""

    allowed: bool
    limit: int
    remaining: int
    reset_after: int
    retry_after: int
    scope: str = ""


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter with atomic multi-key checks."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}
        self._bucket_windows: dict[str, float] = {}
        self._calls = 0

    def _prune_stale_locked(self, now: float, default_window: float) -> None:
        stale_keys: list[str] = []
        for k, bucket in self._buckets.items():
            win = self._bucket_windows.get(k, default_window)
            cutoff = now - win
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if not bucket:
                stale_keys.append(k)
        for k in stale_keys:
            self._buckets.pop(k, None)
            self._bucket_windows.pop(k, None)

    def check(self, key: str, *, limit: int, window_seconds: float) -> bool:
        """Check whether a caller key is within its sliding-window rate limit.

        Args:
            key: Scoped rate-limit bucket key (e.g., `login:<ip>`).
            limit: Maximum allowed requests within `window_seconds`.
            window_seconds: Sliding window duration in seconds.

        Returns:
            `True` if allowed (and records the hit); `False` if rate-limited.
        """
        return self.check_many([(key, limit)], window_seconds=window_seconds).allowed

    def check_many(
        self, checks: list[tuple[str, int]], *, window_seconds: float
    ) -> RateLimitResult:
        """Atomically check multiple `(bucket_key, limit)` pairs and record hits only if all pass."""
        if not checks:
            return RateLimitResult(
                allowed=True,
                limit=0,
                remaining=0,
                reset_after=0,
                retry_after=0,
                scope="",
            )

        with self._lock:
            now = self._clock()
            self._calls += 1
            if self._calls % 256 == 0:
                self._prune_stale_locked(now, window_seconds)

            cutoff = now - window_seconds
            for bucket_key, limit in checks:
                bucket = self._buckets.get(bucket_key)
                if bucket is not None:
                    while bucket and bucket[0] <= cutoff:
                        bucket.popleft()
                    if not bucket:
                        self._buckets.pop(bucket_key, None)
                        self._bucket_windows.pop(bucket_key, None)
                        bucket = None
                count = len(bucket) if bucket is not None else 0
                if count >= limit:
                    oldest = bucket[0] if bucket else now
                    wait_s = max(1, math.ceil(oldest + window_seconds - now))
                    return RateLimitResult(
                        allowed=False,
                        limit=limit,
                        remaining=0,
                        reset_after=wait_s,
                        retry_after=wait_s,
                        scope=bucket_key,
                    )

            for bucket_key, _limit in checks:
                bucket = self._buckets.setdefault(bucket_key, deque())
                self._bucket_windows[bucket_key] = window_seconds
                bucket.append(now)

            tightest_result: RateLimitResult | None = None
            for bucket_key, limit in checks:
                bucket = self._buckets[bucket_key]
                rem = max(0, limit - len(bucket))
                reset_s = max(1, math.ceil(bucket[0] + window_seconds - now))
                candidate = RateLimitResult(
                    allowed=True,
                    limit=limit,
                    remaining=rem,
                    reset_after=reset_s,
                    retry_after=0,
                    scope=bucket_key,
                )
                if tightest_result is None or candidate.remaining < tightest_result.remaining:
                    tightest_result = candidate

            assert tightest_result is not None
            return tightest_result

    def peek(self, key: str, *, limit: int, window_seconds: float) -> RateLimitResult:
        """Inspect current sliding-window usage for a key without recording a hit."""
        with self._lock:
            now = self._clock()
            cutoff = now - window_seconds
            bucket = self._buckets.get(key)
            if bucket is not None:
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                if not bucket:
                    self._buckets.pop(key, None)
                    self._bucket_windows.pop(key, None)
                    bucket = None
            count = len(bucket) if bucket is not None else 0
            remaining = max(0, limit - count)
            reset_after = (
                max(1, math.ceil(bucket[0] + window_seconds - now))
                if bucket
                else max(1, math.ceil(window_seconds))
            )
            allowed = count < limit
            return RateLimitResult(
                allowed=allowed,
                limit=limit,
                remaining=remaining,
                reset_after=reset_after,
                retry_after=0 if allowed else reset_after,
                scope=key,
            )
