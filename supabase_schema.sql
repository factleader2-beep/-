-- Optional TEAM database. Admin must enable Email Auth and insert the first
-- approved team member from the SQL editor (service role / console) manually.
-- Never publish embargo data to GitHub Pages or public_feed.json.
create extension if not exists pgcrypto;
create schema if not exists private;

create table if not exists public.desk_members (
  id uuid primary key references auth.users(id) on delete cascade,
  display_name text not null,
  email text not null,
  role text not null default 'viewer' check(role in ('admin','editor','viewer')),
  active boolean not null default false,
  created_at timestamptz not null default now()
);

-- SECURITY DEFINER bypasses table RLS for the single current-user lookup;
-- prevents infinite recursion and keeps another user's role inaccessible.
create or replace function private.member_role()
returns text language sql stable security definer set search_path = '' as $$
  select d.role from public.desk_members d
  where d.id = (select auth.uid()) and d.active = true
  limit 1
$$;
revoke all on function private.member_role() from public, anon;
grant usage on schema private to authenticated;
grant execute on function private.member_role() to authenticated;

create table if not exists public.news_articles (
  id uuid primary key default gen_random_uuid(),
  title text not null,
  summary text,
  url text,
  original_link text,
  source text,
  source_section text,
  published_at timestamptz,
  importance text default '일반',
  matched_keywords text[] not null default '{}',
  created_at timestamptz not null default now()
);
create table if not exists public.press_schedules (
  id uuid primary key default gen_random_uuid(),
  agency text not null,
  title text not null,
  kind text default '보도자료',
  scheduled_date date not null,
  scheduled_time time,
  embargo_date date,
  embargo_time time,
  location text,
  owner_label text,
  status text default '예정',
  notes text,
  source_text text,
  created_at timestamptz not null default now()
);
create table if not exists public.story_pitches (
  id uuid primary key default gen_random_uuid(),
  title text not null,
  summary text,
  category text,
  status text default '후보',
  priority text default '보통',
  owner_label text,
  next_action text,
  due_date date,
  source_url text,
  source_news_id uuid,
  created_at timestamptz not null default now()
);
create table if not exists public.watch_keywords (
  id uuid primary key default gen_random_uuid(),
  group_name text not null,
  term text not null,
  is_priority boolean not null default false,
  enabled boolean not null default true,
  created_at timestamptz not null default now()
);
create table if not exists public.sync_runs (
  id uuid primary key default gen_random_uuid(),
  started_at timestamptz default now(),
  finished_at timestamptz,
  status text,
  notes text,
  created_at timestamptz not null default now()
);

alter table public.desk_members enable row level security;
alter table public.news_articles enable row level security;
alter table public.press_schedules enable row level security;
alter table public.story_pitches enable row level security;
alter table public.watch_keywords enable row level security;
alter table public.sync_runs enable row level security;

create policy "approved teammates can view members" on public.desk_members
for select to authenticated using(private.member_role() in ('admin','editor','viewer'));
create policy "admins can insert members" on public.desk_members
for insert to authenticated with check(private.member_role()='admin');
create policy "admins can update members" on public.desk_members
for update to authenticated using(private.member_role()='admin') with check(private.member_role()='admin');
create policy "admins can delete members" on public.desk_members
for delete to authenticated using(private.member_role()='admin');

create policy "approved teammates read news" on public.news_articles
for select to authenticated using(private.member_role() in ('admin','editor','viewer'));
create policy "admins write news" on public.news_articles
for all to authenticated using(private.member_role()='admin') with check(private.member_role()='admin');

create policy "approved teammates read schedules" on public.press_schedules
for select to authenticated using(private.member_role() in ('admin','editor','viewer'));
create policy "editors change schedules" on public.press_schedules
for all to authenticated using(private.member_role() in ('admin','editor')) with check(private.member_role() in ('admin','editor'));

create policy "approved teammates read pitches" on public.story_pitches
for select to authenticated using(private.member_role() in ('admin','editor','viewer'));
create policy "editors change pitches" on public.story_pitches
for all to authenticated using(private.member_role() in ('admin','editor')) with check(private.member_role() in ('admin','editor'));

create policy "approved teammates read keywords" on public.watch_keywords
for select to authenticated using(private.member_role() in ('admin','editor','viewer'));
create policy "admins change keywords" on public.watch_keywords
for all to authenticated using(private.member_role()='admin') with check(private.member_role()='admin');

create policy "approved teammates read sync" on public.sync_runs
for select to authenticated using(private.member_role() in ('admin','editor','viewer'));
create policy "admins change sync" on public.sync_runs
for all to authenticated using(private.member_role()='admin') with check(private.member_role()='admin');

-- First admin: Auth > Users > create user, copy UUID, then run in SQL editor:
-- INSERT INTO public.desk_members(id,display_name,email,role,active)
-- VALUES ('AUTH-USER-UUID','관리자','email@example.com','admin',true);
