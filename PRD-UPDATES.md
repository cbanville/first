# SoundMap PRD — 2025–2026 Research Updates & Applied Decisions

This document captures the findings from the 2025–2026 PRD research review and
records which recommendations were **applied to the codebase**, which are
**deferred decisions**, and which remain **PRD-only / future-phase** notes.

Status legend: ✅ applied · 🟡 deferred (decision logged) · 📋 PRD-only / future phase

---

## 1. Spotify Integration

### 1.1 Removed endpoint — `POST /v1/users/{user_id}/playlists` ✅ (guarded)
The user-scoped playlist creation endpoint was **removed** (Feb 2026 changelog).
Playlist creation is Phase 5 and not yet implemented, so there was nothing to
change in active code. To prevent regressions, the shared Spotify helper documents
and exports the correct endpoint:
- `supabase/functions/_shared/spotify.ts` → `PLAYLIST_CREATE_URL = .../v1/me/playlists`
  with a header comment warning against the removed endpoint.

### 1.2 Nov 27, 2024 deprecations 📋
Audio Features, Audio Analysis, Recommendations, Related Artists, Featured/Category
Playlists, and 30s previews are gone for new apps. **SoundMap's MVP depends on none
of these.** Do not add features atop them. (See §"Non-Dependencies" below.)

### 1.3 🚨 Quota mode — distribution blocker 🟡 (strategy pending)
- Dev mode: now ~**5 users**, app owner must hold **Spotify Premium**.
- Extended quota (since May 15, 2025): **registered orgs only, 250k+ MAU**.
- **Implication:** Public App Store launch is not a valid milestone as scoped.
- **Decision needed (Option A–D):** A = personal/closed beta ≤5 users (recommended
  for MVP); B = pivot to user-uploaded Extended Streaming History exports; C =
  hybrid; D = add Apple Music MusicKit as a parallel source.
- **Logged in code:** README carries a prominent distribution-blocker warning.

### 1.4 OAuth/PKCE ✅
PKCE remains correct and is implemented (`expo-auth-session` + `spotify-auth`
Edge Function holding the client secret). Re-review Spotify Developer Terms
(updated May 15, 2025) before launch.

### 1.5 Rate limits 📋
Honor `Retry-After` on 429 with exponential backoff; batch track lookups via
`Get Several Tracks`. To implement in Phase 2 capture loop.

### 1.6 Server-side storage compliance ✅ (foundation)
Storing recently-played joined to GPS is permitted (showing users their own data).
Implemented: refresh token stored in a `private` schema unreachable via the API
(only Edge Functions read it via direct DB); `delete-account` Edge Function for
erasure. **Do not** train ML on listening data or share with third parties.

---

## 2. Mobile Background Location & Tasks

### 2.1 iOS permission copy ✅
`NSLocation*` strings rewritten to the specific 2025 Guideline 5.1.1 wording
("only at the moment a song begins playing… not collected continuously… never
shared"). Applied in `mobile/app.json` (`infoPlist` + `expo-location` plugin).
In-app pre-prompt screen already exists (`LocationPermissionScreen.tsx`).

### 2.2 Android FGS 📋
Phase 2: switch to a **location foreground service with persistent notification**
(not time-based fetch). Declare `FOREGROUND_SERVICE_LOCATION` + Play Console
foreground-service video declaration + privacy-policy URL. Target API 34 min.

### 2.3 expo-background-fetch → expo-background-task 🟡 (deferred to SDK upgrade)
`expo-background-task` requires **Expo SDK 53+**; this project intentionally
stays on **SDK 51** for now, so the swap is deferred. `expo-background-fetch`
remains (an unused Phase 2 dependency). Migrate together with the SDK upgrade.

### 2.4 Battery best practices 📋
Phase 2: significant-location-change + geofencing over high-frequency GPS;
`Accuracy.Balanced`; batch writes; in-app kill switch. Non-goal documented:
no continuous polling when the user hasn't moved.

---

## 3. Competitive Landscape 📋
No app combines real-time Spotify play + GPS → auto-detected-trip playlists.
Adjacent: Polarsteps (travel logging), Google Maps Timeline / Apple "Visited
Places" (iOS 26, no music), Spotify in-app "Listening Stats" (Nov 2025, no
location), stats.fm. **Positioning:** the music × place intersection — "maps your
actual listening to where you were when you listened."

---

## 4. Tech Stack

### 4.1 Backend → Supabase + PostGIS ✅
Migrated from the Express scaffold to **Supabase**:
- `supabase/migrations/0001_init.sql` — PostGIS enabled, `users/plays/trips`,
  generated `geography(Point)` column + GiST index for DBSCAN clustering, RLS
  policies scoped to `auth.uid()`.
- Edge Functions (Deno): `spotify-auth`, `spotify-refresh`, `delete-account`.
- Mobile talks to Supabase via `@supabase/supabase-js` (third-party `accessToken`
  callback) + Edge Functions for auth.

### 4.2 Maps ✅ (unchanged)
Keeping `react-native-maps` for cross-platform parity (vs. alpha `expo-maps`).

### 4.3 Expo SDK / React 🟡 (deferred)
Recommendation was SDK 53/54 + React 19 + Hermes. **Decision: stay on SDK 51**
for now to avoid destabilizing the working scaffold. Revisit as a dedicated
upgrade (also unblocks `expo-background-task` and `expo-maps`).

### 4.4 Auth ✅
`expo-auth-session` (PKCE) + Supabase — implemented.

---

## 5. Privacy & Compliance

### 5.1 Apple Privacy Manifest ✅
Added `ios.privacyManifests` to `mobile/app.json`: required-reason API
declarations (UserDefaults CA92.1, SystemBootTime 35F9.1, FileTimestamp C617.1,
DiskSpace E174.1), precise-location collection (linked, not tracking, app
functionality), `NSPrivacyTracking=false`. Audit per-SDK manifests before
submission.

### 5.2 App Tracking Transparency ✅ (documented)
SoundMap does not track across apps for ads → no ATT prompt; `NSPrivacyTracking=false`.

### 5.3 GDPR ✅ (foundation) / 📋
Consent at onboarding, erasure via `delete-account`, refresh-token protection in
place. To do: documented retention period; prefer EU Supabase region.

### 5.4 DSA / EU AI Act 📋
Not applicable as scoped (no AI models, sub-threshold). Gate any future LLM
features (trip summaries, playlist naming) behind AI Act transparency obligations.

### 5.5 Guideline 5.1.1 ✅ / 📋
Permission copy + pre-prompt done. To do: App Store Review Notes sample text and
graceful degradation when permission denied (skip flow already present).

---

## 6. Naming & Brand Risk 🟡 (deferred)
"Sona" collides with multiple App Store music apps and a USPTO mark (Sona
Technologies, IC 9 music software); poor discoverability (AI-music association).
**Decision: defer.** Code keeps "SoundMap" until the name is resolved before any
public marketing. Consult a trademark attorney; file early if a name is chosen.

---

## 7. Non-Dependencies (Risks Avoided) 📋
SoundMap's MVP deliberately does **not** use: audio features (BPM/valence/energy),
audio analysis, recommendations, related artists, featured/category playlists, or
30s previews — all deprecated for new apps (Nov 27, 2024) with no replacement.

---

## 8. Still Valid from the Original PRD
React Native/Expo, PostgreSQL+PostGIS, the four Spotify scopes, the four core
endpoints (minus user-scoped playlist creation), PKCE auth, justified background
location, and spatial/temporal trip clustering all remain sound. The real
blockers are **policy (Spotify quota)** and **brand (naming)** — not technology.
