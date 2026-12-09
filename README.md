# LLM Inference Gateway

A self-hosted, single-container FastAPI LLM inference gateway built with `uv`, LangChain, and LangGraph. It routes non-streaming `POST /v1/chat/completions` requests across **Groq**, **Google Gemini**, and **NVIDIA Nemotron** using multiple API keys per provider with round-robin balancing and automatic cooldown/fallback on rate-limit (`429`) or quota errors, behind invite-only Supabase Auth (JWT + 2FA TOTP) and a bundled static Web UI.

## Architecture Overview

- **Single Container**: One `Dockerfile` packages the FastAPI backend (`gateway.main:app`) and the static Web UI (`src/gateway/static/` — `/login`, `/signup`, `/dashboard`) into a non-root Python 3.12 image built with `uv`.
- **LangGraph Router & Key Pool**: Maintains per-provider API key pools (`GROQ_API_KEYS`, `GEMINI_API_KEYS`, `NVIDIA_API_KEYS` or `*_API_KEY_1..N`) with round-robin selection, per-request `provider` override, and automatic cooldown (`KEY_COOLDOWN_SECONDS`) + fallback across keys and providers on `429`/quota failures.
- **Auth & Key Management**:
  - Admin issues single-use invite links (`POST /admin/invite` protected by `X-Admin-Secret`) sent via **Resend**.
  - Invited users sign up (`/signup`), enroll/verify **TOTP 2FA** via **Supabase Auth** (`AAL2`), and manage personal gateway API keys (`gw-...`) in `/dashboard`.
  - Gateway API keys are stored as SHA-256 hashes in **Supabase Postgres** alongside `invites` and `usage_logs`.

---

## Prerequisites

- Docker (`24+`) on your VPS (or local machine for building)
- A [Supabase](https://supabase.com) project
- A [Resend](https://resend.com) account with a verified sending domain
- At least one API key from **Groq**, **Google Gemini**, and/or **NVIDIA NIM**

---

## 1. Supabase Setup

1. **Create a Supabase project** in the Supabase dashboard.
2. **Enable TOTP MFA**:
   - Navigate to **Authentication → Multi-Factor Authentication** and ensure **TOTP (App Authenticator)** is enabled.
3. **Run the database schema**:
   - Open **SQL Editor** in your Supabase dashboard.
   - Copy the contents of [`supabase/schema.sql`](supabase/schema.sql) and execute it. This creates `public.invites`, `public.api_keys`, and `public.usage_logs` with indexes and Row Level Security (RLS) policies.
4. **Collect credentials** from **Project Settings → API** (and **JWT Settings**):
   - `SUPABASE_URL`
   - `SUPABASE_ANON_KEY`
   - `SUPABASE_SERVICE_ROLE_KEY`
   - `SUPABASE_JWT_SECRET`

---

## 2. Resend Setup

1. Verify your sending domain in the [Resend Dashboard](https://resend.com/domains).
2. Create an API key (`re_...`) for `RESEND_API_KEY`.
3. Set `RESEND_FROM_EMAIL` to an address on your verified domain (e.g., `gateway@yourdomain.com`).

---

## 3. Environment Configuration (`.env`)

Copy the template and fill in your values:

```bash
cp .env.example .env
```

Key variables to set in `.env`:

- `APP_BASE_URL`: Public URL of your gateway (e.g., `https://gateway.example.com` in production; used in invite email links).
- `ADMIN_SECRET`: Strong random secret for `POST /admin/invite`.
- `GROQ_API_KEYS`, `GEMINI_API_KEYS`, `NVIDIA_API_KEYS`: Comma-separated provider keys (or use indexed `GROQ_API_KEY_1`, `GROQ_API_KEY_2`, etc.).
- `GROQ_DEFAULT_MODEL`, `GEMINI_DEFAULT_MODEL`, `NVIDIA_DEFAULT_MODEL`: Default models when `model` is omitted in a completion request.
- `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`
- `RESEND_API_KEY`, `RESEND_FROM_EMAIL`

---

## 4. Build & Run on a VPS (Single Docker Container)

Build the production image:

```bash
docker build -t llm-gateway:latest .
```

Run the container bound to localhost (`127.0.0.1:8000`) so only your reverse proxy exposes it publicly:

```bash
docker run -d \
  --name llm-gateway \
  --restart unless-stopped \
  -p 127.0.0.1:8000:8000 \
  --env-file .env \
  llm-gateway:latest
```

Verify health:

```bash
curl -s http://127.0.0.1:8000/health
```

---

## 5. Reverse Proxy & TLS (Caddy / Nginx)

Terminate HTTPS in front of `127.0.0.1:8000` and set `APP_BASE_URL=https://gateway.example.com` in `.env` so invite links and redirects use HTTPS.

Example **Caddyfile**:

```caddyfile
gateway.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

Example **Nginx** server block:

```nginx
server {
    listen 443 ssl http2;
    server_name gateway.example.com;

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

### Invite a User (Admin)

```bash
curl -X POST https://gateway.example.com/admin/invite \
  -H "Content-Type: application/json" \
  -H "X-Admin-Secret: $ADMIN_SECRET" \
  -d '{"email": "friend@example.com"}'
```

The invited user receives an email with a link to `/signup?token=...`, signs up, sets up 2FA TOTP at `/login`, and creates a personal gateway API key in `/dashboard`.

### Chat Completion (`POST /v1/chat/completions`)

```bash
curl -X POST https://gateway.example.com/v1/chat/completions \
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
uv run uvicorn gateway.main:app --reload --port 8000
uv run pytest -v
```
