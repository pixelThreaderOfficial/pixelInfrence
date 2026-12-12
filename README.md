# pixelInfrence

A self-hosted, single-container FastAPI LLM inference gateway built with `uv`, LangChain, and LangGraph. It routes non-streaming `POST /v1/chat/completions` requests across **Groq**, **Google Gemini**, and **NVIDIA Nemotron** using multiple API keys per provider with round-robin balancing and automatic cooldown/fallback on rate-limit (`429`) or quota errors, behind invite-only Supabase Auth (JWT + 2FA TOTP) and a bundled static Web UI.

---

## Architecture Overview

- **Single Container**: One `Dockerfile` packages the FastAPI backend (`gateway.main:app`) and the static Web UI (`src/gateway/static/` — `/login`, `/signup`, `/reset-password`, `/dashboard`, `/debug`, `/snapshot`) into a non-root Python 3.12 image built with `uv`.
- **LangGraph Router & Key Pool**: Maintains per-provider API key pools (`GROQ_API_KEYS`, `GEMINI_API_KEYS`, `NVIDIA_API_KEYS` or `*_API_KEY_1..N`) with round-robin selection, per-request `provider` override, and automatic cooldown (`KEY_COOLDOWN_SECONDS`) + fallback across keys and providers on `429`/quota failures.
- **Auth, Invites & Password Reset**:
  - Admin issues single-use invite links (`POST /admin/invite` protected by `X-Admin-Secret`) sent via **Resend**.
  - Invited users sign up (`/signup`), enroll/verify **TOTP 2FA** via **Supabase Auth** (`AAL2`), reset forgotten passwords via Resend (`/reset-password`), and manage personal gateway API keys (`gw_...`) in `/dashboard`.
  - Invite tokens, password reset tokens, and API keys are stored as SHA-256 hashes in **Supabase Postgres** alongside `usage_logs`.
- **Observability Consoles (AAL2 Protected)**:
  - `/debug`: Live secret-redacted log ring buffer (`DebugLogStore`), deduplicated error cache with tracebacks, `X-Request-ID` correlation, and live key-pool slot status.
  - `/snapshot`: Aggregated per-model/provider token & request totals, recent `usage_logs` history, cache snapshot, and connected providers/services/MCPs.

### 1. System Architecture

```mermaid
flowchart TD
    Clients["Apps & Scripts (Bearer gw_... API Key)"] --> Proxy["Reverse Proxy + TLS (infrence.pixelthreader.pro)"]
    Browser["Developer Browser (2FA TOTP Session)"] --> Proxy
    Proxy --> App["FastAPI Single Container (gateway.main:app)"]

    subgraph Container["Single Docker Container (uv + Python 3.12)"]
        App --> Middleware["Request ID, Security Headers, Rate Limiter & Error Cache"]
        Middleware --> UI["Static UI (/login, /signup, /reset-password, /dashboard, /debug, /snapshot)"]
        Middleware --> Router["LangGraph Router + KeyPoolManager"]
        Middleware --> DebugStore["DebugLogStore (Redacted Ring Buffer)"]
    end

    Router -->|"ChatGroq"| Groq["Groq API (Key Pool)"]
    Router -->|"ChatGoogleGenerativeAI"| Gemini["Google Gemini API (Key Pool)"]
    Router -->|"ChatNVIDIA"| Nvidia["NVIDIA NIM Nemotron (Key Pool)"]

    Middleware -->|"JWT, TOTP MFA, Postgres"| Supabase["Supabase Auth & Postgres"]
    Middleware -->|"Invite & Reset Emails"| Resend["Resend Email API"]
```

### 2. LangGraph Routing & 429 Cooldown Fallback

