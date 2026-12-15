-- JARVIS Universal: shared, synchronized user data.
-- Runs on Supabase (SQL editor or `supabase db push`) and on plain Postgres after 000_local_supabase_stub.sql.
-- Every table has row-level security: a signed-in user can only see and change their own rows.
-- The backend runs user queries as role `authenticated` with the user's JWT claims, so RLS applies there too.

create extension if not exists pgcrypto;
create schema if not exists jarvis;
grant usage on schema jarvis to authenticated;

-- ---------- profiles ----------
create table if not exists jarvis.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  display_name text not null default 'Sir',
  language text not null default 'auto' check (language in ('auto', 'en', 'hi')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create or replace function jarvis.handle_new_user() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into jarvis.profiles (id, display_name)
  values (new.id, coalesce(new.raw_user_meta_data ->> 'display_name', split_part(coalesce(new.email, 'Sir'), '@', 1)))
  on conflict (id) do nothing;
  return new;
end $$;

drop trigger if exists jarvis_on_auth_user_created on auth.users;
create trigger jarvis_on_auth_user_created after insert on auth.users
  for each row execute function jarvis.handle_new_user();

-- ---------- devices ----------
create table if not exists jarvis.devices (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null check (char_length(name) between 1 and 80),
  platform text not null check (platform in ('windows', 'android', 'ios', 'macos', 'linux', 'web')),
  kind text not null default 'app' check (kind in ('app', 'agent')),
  capabilities jsonb not null default '[]'::jsonb,
  token_hash text not null unique,             -- sha256 of the device token; the token itself is never stored
  status jsonb not null default '{}'::jsonb,   -- last reported battery/cpu/etc.
  online boolean not null default false,
  last_seen timestamptz,
  revoked_at timestamptz,
  created_at timestamptz not null default now()
);
create index if not exists devices_user_idx on jarvis.devices(user_id);

-- ---------- conversations & messages ----------
create table if not exists jarvis.conversations (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  title text not null default 'New conversation',
  summary text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists conversations_user_idx on jarvis.conversations(user_id, updated_at desc);

create table if not exists jarvis.messages (
  id bigint generated always as identity primary key,
  conversation_id uuid not null references jarvis.conversations(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null check (role in ('user', 'assistant', 'tool', 'system')),
  content text not null,
  language text,
  device_id uuid references jarvis.devices(id) on delete set null,
  meta jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists messages_conv_idx on jarvis.messages(conversation_id, id);

-- ---------- long-term memory ----------
create table if not exists jarvis.memories (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  kind text not null default 'fact' check (kind in ('fact', 'note', 'preference', 'summary')),
  content text not null check (char_length(content) between 1 and 2000),
  source_device uuid references jarvis.devices(id) on delete set null,
  created_at timestamptz not null default now()
);
create index if not exists memories_user_idx on jarvis.memories(user_id, created_at desc);
create index if not exists memories_fts_idx on jarvis.memories using gin (to_tsvector('simple', content));

-- ---------- preferences ----------
create table if not exists jarvis.preferences (
  user_id uuid not null references auth.users(id) on delete cascade,
  key text not null check (char_length(key) between 1 and 64),
  value jsonb not null,
  updated_at timestamptz not null default now(),
  primary key (user_id, key)
);

-- ---------- tasks (reminders/to-dos and cross-device commands) ----------
create table if not exists jarvis.tasks (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  kind text not null check (kind in ('todo', 'command', 'notify')),
  title text not null check (char_length(title) between 1 and 300),
  payload jsonb not null default '{}'::jsonb,
  source_device uuid references jarvis.devices(id) on delete set null,
  target_device uuid references jarvis.devices(id) on delete cascade,
  status text not null default 'pending'
    check (status in ('pending', 'sent', 'running', 'awaiting_confirmation', 'done', 'failed', 'rejected', 'cancelled')),
  result text,
  due_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists tasks_user_idx on jarvis.tasks(user_id, created_at desc);
create index if not exists tasks_target_idx on jarvis.tasks(target_device, status);

-- ---------- activity / audit log ----------
create table if not exists jarvis.activity_log (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  device_id uuid references jarvis.devices(id) on delete set null,
  action text not null,
  detail jsonb not null default '{}'::jsonb,
  ok boolean not null default true,
  created_at timestamptz not null default now()
);
create index if not exists activity_user_idx on jarvis.activity_log(user_id, id desc);

-- ---------- server-side secrets (user's own cloud AI keys), encrypted by the backend ----------
-- No RLS policy is granted: clients can never read this table, only the backend's owner connection.
create table if not exists jarvis.user_secrets (
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null check (name in ('gemini_api_key', 'groq_api_key', 'openrouter_api_key')),
  ciphertext text not null,
  updated_at timestamptz not null default now(),
  primary key (user_id, name)
);

-- ---------- local auth mode only (when the backend is not connected to Supabase Auth) ----------
create table if not exists jarvis.local_credentials (
  user_id uuid primary key references auth.users(id) on delete cascade,
  password_hash text not null
);

-- ---------- row-level security ----------
do $$
declare t text;
begin
  foreach t in array array['profiles','devices','conversations','messages','memories','preferences',
                           'tasks','activity_log','user_secrets','local_credentials'] loop
    execute format('alter table jarvis.%I enable row level security', t);
  end loop;
end $$;

-- profiles: key is id
drop policy if exists own_rows on jarvis.profiles;
create policy own_rows on jarvis.profiles for all to authenticated
  using (id = (select auth.uid())) with check (id = (select auth.uid()));

do $$
declare t text;
begin
  foreach t in array array['devices','conversations','messages','memories','preferences','tasks','activity_log'] loop
    execute format('drop policy if exists own_rows on jarvis.%I', t);
    execute format('create policy own_rows on jarvis.%I for all to authenticated
                    using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()))', t);
  end loop;
end $$;

-- Activity log is append-only for clients.
revoke update, delete on jarvis.activity_log from authenticated;

grant select, insert, update, delete on
  jarvis.profiles, jarvis.devices, jarvis.conversations, jarvis.messages, jarvis.memories,
  jarvis.preferences, jarvis.tasks to authenticated;
grant select, insert on jarvis.activity_log to authenticated;
grant usage, select on all sequences in schema jarvis to authenticated;

-- updated_at maintenance
create or replace function jarvis.touch_updated_at() returns trigger language plpgsql as $$
begin new.updated_at = now(); return new; end $$;
do $$
declare t text;
begin
  foreach t in array array['profiles','conversations','preferences','tasks'] loop
    execute format('drop trigger if exists touch on jarvis.%I', t);
    execute format('create trigger touch before update on jarvis.%I for each row execute function jarvis.touch_updated_at()', t);
  end loop;
end $$;
