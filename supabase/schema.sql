-- ZYTKAVERSE community accounts and redeem-code feedback
-- Run this in Supabase SQL Editor after creating the project.

create extension if not exists pgcrypto;

create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  username text unique,
  display_name text,
  avatar_url text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint username_length check (username is null or char_length(username) between 3 and 24)
);

create table if not exists public.code_feedback (
  id uuid primary key default gen_random_uuid(),
  game text not null check (game in ('oh', 'wwm')),
  code text not null,
  user_id uuid not null references auth.users(id) on delete cascade,
  status text not null check (status in ('working', 'not_working', 'expired', 'already_redeemed')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (game, code, user_id)
);

create index if not exists code_feedback_lookup_idx
  on public.code_feedback (game, lower(code), status);

create table if not exists public.comments (
  id uuid primary key default gen_random_uuid(),
  game text not null check (game in ('oh', 'wwm')),
  code text not null,
  user_id uuid not null references auth.users(id) on delete cascade,
  body text not null check (char_length(body) between 1 and 1000),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  deleted_at timestamptz
);

create index if not exists comments_code_idx
  on public.comments (game, lower(code), created_at desc);

alter table public.profiles enable row level security;
alter table public.code_feedback enable row level security;
alter table public.comments enable row level security;

-- Profiles are readable by visitors; users can only edit their own profile.
create policy "Profiles are public"
  on public.profiles for select using (true);

create policy "Users insert own profile"
  on public.profiles for insert to authenticated
  with check (auth.uid() = id);

create policy "Users update own profile"
  on public.profiles for update to authenticated
  using (auth.uid() = id) with check (auth.uid() = id);

-- Feedback can be read publicly; signed-in users can submit/update only their own feedback.
create policy "Feedback is public"
  on public.code_feedback for select using (true);

create policy "Users submit own feedback"
  on public.code_feedback for insert to authenticated
  with check (auth.uid() = user_id);

create policy "Users update own feedback"
  on public.code_feedback for update to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

create policy "Users delete own feedback"
  on public.code_feedback for delete to authenticated
  using (auth.uid() = user_id);

-- Comments are publicly readable; only the author can add, edit or delete their own.
create policy "Visible comments are public"
  on public.comments for select using (deleted_at is null);

create policy "Signed-in users add comments"
  on public.comments for insert to authenticated
  with check (auth.uid() = user_id);

create policy "Authors edit own comments"
  on public.comments for update to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

create policy "Authors delete own comments"
  on public.comments for delete to authenticated
  using (auth.uid() = user_id);

-- Create a profile automatically for new accounts.
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (id, display_name, avatar_url)
  values (
    new.id,
    coalesce(new.raw_user_meta_data ->> 'name', new.raw_user_meta_data ->> 'full_name'),
    new.raw_user_meta_data ->> 'avatar_url'
  )
  on conflict (id) do nothing;
  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute procedure public.handle_new_user();

-- Keep profile updates timestamped.
create or replace function public.set_updated_at()
returns trigger language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists profiles_set_updated_at on public.profiles;
create trigger profiles_set_updated_at before update on public.profiles
for each row execute procedure public.set_updated_at();

drop trigger if exists feedback_set_updated_at on public.code_feedback;
create trigger feedback_set_updated_at before update on public.code_feedback
for each row execute procedure public.set_updated_at();