```mermaid
flowchart TD
    Req["POST /v1/chat/completions"] --> AuthCheck{"Valid active gw_... key?"}
    AuthCheck -- "No" --> Err401["401 Unauthorized"]
    AuthCheck -- "Yes" --> SelectKey["select_key node (Round-Robin or Pinned Provider)"]

    SelectKey --> HasKey{"Active key available?"}
    HasKey -- "No" --> Err503["503 AllKeysExhaustedError + Retry-After"]
    HasKey -- "Yes" --> Invoke["invoke_model node (LangChain ChatModel)"]

    Invoke --> Success{"Completion succeeded?"}
    Success -- "Yes" --> LogUsage["Log tokens to usage_logs"]
    LogUsage --> Resp200["200 ChatCompletionResponse"]

    Success -- "429 / Quota / Transient" --> Cooldown["mark_cooldown (KEY_COOLDOWN_SECONDS)"]
    Cooldown --> SelectKey

    Success -- "Non-retryable error" --> Err502["502 UpstreamProviderError (Secret-Redacted)"]
```

### 3. Invite, 2FA TOTP & Password Reset Flow

```mermaid
sequenceDiagram
    actor Admin
    actor Dev as Developer (Friend)
    participant API as FastAPI Gateway
    participant Resend as Resend Email
    participant SB as Supabase Auth & Postgres

    Admin->>API: POST /admin/invite (X-Admin-Secret)
    API->>SB: Store SHA-256 invite token_hash
    API->>Resend: Send https://infrence.pixelthreader.pro/signup?token=...
    Dev->>API: POST /auth/signup (token, email, password)
    API->>SB: Atomically mark invite used + create user
    Dev->>API: POST /auth/login (email, password) -> AAL1 JWT
    Dev->>API: POST /auth/mfa/enroll + challenge + verify -> AAL2 JWT
    Dev->>API: POST /keys (AAL2 JWT) -> gw_... key (shown once)

    Note over Dev,SB: Password Reset Flow
    Dev->>API: POST /auth/forgot-password (email)
    API->>SB: Store SHA-256 reset token_hash
    API->>Resend: Send https://infrence.pixelthreader.pro/reset-password?token=...
    Dev->>API: POST /auth/reset-password (token, new_password)
    API->>SB: Atomically consume token + update password
```

---

## Prerequisites

