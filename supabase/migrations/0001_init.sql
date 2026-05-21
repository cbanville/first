-- SoundMap MVP — initial schema for Supabase (Postgres + PostGIS)
-- Applied via `supabase db push` or the local stack on `supabase start`.
--
-- Auth model: the spotify-auth Edge Function mints a Supabase-compatible JWT
-- whose `sub` claim equals users.id. RLS policies below compare auth.uid()
-- (the JWT sub) against the owning row, so each user can only read/write their
-- own data. We deliberately do NOT foreign-key to auth.users because identities
-- originate from Spotify, not Supabase Auth's email/password store.
--
-- Secrets: the Spotify refresh token lives in the `private` schema, which is NOT
-- in the API's exposed schemas (see config.toml) and is not granted to anon /
-- authenticated. Only the service role (Edge Functions) can read it. We avoid
-- column-level revokes on a client-readable table because a table-level SELECT
-- grant overrides them.

-- ── Extensions ───────────────────────────────────────────────────────────────
create extension if not exists "pgcrypto";   -- gen_random_uuid()
create extension if not exists postgis;       -- spatial types + DBSCAN clustering

create schema if not exists private;

-- ── Users ────────────────────────────────────────────────────────────────────
create table if not exists public.users (
  id               uuid primary key default gen_random_uuid(),
  spotify_user_id  text unique not null,
  display_name     text,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);

create index if not exists idx_users_spotify_user_id on public.users (spotify_user_id);

-- Spotify refresh tokens — server-side only, never exposed through the API.
create table if not exists private.spotify_tokens (
  user_id       uuid primary key references public.users (id) on delete cascade,
  refresh_token text not null,
  updated_at    timestamptz not null default now()
);

-- ── Plays ────────────────────────────────────────────────────────────────────
-- One row per geo-tagged Spotify play event.
create table if not exists public.plays (
  id                uuid primary key default gen_random_uuid(),
  user_id           uuid not null references public.users (id) on delete cascade,
  spotify_track_id  text not null,
  track_name        text not null,
  artist_name       text not null,
  album_art_url     text,
  played_at         timestamptz not null,
  lat               double precision not null,
  lng               double precision not null,
  -- Generated spatial column for PostGIS DBSCAN trip clustering (Phase 4).
  geom              geography(Point, 4326)
                      generated always as (st_setsrid(st_makepoint(lng, lat), 4326)::geography) stored,
  trip_id           uuid,
  synced_at         timestamptz not null default now(),
  -- Spotify's recently-played can return duplicate/inaccurate played_at values;
  -- this constraint dedupes identical (track, timestamp) pairs per user.
  unique (user_id, spotify_track_id, played_at)
);

create index if not exists idx_plays_user_id   on public.plays (user_id);
create index if not exists idx_plays_played_at on public.plays (user_id, played_at desc);
create index if not exists idx_plays_trip_id   on public.plays (trip_id);
create index if not exists idx_plays_geom      on public.plays using gist (geom);

-- ── Trips ────────────────────────────────────────────────────────────────────
create table if not exists public.trips (
  id                  uuid primary key default gen_random_uuid(),
  user_id             uuid not null references public.users (id) on delete cascade,
  name                text not null,
  started_at          timestamptz not null,
  ended_at            timestamptz not null,
  centroid_lat        double precision,
  centroid_lng        double precision,
  play_count          int not null default 0,
  spotify_playlist_id text,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now()
);

create index if not exists idx_trips_user_id    on public.trips (user_id);
create index if not exists idx_trips_started_at on public.trips (user_id, started_at desc);

alter table public.plays
  drop constraint if exists plays_trip_id_fkey;
alter table public.plays
  add constraint plays_trip_id_fkey
  foreign key (trip_id) references public.trips (id) on delete set null;

-- ── Row-Level Security ───────────────────────────────────────────────────────
alter table public.users enable row level security;
alter table public.plays enable row level security;
alter table public.trips enable row level security;

-- Users: a user may read/update only their own row.
drop policy if exists "users_select_own" on public.users;
create policy "users_select_own" on public.users
  for select using (auth.uid() = id);

drop policy if exists "users_update_own" on public.users;
create policy "users_update_own" on public.users
  for update using (auth.uid() = id);

-- Plays: full CRUD scoped to the owner.
drop policy if exists "plays_select_own" on public.plays;
create policy "plays_select_own" on public.plays
  for select using (auth.uid() = user_id);

drop policy if exists "plays_insert_own" on public.plays;
create policy "plays_insert_own" on public.plays
  for insert with check (auth.uid() = user_id);

drop policy if exists "plays_update_own" on public.plays;
create policy "plays_update_own" on public.plays
  for update using (auth.uid() = user_id);

drop policy if exists "plays_delete_own" on public.plays;
create policy "plays_delete_own" on public.plays
  for delete using (auth.uid() = user_id);

-- Trips: read-only for clients (created/updated server-side by Edge Functions).
drop policy if exists "trips_select_own" on public.trips;
create policy "trips_select_own" on public.trips
  for select using (auth.uid() = user_id);

-- ── Grants ───────────────────────────────────────────────────────────────────
-- Public schema: clients (authenticated) get table privileges; RLS scopes rows.
grant usage on schema public to anon, authenticated;
grant select, update on public.users to authenticated;
grant select, insert, update, delete on public.plays to authenticated;
grant select on public.trips to authenticated;

-- Private schema: only the service role (Edge Functions) may touch tokens.
-- Not granted to anon/authenticated and not in the API's exposed schemas.
grant usage on schema private to service_role;
grant select, insert, update, delete on private.spotify_tokens to service_role;
