# SoundMap

> Your travels. Your music. Your memories.

SoundMap automatically pins every Spotify track you listen to on the map where you heard it — building a living, interactive musical diary of your travels.

## Architecture

```
soundmap/
├── mobile/      # React Native (Expo) — iOS & Android
└── backend/     # Node.js / Express — API, DB, Spotify integration
```

## Phase 1 — Foundation (current)

- [x] Expo app scaffold with TypeScript
- [x] Spotify OAuth 2.0 PKCE flow via `expo-auth-session`
- [x] Secure token storage with `expo-secure-store`
- [x] Navigation: Splash → Location Permission → Main (Map / Trips / Settings)
- [x] Express backend with PostgreSQL schema (`users`, `plays`, `trips`)
- [x] `/api/auth/callback` — PKCE code exchange
- [x] `/api/auth/refresh` — silent token refresh
- [x] `/api/plays` — batch ingest + fetch geo-tagged plays
- [x] `/api/users/me` — profile + GDPR delete
- [x] `/api/trips` — list + detail skeleton

## Phases 2–5 (upcoming)

| Phase | Focus |
|-------|-------|
| 2 | Background capture: `expo-task-manager` + `expo-background-fetch`, SQLite offline queue |
| 3 | Map pins with clustering, bottom sheet track detail, Spotify deep links |
| 4 | Server-side trip detection (DBSCAN / time+distance), Trip List & Detail screens |
| 5 | Playlist generation, polish, onboarding, TestFlight / Play Store prep |

---

## Getting Started

### Prerequisites

- Node.js 20+
- [Expo CLI](https://docs.expo.dev/get-started/installation/)
- PostgreSQL 14+
- A [Spotify Developer App](https://developer.spotify.com/dashboard)

### Mobile

```bash
cd mobile
cp .env.example .env          # fill in your Spotify client ID and API URL
npm install
npx expo start
```

### Backend

```bash
cd backend
cp .env.example .env          # fill in DB URL and Spotify credentials
npm install
npm run db:migrate            # creates tables
npm run dev                   # starts on http://localhost:3000
```

### Spotify Developer Dashboard setup

1. Create a new app at https://developer.spotify.com/dashboard
2. Note the **Client ID** (mobile) and **Client Secret** (backend only)
3. Add these **Redirect URIs**:
   - `soundmap://auth` (production)
   - `exp://localhost:8081/--/auth` (Expo Go local dev)
4. Enable the required scopes (handled automatically by the app):
   - `user-read-recently-played`
   - `user-read-playback-state`
   - `playlist-modify-public`
   - `playlist-modify-private`

> **Note:** In Development Mode, Spotify limits your app to 25 users. Apply for Extended Quota Mode before launch.

---

## API Reference (Phase 1)

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `POST` | `/api/auth/callback` | Public | Exchange PKCE code for tokens |
| `POST` | `/api/auth/refresh` | Public | Refresh expired access token |
| `GET`  | `/api/plays` | Bearer | Fetch geo-tagged plays |
| `POST` | `/api/plays` | Bearer | Batch ingest plays from queue |
| `GET`  | `/api/users/me` | Bearer | Current user profile |
| `DELETE` | `/api/users/me` | Bearer | GDPR data deletion |
| `GET`  | `/api/trips` | Bearer | List all trips |
| `GET`  | `/api/trips/:id` | Bearer | Trip detail + top tracks |

---

## Privacy

- Location is captured **only at the moment of a Spotify play event** — not continuously.
- Refresh tokens are stored server-side only, never in the mobile client.
- All data is deletable on request via `DELETE /api/users/me`.
- See the full privacy policy (in-app, Phase 5).
