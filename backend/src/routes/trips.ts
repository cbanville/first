/**
 * Trips routes — Phase 1 skeleton.
 * Full trip detection logic is implemented in Phase 4.
 *
 * GET  /api/trips         — list trips for current user
 * GET  /api/trips/:id     — get single trip with top tracks
 * POST /api/trips/detect  — trigger server-side trip detection
 */
import { Router, Request, Response } from 'express';
import { pool } from '../db';

const router = Router();

// ── GET /api/trips ────────────────────────────────────────────────────────────
router.get('/', async (req: Request, res: Response): Promise<void> => {
  try {
    const { rows } = await pool.query(
      `SELECT
         id,
         name,
         started_at          AS "startedAt",
         ended_at            AS "endedAt",
         centroid_lat        AS "centroidLat",
         centroid_lng        AS "centroidLng",
         play_count          AS "playCount",
         spotify_playlist_id AS "spotifyPlaylistId"
       FROM trips
       WHERE user_id = $1
       ORDER BY started_at DESC`,
      [req.userId],
    );
    res.json({ trips: rows });
  } catch (err) {
    console.error('GET /api/trips error:', err);
    res.status(500).json({ error: 'Failed to fetch trips' });
  }
});

// ── GET /api/trips/:id ────────────────────────────────────────────────────────
router.get('/:id', async (req: Request, res: Response): Promise<void> => {
  const { id } = req.params;
  try {
    const { rows: tripRows } = await pool.query(
      `SELECT
         id,
         name,
         started_at          AS "startedAt",
         ended_at            AS "endedAt",
         centroid_lat        AS "centroidLat",
         centroid_lng        AS "centroidLng",
         play_count          AS "playCount",
         spotify_playlist_id AS "spotifyPlaylistId"
       FROM trips WHERE id = $1 AND user_id = $2`,
      [id, req.userId],
    );

    if (tripRows.length === 0) {
      res.status(404).json({ error: 'Trip not found' });
      return;
    }

    // Top 5 tracks for this trip
    const { rows: topTracks } = await pool.query(
      `SELECT
         spotify_track_id AS "trackId",
         track_name       AS "trackName",
         artist_name      AS "artistName",
         album_art_url    AS "albumArtUrl",
         COUNT(*)         AS plays
       FROM plays
       WHERE trip_id = $1 AND user_id = $2
       GROUP BY spotify_track_id, track_name, artist_name, album_art_url
       ORDER BY plays DESC
       LIMIT 5`,
      [id, req.userId],
    );

    res.json({ trip: tripRows[0], topTracks });
  } catch (err) {
    console.error('GET /api/trips/:id error:', err);
    res.status(500).json({ error: 'Failed to fetch trip' });
  }
});

// ── POST /api/trips/detect ────────────────────────────────────────────────────
// Placeholder — full DBSCAN / time-distance clustering in Phase 4.
router.post('/detect', async (_req: Request, res: Response): Promise<void> => {
  res.status(501).json({ message: 'Trip detection implemented in Phase 4' });
});

export default router;
