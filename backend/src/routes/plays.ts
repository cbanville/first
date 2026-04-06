/**
 * Plays routes — all protected by authenticate middleware.
 *
 * POST /api/plays        — batch-ingest geo-tagged plays from mobile SQLite queue
 * GET  /api/plays        — fetch plays for the map screen (with optional filters)
 */
import { Router, Request, Response } from 'express';
import { pool } from '../db';

const router = Router();

interface PlayInput {
  trackId: string;
  trackName: string;
  artistName: string;
  albumArtUrl?: string;
  playedAt: string;  // ISO 8601
  lat: number;
  lng: number;
}

// ── POST /api/plays ───────────────────────────────────────────────────────────
// Accepts a batch of plays from the mobile offline queue.
// Uses INSERT … ON CONFLICT DO NOTHING to safely handle retries.
router.post('/', async (req: Request, res: Response): Promise<void> => {
  const { plays } = req.body as { plays?: PlayInput[] };

  if (!Array.isArray(plays) || plays.length === 0) {
    res.status(400).json({ error: 'plays must be a non-empty array' });
    return;
  }

  // Validate each play
  for (const play of plays) {
    if (
      typeof play.trackId !== 'string' ||
      typeof play.trackName !== 'string' ||
      typeof play.artistName !== 'string' ||
      typeof play.playedAt !== 'string' ||
      typeof play.lat !== 'number' ||
      typeof play.lng !== 'number'
    ) {
      res.status(400).json({ error: 'Each play must have trackId, trackName, artistName, playedAt, lat, lng' });
      return;
    }
  }

  try {
    // Bulk insert using unnest for efficiency
    await pool.query(
      `INSERT INTO plays
         (user_id, spotify_track_id, track_name, artist_name, album_art_url, played_at, lat, lng)
       SELECT
         $1,
         UNNEST($2::text[]),
         UNNEST($3::text[]),
         UNNEST($4::text[]),
         UNNEST($5::text[]),
         UNNEST($6::timestamptz[]),
         UNNEST($7::float8[]),
         UNNEST($8::float8[])
       ON CONFLICT (user_id, spotify_track_id, played_at) DO NOTHING`,
      [
        req.userId,
        plays.map((p) => p.trackId),
        plays.map((p) => p.trackName),
        plays.map((p) => p.artistName),
        plays.map((p) => p.albumArtUrl ?? null),
        plays.map((p) => p.playedAt),
        plays.map((p) => p.lat),
        plays.map((p) => p.lng),
      ],
    );

    res.status(201).json({ synced: plays.length });
  } catch (err) {
    console.error('POST /api/plays error:', err);
    res.status(500).json({ error: 'Failed to save plays' });
  }
});

// ── GET /api/plays ────────────────────────────────────────────────────────────
// Returns geo-tagged plays for the authenticated user.
// Query params:
//   since  — ISO 8601 date string (e.g. ?since=2026-01-01T00:00:00Z)
//   until  — ISO 8601 date string
//   tripId — UUID
//   limit  — default 500, max 2000
router.get('/', async (req: Request, res: Response): Promise<void> => {
  const { since, until, tripId, limit: limitStr } = req.query;
  const limit = Math.min(Number(limitStr ?? 500), 2000);

  const conditions: string[] = ['user_id = $1'];
  const values: unknown[] = [req.userId];
  let idx = 2;

  if (since) {
    conditions.push(`played_at >= $${idx++}`);
    values.push(since);
  }
  if (until) {
    conditions.push(`played_at <= $${idx++}`);
    values.push(until);
  }
  if (tripId) {
    conditions.push(`trip_id = $${idx++}`);
    values.push(tripId);
  }

  values.push(limit);

  try {
    const { rows } = await pool.query(
      `SELECT
         id,
         spotify_track_id AS "trackId",
         track_name       AS "trackName",
         artist_name      AS "artistName",
         album_art_url    AS "albumArtUrl",
         played_at        AS "playedAt",
         lat,
         lng,
         trip_id          AS "tripId"
       FROM plays
       WHERE ${conditions.join(' AND ')}
       ORDER BY played_at DESC
       LIMIT $${idx}`,
      values,
    );

    res.json({ plays: rows });
  } catch (err) {
    console.error('GET /api/plays error:', err);
    res.status(500).json({ error: 'Failed to fetch plays' });
  }
});

export default router;
