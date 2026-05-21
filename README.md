# SoundMap

> Your travels. Your music. Your memories.

SoundMap automatically pins every Spotify track you listen to on the map where you heard it — building a living, interactive musical diary of your travels.

> **Naming note:** The product name is an open decision. The PRD research flags
> trademark/App Store collision risk for the proposed rename to "Sona"; the code
> currently uses "SoundMap". See [`PRD-UPDATES.md`](./PRD-UPDATES.md) §Naming.

## Architecture

```
soundmap/
├── mobile/      # React Native (Expo SDK 51) — iOS & Android
└── supabase/    # Managed Postgres + PostGIS, Auth (RLS), Edge Functions (Deno)
```

The backend is **Supabase** (managed Postgres + PostGIS). Spotify OAuth token
exchange/refresh and GDPR deletion run as **Edge Functions** so the Spotify
client secret and refresh tokens never reach the device. Refresh tokens live in
a `private` schema that PostgREST never exposes — only Edge Functions (via a
direct DB connection) can read them. The app reads/writes plays directly via the
Supabase client under Row-Level Security.

## Phase 1 — Foundation (current)

- [x] Expo app scaffold with TypeScript
- [x] Spotify OAuth 2.0 PKCE flow via `expo-auth-session`
- [x] Secure token storage with `expo-secure-store`
- [x] Navigation: Splash → Location Permission → Main (Map / Trips / Settings)
- [x] Supabase schema (`users`, `plays`, `trips`) with PostGIS + RLS policies
- [x] `spotify-auth` Edge Function — PKCE exchange, user upsert, Supabase JWT mint
- [x] `spotify-refresh` Edge Function — silent Spotify + Supabase token refresh
- [x] `delete-account` Edge Function — GDPR right-to-erasure
- [x] Plays read/write via Supabase client (RLS-scoped)
- [x] Apple Privacy Manifest + 2025 Guideline 5.1.1 permission copy

## Phases 2–5 (upcoming)

| Phase | Focus |
|-------|-------|
| 2 | Background capture: location-event-triggered task + SQLite offline queue. Migrate `expo-background-fetch` → `expo-background-task` (requires SDK 53+). |
| 3 | Map pins with clustering, bottom sheet track detail, Spotify deep links |
| 4 | Server-side trip detection (PostGIS `ST_ClusterDBSCAN`), Trip List & Detail screens |
| 5 | Playlist generation via `POST /v1/me/playlists`, polish, store prep |

---

## Getting Started

### Prerequisites

- Node.js 20+
- [Expo CLI](https://docs.expo.dev/get-started/installation/)
- [Supabase CLI](https://supabase.com/docs/guides/cli)
- A [Spotify Developer App](https://developer.spotify.com/dashboard)

### Supabase

```bash
cd supabase
cp .env.example .env          # fill in Spotify + Supabase secrets (gitignored)
supabase start                # local Postgres + PostGIS + Studio
supabase db push              # apply migrations/0001_init.sql
supabase functions serve --env-file ./.env   # run Edge Functions locally
```

Deploy:

```bash
supabase link --project-ref <ref>
supabase db push
supabase functions deploy spotify-auth spotify-refresh delete-account
# APP_JWT_SECRET must equal the project JWT secret (Settings -> API -> JWT Secret)
supabase secrets set SPOTIFY_CLIENT_ID=... SPOTIFY_CLIENT_SECRET=... APP_JWT_SECRET=...
```

> Local default keys (URL, anon key, JWT secret) are pre-filled in the `.env`
> files. Run `supabase status` after `supabase start` to confirm them for your
> CLI version.

### Mobile

```bash
cd mobile
cp .env.example .env          # fill in Spotify client ID + Supabase URL/anon key
npm install
npx expo start
```

### Spotify Developer Dashboard setup

1. Create a new app at https://developer.spotify.com/dashboard
2. Note the **Client ID** (mobile + functions) and **Client Secret** (functions only)
3. Add redirect URIs: `soundmap://auth` and (for Expo Go) `exp://localhost:8081/--/auth`
4. Scopes used: `user-read-recently-played`, `user-read-playback-state`,
   `playlist-modify-public`, `playlist-modify-private`

> **⚠️ Distribution blocker:** Spotify dev mode is now ~5 users (Premium-only)
> and extended quota requires a registered org with 250k+ MAU. Public App Store
> distribution is **not** a valid milestone as scoped. See [`PRD-UPDATES.md`](./PRD-UPDATES.md) §Spotify Quota.

---

## Edge Functions

| Function | Auth | Description |
|----------|------|-------------|
| `spotify-auth` | anon | Exchange PKCE code → tokens, upsert user, mint Supabase JWT |
| `spotify-refresh` | Supabase JWT | Refresh Spotify + Supabase tokens server-side |
| `delete-account` | Supabase JWT | GDPR delete (user + cascade plays/trips) |

Data tables (`plays`, `trips`, `users`) are accessed directly via the Supabase
client under RLS — each user can only see their own rows.

---

## Privacy

- Location is captured **only at the moment of a Spotify play event** — not continuously.
- Spotify refresh tokens live in a `private` schema unreachable via the API; only Edge Functions can read them.
- All data is deletable via the `delete-account` Edge Function.
- No ML training on listening data; no third-party sharing (per Spotify Developer Terms).
