"""Structured documentation payload builder for the AAL2-protected /docs portal."""

from __future__ import annotations

from typing import Any

from gateway.config import Settings

_PROVIDER_META: tuple[tuple[str, str, str], ...] = (
    ("groq", "Groq", "ChatGroq"),
    ("gemini", "Google Gemini", "ChatGoogleGenerativeAI"),
    ("nvidia", "NVIDIA Nemotron", "ChatNVIDIA"),
)


def _build_provider_catalog(
    settings: Settings,
    key_slots: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Build non-secret provider metadata and live key-slot counts."""
    providers: list[dict[str, Any]] = []
    for provider_id, display_name, langchain_class in _PROVIDER_META:
        slots = key_slots.get(provider_id, [])
        active_keys = sum(1 for slot in slots if slot.get("status") == "active")
        cooldown_keys = sum(1 for slot in slots if slot.get("status") == "cooldown")
        providers.append(
            {
                "id": provider_id,
                "name": display_name,
                "langchain_class": langchain_class,
                "default_model": settings.default_model_for(provider_id),
                "models": settings.provider_models_for(provider_id),
                "active_keys": active_keys,
                "cooldown_keys": cooldown_keys,
            }
        )
    return providers


def _examples_completions(base_url: str, default_model: str) -> dict[str, str]:
    return {
        "curl": (
            f"curl -X POST \"{base_url}/v1/chat/completions\" \\\n"
            f"  -H \"Authorization: Bearer gw_your_personal_api_key\" \\\n"
            f"  -H \"Content-Type: application/json\" \\\n"
            f"  -d '{{\n"
            f"    \"model\": \"{default_model}\",\n"
            f"    \"messages\": [\n"
            f"      {{\"role\": \"system\", \"content\": \"You are a concise assistant.\"}},\n"
            f"      {{\"role\": \"user\", \"content\": \"Explain round-robin key rotation in two sentences.\"}}\n"
            f"    ],\n"
            f"    \"temperature\": 0.2,\n"
            f"    \"max_tokens\": 256,\n"
            f"    \"think\": false\n"
            f"  }}'"
        ),
        "python_httpx": (
            "import httpx\n\n"
            f"base_url = \"{base_url}\"\n"
            "api_key = \"gw_your_personal_api_key\"\n\n"
            "with httpx.Client(base_url=base_url, timeout=60.0) as client:\n"
            "    resp = client.post(\n"
            "        \"/v1/chat/completions\",\n"
            "        headers={\"Authorization\": f\"Bearer {api_key}\"},\n"
            "        json={\n"
            f"            \"model\": \"{default_model}\",\n"
            "            \"messages\": [\n"
            "                {\"role\": \"user\", \"content\": \"Summarize the gateway routing flow.\"}\n"
            "            ],\n"
            "            \"temperature\": 0.2,\n"
            "            \"think\": False,\n"
            "        },\n"
            "    )\n"
            "    resp.raise_for_status()\n"
            "    data = resp.json()\n"
            "    print(data[\"provider\"], data[\"model\"], data[\"choices\"][0][\"message\"][\"content\"])"
        ),
        "python_langchain": (
            "from langchain_openai import ChatOpenAI\n\n"
            "llm = ChatOpenAI(\n"
            f"    base_url=\"{base_url}/v1\",\n"
            "    api_key=\"gw_your_personal_api_key\",\n"
            f"    model=\"{default_model}\",\n"
            "    temperature=0.2,\n"
            ")\n\n"
            "reply = llm.invoke(\"Give me three bullet points on TOTP 2FA.\")\n"
            "print(reply.content)"
        ),
        "javascript_fetch": (
            f"const response = await fetch(\"{base_url}/v1/chat/completions\", {{\n"
            "  method: \"POST\",\n"
            "  headers: {\n"
            "    \"Authorization\": \"Bearer gw_your_personal_api_key\",\n"
            "    \"Content-Type\": \"application/json\",\n"
            "  },\n"
            "  body: JSON.stringify({\n"
            f"    model: \"{default_model}\",\n"
            "    messages: [{ role: \"user\", content: \"Hello from fetch!\" }],\n"
            "    temperature: 0.2,\n"
            "    think: false,\n"
            "  }),\n"
            "});\n\n"
            "if (!response.ok) {\n"
            "  throw new Error(`Gateway error ${response.status}`);\n"
            "}\n"
            "const payload = await response.json();\n"
            "console.log(payload.choices[0].message.content);"
        ),
    }


def _examples_auth(base_url: str) -> dict[str, str]:
    return {
        "curl": (
            "# 1. Sign in to obtain an AAL1 JWT and MFA factor list\n"
            f"curl -X POST \"{base_url}/auth/login\" \\\n"
            "  -H \"Content-Type: application/json\" \\\n"
            "  -d '{\"email\": \"user@example.com\", \"password\": \"your-password\"}'\n\n"
            "# 2. Create a TOTP challenge and verify the 6-digit code to upgrade to AAL2\n"
            f"curl -X POST \"{base_url}/auth/mfa/verify\" \\\n"
            "  -H \"Authorization: Bearer <aal1_access_token>\" \\\n"
            "  -H \"Content-Type: application/json\" \\\n"
            "  -d '{\"factor_id\": \"<factor_id>\", \"challenge_id\": \"<challenge_id>\", \"code\": \"123456\"}'"
        ),
        "python_httpx": (
            "import httpx\n\n"
            f"with httpx.Client(base_url=\"{base_url}\", timeout=30.0) as client:\n"
            "    login = client.post(\n"
            "        \"/auth/login\",\n"
            "        json={\"email\": \"user@example.com\", \"password\": \"your-password\"},\n"
            "    ).json()\n"
            "    headers = {\"Authorization\": f\"Bearer {login['access_token']}\"}\n"
            "    factor_id = login[\"factors\"][0][\"id\"]\n"
            "    challenge = client.post(\"/auth/mfa/challenge\", headers=headers, json={\"factor_id\": factor_id}).json()\n"
            "    verified = client.post(\n"
            "        \"/auth/mfa/verify\",\n"
            "        headers=headers,\n"
            "        json={\"factor_id\": factor_id, \"challenge_id\": challenge[\"challenge_id\"], \"code\": \"123456\"},\n"
            "    ).json()\n"
            "    aal2_token = verified[\"access_token\"]"
        ),
        "python_langchain": (
            "# LangChain clients authenticate with personal gw_... API keys created after AAL2 login.\n"
            "import httpx\n"
            "from langchain_openai import ChatOpenAI\n\n"
            f"key_resp = httpx.post(\"{base_url}/keys\", headers={{\"Authorization\": \"Bearer <aal2_jwt>\"}}, json={{\"name\": \"langchain-local\"}}).json()\n"
            f"llm = ChatOpenAI(base_url=\"{base_url}/v1\", api_key=key_resp[\"api_key\"])"
        ),
        "javascript_fetch": (
            f"const loginRes = await fetch(\"{base_url}/auth/login\", {{\n"
            "  method: \"POST\",\n"
            "  headers: { \"Content-Type\": \"application/json\" },\n"
            "  body: JSON.stringify({ email: \"user@example.com\", password: \"your-password\" }),\n"
            "});\n"
            "const session = await loginRes.json();\n"
            "const factorId = session.factors[0].id;\n"
            f"const challenge = await fetch(\"{base_url}/auth/mfa/challenge\", {{\n"
            "  method: \"POST\",\n"
            "  headers: {\n"
            "    \"Authorization\": `Bearer ${session.access_token}`,\n"
            "    \"Content-Type\": \"application/json\",\n"
            "  },\n"
            "  body: JSON.stringify({ factor_id: factorId }),\n"
            "}).then((r) => r.json());"
        ),
    }


def _examples_keys(base_url: str) -> dict[str, str]:
    return {
        "curl": (
            "# Mint a new personal API key (AAL2 JWT required)\n"
            f"curl -X POST \"{base_url}/keys\" \\\n"
            "  -H \"Authorization: Bearer <aal2_access_token>\" \\\n"
            "  -H \"Content-Type: application/json\" \\\n"
            "  -d '{\"name\": \"cursor-cli\"}'\n\n"
            "# List and revoke keys\n"
            f"curl \"{base_url}/keys\" -H \"Authorization: Bearer <aal2_access_token>\"\n"
            f"curl -X DELETE \"{base_url}/keys/<key_id>\" -H \"Authorization: Bearer <aal2_access_token>\""
        ),
        "python_httpx": (
            "import httpx\n\n"
            "headers = {\"Authorization\": \"Bearer <aal2_access_token>\"}\n"
            f"with httpx.Client(base_url=\"{base_url}\", headers=headers) as client:\n"
            "    created = client.post(\"/keys\", json={\"name\": \"ci-runner\"}).json()\n"
            "    plaintext_key = created[\"api_key\"]  # Shown once\n"
            "    keys = client.get(\"/keys\").json()[\"keys\"]\n"
            "    client.delete(f\"/keys/{created['id']}\")"
        ),
        "python_langchain": (
            "from langchain_openai import ChatOpenAI\n\n"
            "# Pass the one-time plaintext gw_... key returned by POST /keys\n"
            "llm = ChatOpenAI(\n"
            f"    base_url=\"{base_url}/v1\",\n"
            "    api_key=\"gw_your_personal_api_key\",\n"
            ")"
        ),
        "javascript_fetch": (
            f"const created = await fetch(\"{base_url}/keys\", {{\n"
            "  method: \"POST\",\n"
            "  headers: {\n"
            "    \"Authorization\": \"Bearer <aal2_access_token>\",\n"
            "    \"Content-Type\": \"application/json\",\n"
            "  },\n"
            "  body: JSON.stringify({ name: \"web-client\" }),\n"
            "}).then((r) => r.json());\n"
            "console.log(\"Save once:\", created.api_key);"
        ),
    }


def _examples_providers(base_url: str) -> dict[str, str]:
    return {
        "curl": (
            "# Target a specific provider and model explicitly\n"
            f"curl -X POST \"{base_url}/v1/chat/completions\" \\\n"
            "  -H \"Authorization: Bearer gw_your_personal_api_key\" \\\n"
            "  -H \"Content-Type: application/json\" \\\n"
            "  -d '{\n"
            "    \"provider\": \"gemini\",\n"
            "    \"model\": \"gemini-2.5-flash\",\n"
            "    \"messages\": [{\"role\": \"user\", \"content\": \"Hello Gemini\"}]\n"
            "  }'"
        ),
        "python_httpx": (
            "import httpx\n\n"
            f"resp = httpx.post(\n"
            f"    \"{base_url}/v1/chat/completions\",\n"
            "    headers={\"Authorization\": \"Bearer gw_your_personal_api_key\"},\n"
            "    json={\n"
            "        \"provider\": \"nvidia\",\n"
            "        \"messages\": [{\"role\": \"user\", \"content\": \"Compare Nemotron vs Llama.\"}],\n"
            "    },\n"
            ")\n"
            "print(resp.json()[\"provider\"], resp.json()[\"model\"])"
        ),
        "python_langchain": (
            "from langchain_openai import ChatOpenAI\n\n"
            "# Pass provider routing via extra_body when targeting a specific backend\n"
            "llm = ChatOpenAI(\n"
            f"    base_url=\"{base_url}/v1\",\n"
            "    api_key=\"gw_your_personal_api_key\",\n"
            "    model=\"llama-3.3-70b-versatile\",\n"
            "    extra_body={\"provider\": \"groq\"},\n"
            ")"
        ),
        "javascript_fetch": (
            f"const res = await fetch(\"{base_url}/v1/chat/completions\", {{\n"
            "  method: \"POST\",\n"
            "  headers: {\n"
            "    \"Authorization\": \"Bearer gw_your_personal_api_key\",\n"
            "    \"Content-Type\": \"application/json\",\n"
            "  },\n"
            "  body: JSON.stringify({\n"
            "    provider: \"groq\",\n"
            "    messages: [{ role: \"user\", content: \"Ping Groq pool\" }],\n"
            "  }),\n"
            "});"
        ),
    }


def _examples_operations(base_url: str) -> dict[str, str]:
    return {
        "curl": (
            "# Public liveness probe\n"
            f"curl \"{base_url}/health\"\n\n"
            "# AAL2-protected usage snapshot & debug overview\n"
            f"curl \"{base_url}/snapshot/data\" -H \"Authorization: Bearer <aal2_access_token>\"\n"
            f"curl \"{base_url}/debug/overview\" -H \"Authorization: Bearer <aal2_access_token>\""
        ),
        "python_httpx": (
            "import httpx\n\n"
            f"with httpx.Client(base_url=\"{base_url}\") as client:\n"
            "    health = client.get(\"/health\").json()\n"
            "    snap = client.get(\"/snapshot/data\", headers={\"Authorization\": \"Bearer <aal2_access_token>\"}).json()\n"
            "    print(health[\"providers\"], snap[\"usage\"][\"totals\"])"
        ),
        "python_langchain": (
            "# Operational consoles are REST/HTML endpoints; inspect /health before batch runs.\n"
            "import httpx\n"
            f"status = httpx.get(\"{base_url}/health\").json()\n"
            "assert status[\"status\"] == \"ok\""
        ),
        "javascript_fetch": (
            f"const health = await fetch(\"{base_url}/health\").then((r) => r.json());\n"
            f"const snapshot = await fetch(\"{base_url}/snapshot/data\", {{\n"
            "  headers: { \"Authorization\": \"Bearer <aal2_access_token>\" },\n"
            "}).then((r) => r.json());\n"
            "console.log(health, snapshot.usage.totals);"
        ),
    }


def _examples_deployment(base_url: str) -> dict[str, str]:
    return {
        "curl": (
            "# Build and run the single-container Docker image\n"
            "docker build -t pixelinfrence .\n"
            "docker run -d --name pixelInfrence -p 8000:8000 --env-file .env pixelinfrence\n\n"
            f"# Verify container health\ncurl \"{base_url}/health\""
        ),
        "python_httpx": (
            "# Run locally with uv\n"
            "# uv sync && uv run uvicorn gateway.main:app --host 0.0.0.0 --port 8000"
        ),
        "python_langchain": (
            "# Point any OpenAI-compatible SDK to the deployed container\n"
            f"# base_url = \"{base_url}/v1\""
        ),
        "javascript_fetch": (
            f"// Browser origins must be listed in ALLOWED_ORIGINS or match {base_url}\n"
            f"fetch(\"{base_url}/health\").then((r) => r.json()).then(console.log);"
        ),
    }


def build_docs_payload(
    settings: Settings,
    key_slots: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Return structured, secret-free documentation payload for GET /docs/data."""
    base_url = settings.resolved_base_url()
    providers = _build_provider_catalog(settings, key_slots)
    groq_default = settings.default_model_for("groq")

    sections: list[dict[str, Any]] = [
        {
            "id": "overview",
            "title": "Overview & Architecture",
            "summary": (
                "pixelInfrence is a single-container FastAPI inference gateway built with uv, LangChain, and LangGraph. "
                "It routes non-streaming chat completions across Groq, Google Gemini, and NVIDIA Nemotron with "
                "round-robin API key balancing and automatic cooldown fallback behind invite-only authentication."
            ),
            "guides": [
                {
                    "heading": "How pixelInfrence works",
                    "paragraphs": [
                        (
                            "Instead of hardcoding a single upstream provider SDK or API key inside each client script, "
                            "your applications send standard OpenAI-style requests to POST /v1/chat/completions using a personal gw_... key. "
                            "pixelInfrence authenticates the caller, hands the conversation to a compiled LangGraph StateGraph router, "
                            "and selects an active upstream slot from Groq, Google Gemini, or NVIDIA Nemotron."
                        ),
                        (
                            "Every upstream credential and model list lives strictly on the server inside Pydantic Settings. "
                            "If a provider returns HTTP 429 or a quota error, KeyPoolManager places only that failing slot into "
                            "temporary cooldown and immediately retries the next healthy key or fallback provider within the same request."
                        ),
                    ],
                    "steps": [
                        "Client sends POST /v1/chat/completions with Authorization: Bearer gw_... and a messages array.",
                        "FastAPI validates the SHA-256 hash of the key against Supabase Postgres and updates last_used_at.",
                        "LangGraph router picks the next active (provider, key_index, model) slot via round-robin.",
                        "On upstream 429 or quota exhaustion, the failing slot cools down and LangGraph routes to the next slot.",
                        "Gateway returns a normalized ChatCompletionResponse and logs token usage to usage_logs.",
                    ],
                },
                {
                    "heading": "Two distinct authentication boundaries",
                    "paragraphs": [
                        (
                            "pixelInfrence separates human console access from programmatic model inference. "
                            "Web consoles (/dashboard, /snapshot, /debug, /docs) and key-management endpoints (/keys) require "
                            "a Supabase Auth JWT upgraded to Assurance Level 2 (AAL2) via 6-digit TOTP verification."
                        ),
                        (
                            "Model inference on /v1/chat/completions never accepts user passwords or Supabase JWTs. "
                            "It strictly requires a personal gw_... API key minted from your Dashboard so you can revoke "
                            "individual scripts or environments at any time without rotating your login credentials."
                        ),
                    ],
                },
            ],
            "callouts": [
                {
                    "kind": "info",
                    "title": "Security & Schema Gating",
                    "body": (
                        "Unauthenticated OpenAPI/Swagger routes (/openapi.json, /redoc) are disabled. "
                        "This portal (/docs and /docs/data) requires a Supabase JWT verified with 2FA TOTP (aal2)."
                    ),
                },
                {
                    "kind": "info",
                    "title": "Secret Redaction & Headers",
                    "body": (
                        "All responses include X-Content-Type-Options, X-Frame-Options, Referrer-Policy, and "
                        "Content-Security-Policy headers. Provider keys, Bearer tokens, and gw_ keys are redacted from logs."
                    ),
                },
            ],
            "endpoints": [],
            "tables": [
                {
                    "title": "Core Subsystems",
                    "columns": ["Layer", "Implementation", "Responsibility"],
                    "rows": [
                        ["API & Static UI", "FastAPI + vanilla HTML/JS/CSS", "Serves REST endpoints and /login, /signup, /dashboard, /snapshot, /debug, /docs"],
                        ["Routing Engine", "LangGraph StateGraph + KeyPoolManager", "Selects provider/key slot round-robin, cools down 429/quota errors, falls back"],
                        ["Auth & Storage", "Supabase Auth (JWT + TOTP) + Postgres", "Invite-only signup, AAL2 TOTP enforcement, SHA-256 API keys, usage_logs"],
                        ["Transactional Email", "Resend API", "Sends invite links and single-use password reset emails"],
                    ],
                }
            ],
            "examples": _examples_completions(base_url, groq_default),
        },
        {
            "id": "authentication",
            "title": "Authentication & 2FA TOTP",
            "summary": (
                "Invite-only user lifecycle backed by Supabase Auth. Console routes require an AAL2 JWT "
                "(password + 6-digit TOTP verification), while inference clients use personal gw_ API keys."
            ),
            "guides": [
                {
                    "heading": "Invite-only onboarding and AAL2 enforcement",
                    "paragraphs": [
                        (
                            "Public self-registration is disabled. An administrator issues a single-use invite via "
                            "POST /admin/invite using the X-Admin-Secret header. pixelInfrence stores only the SHA-256 hash "
                            "of the invite token in Postgres and emails a time-limited signup link through Resend."
                        ),
                        (
                            "After completing /auth/signup and signing in with email and password on /auth/login, "
                            "Supabase issues an AAL1 JWT. Every protected console API checks the JWT's aal claim and rejects "
                            "AAL1 tokens with HTTP 403 until you enroll and verify a 6-digit TOTP authenticator factor."
                        ),
                    ],
                    "steps": [
                        "Admin calls POST /admin/invite -> Resend delivers https://<APP_DOMAIN>/signup?token=...",
                        "User submits /auth/signup -> invite token is atomically marked used before creating the Supabase user.",
                        "User signs in via POST /auth/login -> receives AAL1 access_token and enrolled TOTP factor list.",
                        "If no factor is verified yet, /auth/mfa/enroll returns a TOTP QR code and manual base32 secret.",
                        "Client calls /auth/mfa/challenge and /auth/mfa/verify -> Supabase returns an upgraded AAL2 JWT.",
                    ],
                },
            ],
            "callouts": [
                {
                    "kind": "warn",
                    "title": "AAL2 Required for Console & Key Management",
                    "body": (
                        "An AAL1 password-only JWT is rejected with HTTP 403 on /keys, /snapshot/data, "
                        "/debug/*, and /docs/data. Complete /auth/mfa/enroll + /auth/mfa/verify to obtain an AAL2 token."
                    ),
                }
            ],
            "endpoints": [
                {
                    "method": "POST",
                    "path": "/auth/invite",
                    "auth": "Bearer AAL2 JWT",
                    "summary": (
                        "Auto-confirm and provision an invited user from the Dashboard UI with temporary password "
                        "<first 5 chars before '@'>-12345, sending an onboarding link to /login."
                    ),
                    "parameters": [
                        {"name": "email", "type": "string", "required": "yes", "description": "Invitee email address."},
                    ],
                    "response_fields": [
                        {"name": "status", "type": "\"invited\"", "description": "Provisioning status."},
                        {"name": "email", "type": "string", "description": "Invited email address."},
                        {"name": "login_url", "type": "string", "description": "Onboarding /login URL."},
                        {"name": "email_sent", "type": "boolean", "description": "Whether Resend email delivery succeeded."},
                        {"name": "message", "type": "string", "description": "Human-readable status message."},
                    ],
                },
                {
                    "method": "POST",
                    "path": "/auth/onboarding/password",
                    "auth": "Bearer AAL1/AAL2 JWT",
                    "summary": "Set a permanent password on first sign-in or Supabase invite onboarding and clear must_reset_password.",
                    "parameters": [
                        {"name": "new_password", "type": "string", "required": "yes", "description": "New password (min 8 chars, cannot equal temporary default)."},
                    ],
                    "response_fields": [
                        {"name": "access_token", "type": "string", "description": "Fresh session JWT ready for 2FA TOTP enrollment."},
                        {"name": "must_reset_password", "type": "boolean", "description": "Cleared to false."},
                    ],
                },
                {
                    "method": "POST",
                    "path": "/auth/supabase/session",
                    "auth": "Public (rate-limited)",
                    "summary": "Verify Supabase implicit invite callback tokens (#access_token=...&type=invite) for /login onboarding.",
                    "parameters": [
                        {"name": "access_token", "type": "string", "required": "yes", "description": "Access token from URL hash."},
                        {"name": "refresh_token", "type": "string", "required": "no", "description": "Refresh token from URL hash."},
                        {"name": "type", "type": "string", "required": "no", "description": "Supabase redirect flow type (e.g. invite)."},
                    ],
                    "response_fields": [
                        {"name": "must_reset_password", "type": "boolean", "description": "True when invite onboarding requires password setup."},
                        {"name": "mfa_enrolled", "type": "boolean", "description": "Whether a verified TOTP factor already exists."},
                    ],
                },
                {
                    "method": "POST",
                    "path": "/auth/supabase/callback",
                    "auth": "Public (rate-limited)",
                    "summary": "Exchange Supabase OTP token_hash query parameter (?token_hash=...&type=invite) for an onboarding session.",
                    "parameters": [
                        {"name": "token_hash", "type": "string", "required": "yes", "description": "Token hash from Supabase email link."},
                        {"name": "type", "type": "string", "required": "no", "description": "OTP type (defaults to invite)."},
                    ],
                    "response_fields": [
                        {"name": "access_token", "type": "string", "description": "Session JWT."},
                        {"name": "must_reset_password", "type": "boolean", "description": "True when invite onboarding requires password setup."},
                    ],
                },
                {
                    "method": "POST",
                    "path": "/admin/invite",
                    "auth": "X-Admin-Secret header",
                    "summary": "Create a single-use invite token and send an onboarding email via Resend.",
                    "parameters": [
                        {"name": "email", "type": "string", "required": "yes", "description": "Invitee email address."},
                    ],
                    "response_fields": [
                        {"name": "status", "type": "\"sent\"", "description": "Delivery status."},
                        {"name": "email", "type": "string", "description": "Invited email address."},
                        {"name": "expires_at", "type": "ISO-8601", "description": "Invite expiration timestamp."},
                    ],
                },
                {
                    "method": "POST",
                    "path": "/auth/signup",
                    "auth": "Invite token",
                    "summary": "Register a new user account using an unexpired invite token.",
                    "parameters": [
                        {"name": "token", "type": "string", "required": "yes", "description": "Single-use invite token from email."},
                        {"name": "email", "type": "string", "required": "yes", "description": "Must match the invited email."},
                        {"name": "password", "type": "string", "required": "yes", "description": "Minimum 8 characters."},
                    ],
                    "response_fields": [
                        {"name": "user_id", "type": "string", "description": "Supabase user UUID."},
                        {"name": "email", "type": "string", "description": "Registered email."},
                        {"name": "mfa_required", "type": "boolean", "description": "Always true; user must enroll TOTP."},
                    ],
                },
                {
                    "method": "POST",
                    "path": "/auth/login",
                    "auth": "Public (rate-limited)",
                    "summary": "Authenticate with email and password; returns AAL1 tokens and enrolled TOTP factors.",
                    "parameters": [
                        {"name": "email", "type": "string", "required": "yes", "description": "Account email."},
                        {"name": "password", "type": "string", "required": "yes", "description": "Account password."},
                    ],
                    "response_fields": [
                        {"name": "access_token", "type": "string", "description": "Supabase JWT (aal1 until MFA verified)."},
                        {"name": "refresh_token", "type": "string", "description": "Refresh token."},
                        {"name": "aal", "type": "string", "description": "Current assurance level (aal1 or aal2)."},
                        {"name": "mfa_enrolled", "type": "boolean", "description": "True if at least one verified TOTP factor exists."},
                        {"name": "factors", "type": "array", "description": "List of TOTP factor objects."},
                    ],
                },
                {
                    "method": "POST",
                    "path": "/auth/mfa/enroll",
                    "auth": "Bearer JWT (AAL1+)",
                    "summary": "Enroll a new TOTP authenticator factor and return QR code + manual secret.",
                    "parameters": [
                        {"name": "friendly_name", "type": "string", "required": "no", "description": "Label for authenticator app (default: \"Gateway TOTP\")."},
                    ],
                    "response_fields": [
                        {"name": "factor_id", "type": "string", "description": "TOTP factor UUID."},
                        {"name": "qr_code", "type": "string", "description": "SVG or data URI QR code."},
                        {"name": "secret", "type": "string", "description": "Base32 TOTP secret."},
                        {"name": "uri", "type": "string", "description": "otpauth:// URI."},
                    ],
                },
                {
                    "method": "POST",
                    "path": "/auth/mfa/challenge",
                    "auth": "Bearer JWT (AAL1+)",
                    "summary": "Create a TOTP verification challenge for an enrolled factor.",
                    "parameters": [
                        {"name": "factor_id", "type": "string", "required": "yes", "description": "TOTP factor UUID."},
                    ],
                    "response_fields": [
                        {"name": "challenge_id", "type": "string", "description": "Challenge UUID for /auth/mfa/verify."},
                        {"name": "expires_at", "type": "int | string | null", "description": "Challenge expiration."},
                    ],
                },
                {
                    "method": "POST",
                    "path": "/auth/mfa/verify",
                    "auth": "Bearer JWT (AAL1+)",
                    "summary": "Verify a 6-digit TOTP code and upgrade the session to AAL2.",
                    "parameters": [
                        {"name": "factor_id", "type": "string", "required": "yes", "description": "TOTP factor UUID."},
                        {"name": "challenge_id", "type": "string", "required": "yes", "description": "Challenge UUID from /auth/mfa/challenge."},
                        {"name": "code", "type": "string", "required": "yes", "description": "6-digit TOTP code from authenticator."},
                    ],
                    "response_fields": [
                        {"name": "access_token", "type": "string", "description": "Upgraded AAL2 JWT."},
                        {"name": "refresh_token", "type": "string", "description": "Updated refresh token."},
                        {"name": "aal", "type": "\"aal2\"", "description": "Confirmed AAL2 level."},
                    ],
                },
                {
                    "method": "POST",
                    "path": "/auth/forgot-password",
                    "auth": "Public (rate-limited)",
                    "summary": "Send a single-use password reset link via Resend without enumerating accounts.",
                    "parameters": [
                        {"name": "email", "type": "string", "required": "yes", "description": "Account email address."},
                    ],
                    "response_fields": [
                        {"name": "status", "type": "\"ok\"", "description": "Always returns ok."},
                        {"name": "message", "type": "string", "description": "Non-enumerating confirmation message."},
                    ],
                },
                {
                    "method": "POST",
                    "path": "/auth/reset-password",
                    "auth": "Reset token",
                    "summary": "Consume a single-use reset token and update the user's password.",
                    "parameters": [
                        {"name": "token", "type": "string", "required": "yes", "description": "Single-use reset token from email."},
                        {"name": "new_password", "type": "string", "required": "yes", "description": "Minimum 8 characters."},
                    ],
                    "response_fields": [
                        {"name": "status", "type": "\"reset\"", "description": "Confirmation status."},
                        {"name": "message", "type": "string", "description": "Success message."},
                    ],
                },
            ],
            "tables": [],
            "examples": _examples_auth(base_url),
        },
        {
            "id": "api-keys",
            "title": "API Key Management",
            "summary": (
                "Personal gw_... API keys authenticate inference calls to POST /v1/chat/completions. "
                "Keys are SHA-256 hashed at rest; the plaintext secret is shown exactly once at creation."
            ),
            "guides": [
                {
                    "heading": "How personal gw_ keys work",
                    "paragraphs": [
                        (
                            "Create separate keys for each project, machine, or collaborator environment (for example, "
                            "local-dev, production-agent, or notebook). pixelInfrence prefixes every key with gw_ and a short "
                            "identifying prefix, stores only its lowercase SHA-256 digest in Supabase Postgres, and discards "
                            "the plaintext immediately after returning the creation response."
                        ),
                        (
                            "When a request arrives on /v1/chat/completions, the gateway hashes the Bearer token, looks up "
                            "the matching non-revoked row, updates last_used_at, and tags usage_logs with both your user_id "
                            "and api_key_id for per-model auditing in /snapshot."
                        ),
                    ],
                },
            ],
            "callouts": [
                {
                    "kind": "info",
                    "title": "One-Time Plaintext Reveal",
                    "body": (
                        "Store the api_key returned by POST /keys immediately. Subsequent GET /keys calls "
                        "only return key_prefix, timestamps, and revocation status."
                    ),
                }
            ],
            "endpoints": [
                {
                    "method": "POST",
                    "path": "/keys",
                    "auth": "Bearer JWT (AAL2)",
                    "summary": "Mint a new personal gateway API key.",
                    "parameters": [
                        {"name": "name", "type": "string (1..100)", "required": "yes", "description": "Human-readable key label."},
                    ],
                    "response_fields": [
                        {"name": "id", "type": "string", "description": "API key UUID."},
                        {"name": "name", "type": "string", "description": "Key label."},
                        {"name": "key_prefix", "type": "string", "description": "Non-secret prefix for identification."},
                        {"name": "api_key", "type": "string", "description": "Plaintext gw_... key (returned once)."},
                        {"name": "created_at", "type": "ISO-8601", "description": "Creation timestamp."},
                    ],
                },
                {
                    "method": "GET",
                    "path": "/keys",
                    "auth": "Bearer JWT (AAL2)",
                    "summary": "List all API keys belonging to the authenticated user.",
                    "parameters": [],
                    "response_fields": [
                        {"name": "keys", "type": "array<ApiKeyInfo>", "description": "List of key metadata records (id, name, key_prefix, created_at, revoked_at, last_used_at)."},
                    ],
                },
                {
                    "method": "DELETE",
                    "path": "/keys/{key_id}",
                    "auth": "Bearer JWT (AAL2)",
                    "summary": "Revoke an existing personal API key immediately.",
                    "parameters": [
                        {"name": "key_id", "type": "path string", "required": "yes", "description": "UUID of the key to revoke."},
                    ],
                    "response_fields": [
                        {"name": "status", "type": "\"revoked\"", "description": "Revocation confirmation."},
                        {"name": "id", "type": "string", "description": "Revoked key UUID."},
                    ],
                },
            ],
            "tables": [],
            "examples": _examples_keys(base_url),
        },
        {
            "id": "completions",
            "title": "Chat Completions",
            "summary": (
                "OpenAI-compatible non-streaming chat completion endpoint routed through the LangGraph "
                "state machine with automatic key rotation and provider fallback."
            ),
            "guides": [
                {
                    "heading": "Request lifecycle and model overrides",
                    "paragraphs": [
                        (
                            "By default, omitting both provider and model lets pixelInfrence balance load round-robin across "
                            "every configured provider and key slot. You can pin a specific provider (\"groq\", \"gemini\", "
                            "or \"nvidia\") while still rotating across all keys and configured models for that provider, or "
                            "pin an exact upstream model string."
                        ),
                        (
                            "Reasoning models that emit thinking tokens are disabled by default (think=false) to preserve "
                            "fast, predictable latency and honor max_tokens. Pass think=true when you explicitly want "
                            "reasoning mode enabled; in that mode pixelInfrence omits max_tokens so thinking budgets are not "
                            "truncated prematurely."
                        ),
                    ],
                    "steps": [
                        "Use OpenAI-compatible role/content messages (system, user, assistant).",
                        "Inspect response.provider and response.model to see which slot actually served the completion.",
                        "Inspect response.metrics for raw LangChain token and latency metadata.",
                        "If all keys are temporarily in cooldown, handle HTTP 503 using its Retry-After header.",
                    ],
                },
            ],
            "callouts": [
                {
                    "kind": "warn",
                    "title": "Non-Streaming Only",
                    "body": "Setting stream=true returns HTTP 400. All completions return a single JSON ChatCompletionResponse.",
                }
            ],
            "endpoints": [
                {
                    "method": "POST",
                    "path": "/v1/chat/completions",
                    "auth": "Bearer gw_... API Key",
                    "summary": "Execute a non-streaming chat completion across Groq, Gemini, or NVIDIA Nemotron.",
                    "parameters": [
                        {"name": "messages", "type": "array<ChatMessage>", "required": "yes", "description": "Non-empty list of {role: system|user|assistant, content: string}."},
                        {"name": "provider", "type": "\"groq\" | \"gemini\" | \"nvidia\" | null", "required": "no", "description": "Explicit target provider; omit for round-robin balancing."},
                        {"name": "model", "type": "string | null", "required": "no", "description": "Explicit upstream model ID; omit to use configured provider default/rotation."},
                        {"name": "temperature", "type": "float (0.0..2.0) | null", "required": "no", "description": "Optional sampling temperature."},
                        {"name": "max_tokens", "type": "integer (>= 1) | null", "required": "no", "description": "Maximum completion tokens (omitted when think=true)."},
                        {"name": "think", "type": "boolean", "required": "no", "description": "Enable reasoning/thinking mode where supported (default: false)."},
                        {"name": "stream", "type": "boolean", "required": "no", "description": "Must be false (default: false); true returns 400."},
                    ],
                    "response_fields": [
                        {"name": "id", "type": "string", "description": "Unique completion identifier (chatcmpl-...)."},
                        {"name": "object", "type": "\"chat.completion\"", "description": "OpenAI-compatible object type."},
                        {"name": "created", "type": "integer", "description": "Unix epoch timestamp."},
                        {"name": "model", "type": "string", "description": "Actual upstream model that served the request."},
                        {"name": "provider", "type": "\"groq\" | \"gemini\" | \"nvidia\"", "description": "Upstream provider that served the request."},
                        {"name": "choices", "type": "array", "description": "[{index: 0, message: {role: \"assistant\", content}, finish_reason}]."},
                        {"name": "usage", "type": "UsageInfo", "description": "{prompt_tokens, completion_tokens, total_tokens}."},
                        {"name": "metrics", "type": "object", "description": "Raw LangChain usage_metadata, response_metadata, and additional_kwargs."},
                    ],
                }
            ],
            "tables": [
                {
                    "title": "Completion Error Codes",
                    "columns": ["HTTP Status", "Meaning", "Typical Cause"],
                    "rows": [
                        ["400", "Bad Request", "stream=true requested (streaming is not supported)."],
                        ["401", "Unauthorized", "Missing, malformed, or revoked gw_... API key."],
                        ["422", "Validation Error", "Empty messages array, invalid role, or out-of-range temperature."],
                        ["429", "Rate Limited", "Upstream rate/quota limit or client rate-limit window exceeded."],
                        ["502", "Bad Gateway", "Upstream provider returned an unexpected non-retryable error."],
                        ["503", "Service Unavailable", "All configured provider API keys are exhausted or in cooldown."],
                    ],
                }
            ],
            "examples": _examples_completions(base_url, groq_default),
        },
        {
            "id": "providers-routing",
            "title": "Providers, Models & Routing",
            "summary": (
                "LangGraph orchestrates provider selection, round-robin key-slot indexing, model rotation, "
                "and automatic cooldown/fallback when upstream 429 or quota errors occur."
            ),
            "guides": [
                {
                    "heading": "Key-level vs model-level cooldown isolation",
                    "paragraphs": [
                        (
                            "Rate limits on hosted LLM APIs are often enforced per-model as well as per-key. "
                            "When GROQ_MODELS, GEMINI_MODELS, or NVIDIA_MODELS lists multiple models, KeyPoolManager tracks "
                            "cooldowns cleanly so a 429 on one model does not unnecessarily block healthy fallback models "
                            "or other providers."
                        ),
                        (
                            "If a request explicitly pins model=\"...\" without pinning another fallback, pixelInfrence still "
                            "rotates across all configured keys for that provider before returning HTTP 503 with Retry-After."
                        ),
                    ],
                },
            ],
            "callouts": [
                {
                    "kind": "info",
                    "title": "Cooldown & Fallback Mechanics",
                    "body": (
                        f"When an upstream key hits a 429 or quota error, KeyPoolManager marks that slot in cooldown "
                        f"for KEY_COOLDOWN_SECONDS (currently {settings.key_cooldown_seconds}s) and rotates to the next "
                        f"available key or fallback provider automatically."
                    ),
                }
            ],
            "endpoints": [],
            "tables": [
                {
                    "title": "Configured Provider Catalog",
                    "columns": ["Provider ID", "LangChain Class", "Default Model", "Configured Models", "Active / Cooldown Keys"],
                    "rows": [
                        [
                            p["id"],
                            p["langchain_class"],
                            p["default_model"],
                            ", ".join(p["models"]),
                            f"{p['active_keys']} active / {p['cooldown_keys']} cooldown",
                        ]
                        for p in providers
                    ],
                }
            ],
            "examples": _examples_providers(base_url),
        },
        {
            "id": "operations",
            "title": "Operations & Consoles",
            "summary": (
                "Built-in operational endpoints and web consoles for liveness checks, key-pool inspection, "
                "token usage analytics, in-memory log tailing, and this documentation portal."
            ),
            "guides": [
                {
                    "heading": "Observability without external infrastructure",
                    "paragraphs": [
                        (
                            "pixelInfrence bundles an in-memory ring-buffer log store (DebugLogStore) and deduplicated "
                            "exception cache directly inside the FastAPI process. Every HTTP request receives a unique "
                            "X-Request-ID header so you can correlate client failures with redacted server logs on /debug."
                        ),
                        (
                            "Use /snapshot to inspect aggregated prompt/completion token consumption per model from Supabase "
                            "usage_logs alongside live key-pool slot status and connected integrations."
                        ),
                    ],
                },
            ],
            "callouts": [],
            "endpoints": [
                {
                    "method": "GET",
                    "path": "/health",
                    "auth": "Public",
                    "summary": "Return gateway liveness and active/cooldown key counts per provider.",
                    "parameters": [],
                    "response_fields": [
                        {"name": "status", "type": "\"ok\"", "description": "Service liveness indicator."},
                        {"name": "providers", "type": "object", "description": "Map of provider -> {active, cooldown}."},
                    ],
                },
                {
                    "method": "GET",
                    "path": "/dashboard",
                    "auth": "UI (GatewayUI.requireAuth)",
                    "summary": "Personal dashboard for provider health, TOTP enrollment, and API key management.",
                    "parameters": [],
                    "response_fields": [],
                },
                {
                    "method": "GET",
                    "path": "/snapshot",
                    "auth": "UI (GatewayUI.requireAuth)",
                    "summary": "Usage & System Snapshot console HTML page.",
                    "parameters": [],
                    "response_fields": [],
                },
                {
                    "method": "GET",
                    "path": "/usage/logs",
                    "auth": "Bearer JWT (AAL2)",
                    "summary": "List the authenticated user's own usage logs, totals, and per-model breakdown (optionally filtered by api_key_id).",
                    "parameters": [
                        {"name": "api_key_id", "type": "string", "required": "no", "description": "Optional API key UUID belonging to the current user."},
                        {"name": "limit", "type": "integer", "required": "no", "description": "Maximum log rows to return (1-500, default 100)."},
                    ],
                    "response_fields": [
                        {"name": "totals", "type": "object", "description": "Aggregated requests, token counts, and errors for the user."},
                        {"name": "by_model", "type": "array", "description": "Per-model token breakdown for the user."},
                        {"name": "logs", "type": "array", "description": "Newest-first usage log entries enriched with api_key_name and api_key_prefix."},
                        {"name": "api_keys", "type": "array", "description": "Non-sensitive key metadata for filter dropdowns."},
                    ],
                },
                {
                    "method": "GET",
                    "path": "/snapshot/data",
                    "auth": "Bearer JWT (AAL2)",
                    "summary": "User-scoped token usage totals, per-model breakdown, recent history, key pool, and connection status.",
                    "parameters": [],
                    "response_fields": [
                        {"name": "usage", "type": "object", "description": "totals, by_model, and recent history rows."},
                        {"name": "cache", "type": "object", "description": "summary, key_pool slots, and recent_errors."},
                        {"name": "connections", "type": "object", "description": "Non-secret Supabase, Resend, and provider connectivity state."},
                    ],
                },
                {
                    "method": "GET",
                    "path": "/debug",
                    "auth": "UI (GatewayUI.requireAuth)",
                    "summary": "Developer Debug Console HTML page for live log tailing and error inspection.",
                    "parameters": [],
                    "response_fields": [],
                },
                {
                    "method": "GET",
                    "path": "/debug/overview",
                    "auth": "Bearer JWT (AAL2)",
                    "summary": "Runtime overview including log level, buffer summary, and provider key slots.",
                    "parameters": [],
                    "response_fields": [],
                },
                {
                    "method": "GET",
                    "path": "/debug/logs",
                    "auth": "Bearer JWT (AAL2)",
                    "summary": "Query the in-memory redacted log ring buffer.",
                    "parameters": [
                        {"name": "level", "type": "query string", "required": "no", "description": "Filter by log level (INFO, WARNING, ERROR)."},
                        {"name": "search", "type": "query string", "required": "no", "description": "Substring filter across log messages."},
                        {"name": "limit", "type": "query int (1..500)", "required": "no", "description": "Maximum entries to return (default: 100)."},
                    ],
                    "response_fields": [],
                },
                {
                    "method": "GET",
                    "path": "/debug/errors",
                    "auth": "Bearer JWT (AAL2)",
                    "summary": "Return cached redacted exceptions and tracebacks.",
                    "parameters": [
                        {"name": "limit", "type": "query int (1..200)", "required": "no", "description": "Maximum errors to return (default: 50)."},
                    ],
                    "response_fields": [],
                },
                {
                    "method": "POST",
                    "path": "/debug/clear",
                    "auth": "Bearer JWT (AAL2)",
                    "summary": "Clear the in-memory debug log and error buffers.",
                    "parameters": [],
                    "response_fields": [
                        {"name": "status", "type": "\"cleared\"", "description": "Confirmation status."},
                    ],
                },
                {
                    "method": "GET",
                    "path": "/docs",
                    "auth": "UI (GatewayUI.requireAuth)",
                    "summary": "Authenticated documentation portal HTML page.",
                    "parameters": [],
                    "response_fields": [],
                },
                {
                    "method": "GET",
                    "path": "/docs/data",
                    "auth": "Bearer JWT (AAL2)",
                    "summary": "Structured documentation payload, live base_url, and non-secret provider catalog.",
                    "parameters": [],
                    "response_fields": [
                        {"name": "base_url", "type": "string", "description": "Resolved public base URL."},
                        {"name": "providers", "type": "array", "description": "Provider catalog with model lists and slot counts."},
                        {"name": "sections", "type": "array", "description": "Structured documentation sections and examples."},
                    ],
                },
            ],
            "tables": [],
            "examples": _examples_operations(base_url),
        },
        {
            "id": "deployment",
            "title": "Deployment & Environment",
            "summary": (
                "Single-container Docker deployment driven by Pydantic Settings (.env). "
                "Supports comma-separated or indexed provider keys, custom domain resolution, and CORS allow-listing."
            ),
            "guides": [
                {
                    "heading": "Deploying the single container",
                    "paragraphs": [
                        (
                            "The entire FastAPI backend and static frontend bundle into one uv-based Docker image. "
                            "Pass your secrets via --env-file .env behind a TLS reverse proxy (Caddy, Nginx, or Traefik) "
                            "pointing to your APP_DOMAIN."
                        ),
                        (
                            "In production (APP_ENV=production), verbose startup info logs are suppressed and security "
                            "headers (nosniff, DENY, no-referrer, strict CSP) are enforced on every response."
                        ),
                    ],
                    "steps": [
                        "Apply supabase/schema.sql in your Supabase project SQL editor (invites, api_keys, usage_logs, password_resets).",
                        "Populate .env from .env.example with Supabase keys, Resend API key, ADMIN_SECRET, and provider keys.",
                        "Set APP_DOMAIN (e.g. infrence.pixelthreader.pro) so invite/reset emails and CORS resolve automatically.",
                        "Build and run the container on port 8000 and verify GET /health returns 200 OK.",
                    ],
                },
            ],
            "callouts": [
                {
                    "kind": "info",
                    "title": "Public Base URL Resolution",
                    "body": (
                        "When APP_DOMAIN is set and APP_BASE_URL is still the local default, "
                        "resolved_base_url() resolves to https://<APP_DOMAIN> and appends it to CORS allowed origins."
                    ),
                }
            ],
            "endpoints": [],
            "tables": [
                {
                    "title": "Environment Variables",
                    "columns": ["Variable", "Default / Format", "Purpose"],
                    "rows": [
                        ["GROQ_API_KEYS / GROQ_API_KEY_1..N", "SecretStr list", "Groq API keys for round-robin rotation."],
                        ["GEMINI_API_KEYS / GEMINI_API_KEY_1..N", "SecretStr list", "Google Gemini API keys for round-robin rotation."],
                        ["NVIDIA_API_KEYS / NVIDIA_API_KEY_1..N", "SecretStr list", "NVIDIA Nemotron API keys for round-robin rotation."],
                        ["GROQ_MODELS / GEMINI_MODELS / NVIDIA_MODELS", "Comma-separated", "Optional ordered model rotation lists per provider."],
                        ["KEY_COOLDOWN_SECONDS", "60", "Cooldown duration after upstream 429 or quota errors."],
                        ["SUPABASE_URL", "https://<ref>.supabase.co", "Supabase project URL for Auth and Postgres."],
                        ["SUPABASE_SECRET_KEY", "SecretStr", "Modern Supabase secret key (or legacy SUPABASE_SERVICE_ROLE_KEY)."],
                        ["SUPABASE_PUBLISHABLE_KEY", "SecretStr", "Modern Supabase publishable key (or legacy SUPABASE_ANON_KEY)."],
                        ["SUPABASE_JWT_SECRET", "SecretStr", "JWT signing secret for local HS256 verification fallback."],
                        ["RESEND_API_KEY / RESEND_FROM_EMAIL", "SecretStr / email", "Resend transactional email credentials for invites & resets."],
                        ["ADMIN_SECRET", "SecretStr", "Shared secret for X-Admin-Secret on POST /admin/invite."],
                        ["APP_DOMAIN", "\"\"", "Production hostname (e.g. infrence.pixelthreader.pro)."],
                        ["APP_BASE_URL", "http://localhost:8000", "Explicit public base URL override."],
                        ["ALLOWED_ORIGINS", "\"\"", "Comma-separated CORS origins (base_url always included)."],
                        ["MCP_SERVERS", "Optional (external)", "Optional MCP server configuration if wired in client tooling."],
                    ],
                }
            ],
            "examples": _examples_deployment(base_url),
        },
    ]

    return {
        "base_url": base_url,
        "gateway": {
            "title": "pixelInfrence",
            "version": "0.1.0",
            "app_env": settings.app_env,
            "key_cooldown_seconds": settings.key_cooldown_seconds,
            "allowed_origins": settings.resolved_allowed_origins(),
        },
        "providers": providers,
        "sections": sections,
    }
