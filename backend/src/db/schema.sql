-- SoundMap MVP database schema
-- Run via: psql $DATABASE_URL -f src/db/schema.sql
-- Requires: PostgreSQL 14+ with PostGIS extension (for Phase 4 trip clustering)

-- ── Extensions ───────────────────────────────────────────────────────────────
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
-- PostGIS is used in Phase 4 for DBSCAN trip clustering.
-- Install on Railway: enable the PostGIS plugin in your project settings.
-- CREATE EXTENSION IF NOT EXISTS postgis;

-- ── Users ────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
  id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  spotify_user_id TEXT UNIQUE NOT NULL,
  display_name    TEXT,
  refresh_token   TEXT NOT NULL,           -- encrypted at rest in production
  created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_spotify_user_id ON users (spotify_user_id);

-- ── Plays ────────────────────────────────────────────────────────────────────
-- One row per geo-tagged Spotify play event.
CREATE TABLE IF NOT EXISTS plays (
  id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id         UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  spotify_track_id TEXT NOT NULL,
  track_name      TEXT NOT NULL,
  artist_name     TEXT NOT NULL,
  album_art_url   TEXT,
  played_at       TIMESTAMPTZ NOT NULL,    -- from Spotify's played_at field
  lat             DOUBLE PRECISION NOT NULL,
  lng             DOUBLE PRECISION NOT NULL,
  trip_id         UUID,                    -- populated by trip detection (Phase 4)
  synced_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),

  -- Prevent duplicate plays for the same track at the same timestamp
  UNIQUE (user_id, spotify_track_id, played_at)
);

CREATE INDEX IF NOT EXISTS idx_plays_user_id      ON plays (user_id);
CREATE INDEX IF NOT EXISTS idx_plays_played_at    ON plays (user_id, played_at DESC);
CREATE INDEX IF NOT EXISTS idx_plays_trip_id      ON plays (trip_id);

-- Phase 4: spatial index for PostGIS clustering
-- CREATE INDEX IF NOT EXISTS idx_plays_geom ON plays USING GIST (ST_MakePoint(lng, lat));

-- ── Trips ────────────────────────────────────────────────────────────────────
-- Auto-detected groupings of plays (server-side, Phase 4).
CREATE TABLE IF NOT EXISTS trips (
  id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id         UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  name            TEXT NOT NULL,           -- e.g. "Tokyo, Japan — March 2026"
  started_at      TIMESTAMPTZ NOT NULL,
  ended_at        TIMESTAMPTZ NOT NULL,
  centroid_lat    DOUBLE PRECISION,
  centroid_lng    DOUBLE PRECISION,
  play_count      INT NOT NULL DEFAULT 0,
  spotify_playlist_id TEXT,               -- populated after playlist creation (Phase 5)
  created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_trips_user_id   ON trips (user_id);
CREATE INDEX IF NOT EXISTS idx_trips_started_at ON trips (user_id, started_at DESC);

-- ── Back-fill trip_id FK on plays ────────────────────────────────────────────
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.table_constraints
    WHERE constraint_name = 'plays_trip_id_fkey'
  ) THEN
    ALTER TABLE plays
      ADD CONSTRAINT plays_trip_id_fkey
      FOREIGN KEY (trip_id) REFERENCES trips (id) ON DELETE SET NULL;
  END IF;
END $$;