- Docker (`24+`) on your VPS (or local machine for building)
- A [Supabase](https://supabase.com) project
- A [Resend](https://resend.com) account with a verified sending domain
- At least one API key from **Groq**, **Google Gemini**, and/or **NVIDIA NIM**

---

## 1. Supabase Setup

1. **Create a Supabase project** in the Supabase dashboard.
2. **Configure Auth Redirect URLs**:
   - Navigate to **Authentication → URL Configuration**, set **Site URL** to `https://infrence.pixelthreader.pro/login` (or your production domain `/login`), and add `https://infrence.pixelthreader.pro/**` to **Redirect URLs** so direct Supabase invites onboard cleanly to `/login`.
3. **Enable TOTP MFA**:
   - Navigate to **Authentication → Multi-Factor Authentication** and ensure **TOTP (App Authenticator)** is enabled.
3. **Run the database schema**:
   - Open **SQL Editor** in your Supabase dashboard.
   - Copy the contents of [`supabase/schema.sql`](supabase/schema.sql) and execute it. This creates `public.invites`, `public.api_keys`, `public.usage_logs`, and `public.password_resets` with indexes and Row Level Security (RLS) policies.
4. **Collect credentials** from **Project Settings → API Keys**:
   - `SUPABASE_URL`
   - `SUPABASE_SECRET_KEY` (`sb_secret_...`)
   - *(Optional)* `SUPABASE_PUBLISHABLE_KEY` (`sb_publishable_...`)
   - *(JWTs are verified automatically via Supabase's asymmetric JWKS endpoint `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` — no `SUPABASE_JWT_SECRET` needed.)*

---

## 2. Resend Setup

1. Verify your sending domain in the [Resend Dashboard](https://resend.com/domains).
2. Create an API key (`re_...`) for `RESEND_API_KEY`.
3. Set `RESEND_FROM_EMAIL` to an address on your verified domain (e.g., `gateway@infrence.pixelthreader.pro`).

---

## 3. Environment Configuration (`.env`)

Copy the template and fill in your values:

```bash
cp .env.example .env
```

Key variables to set in `.env`:

- `APP_DOMAIN`: Production hostname (e.g., `infrence.pixelthreader.pro`; used to derive `https://<APP_DOMAIN>` for invite/reset links when `APP_BASE_URL` is left default).
- `APP_BASE_URL`: Explicit public URL override (e.g., `https://infrence.pixelthreader.pro`).
- `ALLOWED_ORIGINS`: Comma-separated CORS origins (e.g., `https://infrence.pixelthreader.pro`).
- `ADMIN_SECRET`: Strong random secret for `POST /admin/invite`.
- `GROQ_API_KEYS`, `GEMINI_API_KEYS`, `NVIDIA_API_KEYS`: Comma-separated provider keys (or use indexed `GROQ_API_KEY_1`, `GROQ_API_KEY_2`, etc.).
- `GROQ_DEFAULT_MODEL`, `GEMINI_DEFAULT_MODEL`, `NVIDIA_DEFAULT_MODEL`: Default models when `model` is omitted in a completion request.
- `DEBUG_LOG_BUFFER_SIZE`: Max in-memory log entries for `/debug` (default `500`).
- `RESET_TTL_MINUTES`: Password reset link lifetime in minutes (default `60`).
- `SUPABASE_URL`, `SUPABASE_SECRET_KEY` (and optional `SUPABASE_PUBLISHABLE_KEY`)
- `RESEND_API_KEY`, `RESEND_FROM_EMAIL`

---

## 4. Build & Run on a VPS (Single Docker Container)

Build the production image:

```bash
docker build -t pixelinfrence:latest .
```

Run the container bound to localhost (`127.0.0.1:8000`) so only your reverse proxy exposes it publicly:

```bash
docker run -d \
  --name pixelInfrence \
  --restart unless-stopped \
  -p 127.0.0.1:8000:8000 \
  --env-file .env \
  pixelinfrence:latest
```

Verify health:

```bash
curl -s http://127.0.0.1:8000/health
```

---

## 5. Reverse Proxy & TLS (Caddy / Nginx)

Terminate HTTPS in front of `127.0.0.1:8000` and set `APP_DOMAIN=infrence.pixelthreader.pro` (and `APP_BASE_URL=https://infrence.pixelthreader.pro`) in `.env`.

Example **Caddyfile**:

```caddyfile
infrence.pixelthreader.pro {
    reverse_proxy 127.0.0.1:8000
}
```

Example **Nginx** server block:

```nginx
server {
    listen 443 ssl http2;
    server_name infrence.pixelthreader.pro;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

---

## 6. API Usage Examples

### Invite a User

You can invite users from **Dashboard → Invite User** (authenticated AAL2 session via `POST /auth/invite`), via **Supabase Dashboard → Authentication → Users → Invite user**, or via `POST /admin/invite`:

- **Dashboard UI (`POST /auth/invite`)** & **Supabase Direct Invite**: Auto-confirms the account with temporary password `<first 5 chars before '@'>-12345` (or handles the Supabase invite link callback on `/login`), then requires the user to set a new password and enroll 2FA TOTP before accessing `/dashboard`.
- **CLI / Headless Admin Secret (`POST /admin/invite`)**:

```bash
curl -X POST https://infrence.pixelthreader.pro/admin/invite \
  -H "Content-Type: application/json" \
  -H "X-Admin-Secret: $ADMIN_SECRET" \
  -d '{"email": "friend@example.com"}'
```

The invited user receives an email with a link to `/signup?token=...`, signs up, sets up 2FA TOTP at `/login`, and creates a personal gateway API key in `/dashboard` (with `/debug` and `/snapshot` also available once TOTP-verified).

### Chat Completion (`POST /v1/chat/completions`)

```bash
curl -X POST https://infrence.pixelthreader.pro/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer gw_your_personal_gateway_api_key" \
  -d '{
    "messages": [
      {"role": "user", "content": "Explain round-robin load balancing in one sentence."}
    ]
  }'
```

To target a specific provider, include `"provider": "groq"` (or `"gemini"`, `"nvidia"`) and optionally `"model"`.

---

## Local Development

```bash
uv sync
uv run main.py
uv run pytest -v
```
