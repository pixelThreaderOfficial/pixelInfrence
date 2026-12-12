"""Pydantic request and response schemas for OpenAI-compatible chat completions."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ProviderName = Literal["groq", "gemini", "nvidia"]


class ChatMessage(BaseModel):
    """Single conversation message in OpenAI chat format."""

    role: Literal["system", "user", "assistant"]
    content: str


class ChatCompletionRequest(BaseModel):
    """Validated request body for POST /v1/chat/completions."""

    messages: list[ChatMessage] = Field(min_length=1)
    model: str | None = None
    provider: ProviderName | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1)
    think: bool = False
    stream: bool = False


class ChatCompletionMessage(BaseModel):
    """Assistant message returned in a completion choice."""

    role: Literal["assistant"] = "assistant"
    content: str


class ChatCompletionChoice(BaseModel):
    """Single completion choice."""

    index: int = 0
    message: ChatCompletionMessage
    finish_reason: str = "stop"


class UsageInfo(BaseModel):
    """Token usage statistics for a completion."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ChatCompletionResponse(BaseModel):
    """OpenAI-compatible non-streaming chat completion response."""

    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    provider: ProviderName
    choices: list[ChatCompletionChoice]
    usage: UsageInfo
    metrics: dict[str, Any] = Field(default_factory=dict)


class InviteRequest(BaseModel):
    """Admin request to invite a user by email."""

    email: str


class InviteResponse(BaseModel):
    """Response after creating and emailing an invite."""

    status: Literal["sent"] = "sent"
    email: str
    expires_at: str


class SignupRequest(BaseModel):
    """Invite-gated user registration payload."""

    token: str
    email: str
    password: str = Field(min_length=8)


class SignupResponse(BaseModel):
    """Response after invite-validated signup."""

    user_id: str
    email: str
    mfa_required: bool = True


class LoginRequest(BaseModel):
    """Email/password login payload."""

    email: str
    password: str


class LoginResponse(BaseModel):
    """Supabase session tokens and MFA enrollment status."""

    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    aal: str
    mfa_enrolled: bool
    factors: list[dict[str, Any]]
    must_reset_password: bool = False
    email: str | None = None


class UiInviteRequest(BaseModel):
    """Authenticated console request to auto-confirm and invite a user."""

    email: str


class UiInviteResponse(BaseModel):
    """Response after creating and emailing an auto-confirmed user invite."""

    status: Literal["invited"] = "invited"
    email: str
    login_url: str
    email_sent: bool
    message: str


class OnboardingPasswordRequest(BaseModel):
    """Forced first-login password update payload."""

    new_password: str = Field(min_length=8)


class SupabaseSessionRequest(BaseModel):
    """Implicit-flow Supabase invite/recovery redirect tokens from URL hash."""

    access_token: str
    refresh_token: str = ""
    type: str | None = None


class SupabaseCallbackRequest(BaseModel):
    """OTP/PKCE token-hash verification payload from Supabase email redirect."""

    token_hash: str
    type: str = "invite"


class MFAEnrollRequest(BaseModel):
    """TOTP factor enrollment payload."""

    friendly_name: str = "Gateway TOTP"


class MFAEnrollResponse(BaseModel):
    """TOTP enrollment details including QR code and secret."""

    factor_id: str
    qr_code: str
    secret: str
    uri: str


class MFAChallengeRequest(BaseModel):
    """Request to initiate an MFA challenge for a factor."""

    factor_id: str


class MFAChallengeResponse(BaseModel):
    """Issued MFA challenge metadata."""

    challenge_id: str
    expires_at: int | str | None = None


class MFAVerifyRequest(BaseModel):
    """TOTP verification payload to upgrade session to AAL2."""

    factor_id: str
    challenge_id: str
    code: str


class MFAVerifyResponse(BaseModel):
    """Upgraded AAL2 session tokens."""

    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    aal: str = "aal2"


class CreateApiKeyRequest(BaseModel):
    """Request to mint a new personal gateway API key."""

    name: str = Field(min_length=1, max_length=100)


class CreateApiKeyResponse(BaseModel):
    """Newly created API key returned once in plaintext."""

    id: str
    name: str
    key_prefix: str
    api_key: str
    created_at: str


class ApiKeyInfo(BaseModel):
    """Non-sensitive API key metadata."""

    id: str
    name: str
    key_prefix: str
    created_at: str
    revoked_at: str | None = None
    last_used_at: str | None = None


class ListApiKeysResponse(BaseModel):
    """List of API keys belonging to the authenticated user."""

    keys: list[ApiKeyInfo]


class ForgotPasswordRequest(BaseModel):
    """Request to initiate a password reset email."""

    email: str


class ForgotPasswordResponse(BaseModel):
    """Non-enumerating response for password reset initiation."""

    status: Literal["ok"] = "ok"
    message: str = (
        "If an account exists for that email, a password reset link has been sent."
    )


class ResetPasswordRequest(BaseModel):
    """Password reset payload using a single-use reset token."""

    token: str
    new_password: str = Field(min_length=8)


class ResetPasswordResponse(BaseModel):
    """Response after successfully resetting a user's password."""

    status: Literal["reset"] = "reset"
    message: str = "Password has been updated. You can now sign in."


class RateLimitConfigResponse(BaseModel):
    """Active rate-limit and concurrency configuration."""

    enabled: bool
    global_rpm: int = Field(ge=1, le=100000)
    per_user_rpm: int = Field(ge=1, le=100000)
    max_concurrent: int = Field(ge=1, le=10000)
    updated_at: str | None = None


class UpdateRateLimitConfigRequest(BaseModel):
    """Payload to update rate-limit and concurrency settings."""

    enabled: bool
    global_rpm: int = Field(ge=1, le=100000)
    per_user_rpm: int = Field(ge=1, le=100000)
    max_concurrent: int = Field(ge=1, le=10000)
