-- LLM Inference Gateway: Phase 3 Supabase Postgres Schema
-- Tables: public.invites, public.api_keys, public.usage_logs
-- Run in Supabase SQL Editor.

-- 1. Single-use invite tokens (stored as SHA-256 hashes only)
create table if not exists public.invites (
    id uuid primary key default gen_random_uuid(),
    email text not null,
    token_hash text not null unique,
    expires_at timestamptz not null,
    used_at timestamptz null,
    created_at timestamptz not null default now()
);

create index if not exists idx_invites_token_hash on public.invites (token_hash);
create index if not exists idx_invites_email on public.invites (email);

-- 2. Personal gateway API keys (stored as SHA-256 hashes only)
create table if not exists public.api_keys (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    name text not null,
    key_prefix text not null,
    key_hash text not null unique,
    created_at timestamptz not null default now(),
    revoked_at timestamptz null,
    last_used_at timestamptz null
);

create index if not exists idx_api_keys_key_hash on public.api_keys (key_hash);
create index if not exists idx_api_keys_user_id on public.api_keys (user_id);

-- 3. Per-request completion usage logs
create table if not exists public.usage_logs (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    api_key_id uuid not null references public.api_keys(id) on delete cascade,
    provider text not null,
    model text not null,
    prompt_tokens integer not null default 0,
    completion_tokens integer not null default 0,
    total_tokens integer not null default 0,
    status_code integer not null,
    created_at timestamptz not null default now()
);

create index if not exists idx_usage_logs_user_created_at on public.usage_logs (user_id, created_at desc);
create index if not exists idx_usage_logs_api_key_id on public.usage_logs (api_key_id);

-- 3b. Single-use password reset tokens (stored as SHA-256 hashes only)
create table if not exists public.password_resets (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    email text not null,
    token_hash text not null unique,
    expires_at timestamptz not null,
    used_at timestamptz null,
    created_at timestamptz not null default now()
);

create index if not exists idx_password_resets_token_hash on public.password_resets (token_hash);
create index if not exists idx_password_resets_user_id on public.password_resets (user_id);

-- 4. Row Level Security (RLS)
alter table public.invites enable row level security;
alter table public.api_keys enable row level security;
alter table public.usage_logs enable row level security;
alter table public.password_resets enable row level security;

-- Invites: service_role only
drop policy if exists "invites_service_role_all" on public.invites;
create policy "invites_service_role_all"
    on public.invites
    for all
    to service_role
    using (true)
    with check (true);

-- API keys: owners can read their own keys; service_role has full access
drop policy if exists "api_keys_owner_select" on public.api_keys;
create policy "api_keys_owner_select"
    on public.api_keys
    for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "api_keys_service_role_all" on public.api_keys;
create policy "api_keys_service_role_all"
    on public.api_keys
    for all
    to service_role
    using (true)
    with check (true);

-- Usage logs: owners can read their own logs; service_role has full access
drop policy if exists "usage_logs_owner_select" on public.usage_logs;
create policy "usage_logs_owner_select"
    on public.usage_logs
    for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "usage_logs_service_role_all" on public.usage_logs;
create policy "usage_logs_service_role_all"
    on public.usage_logs
    for all
    to service_role
    using (true)
    with check (true);

-- Password resets: service_role only
drop policy if exists "password_resets_service_role_all" on public.password_resets;
create policy "password_resets_service_role_all"
    on public.password_resets
    for all
    to service_role
    using (true)
    with check (true);

-- 5. Gateway rate-limit & concurrency configuration (singleton row id = 'default')
create table if not exists public.gateway_rate_limits (
    id text primary key default 'default',
    enabled boolean not null default true,
    global_rpm integer not null default 120,
    per_user_rpm integer not null default 60,
    max_concurrent integer not null default 50,
    updated_at timestamptz not null default now(),
    updated_by uuid null
);

alter table public.gateway_rate_limits enable row level security;

drop policy if exists "gateway_rate_limits_service_role_all" on public.gateway_rate_limits;
create policy "gateway_rate_limits_service_role_all"
    on public.gateway_rate_limits
    for all
    to service_role
    using (true)
    with check (true);
