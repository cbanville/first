/**
 * Users routes — all protected by authenticate middleware.
 *
 * GET    /api/users/me    — fetch current user profile
 * DELETE /api/users/me    — GDPR delete: wipe all user data
 */
import { Router, Request, Response } from 'express';
import { pool, withTransaction } from '../db';

const router = Router();

// ── GET /api/users/me ─────────────────────────────────────────────────────────
router.get('/me', async (req: Request, res: Response): Promise<void> => {
  try {
    const { rows } = await pool.query(
      `SELECT
         spotify_user_id AS "spotifyUserId",
         display_name    AS "displayName",
         created_at      AS "createdAt"
       FROM users WHERE id = $1`,
      [req.userId],
    );

    if (rows.length === 0) {
      res.status(404).json({ error: 'User not found' });
      return;
    }

    res.json(rows[0]);
  } catch (err) {
    console.error('GET /api/users/me error:', err);
    res.status(500).json({ error: 'Failed to fetch profile' });
  }
});

// ── DELETE /api/users/me ──────────────────────────────────────────────────────
// GDPR right-to-erasure: deletes the user and all associated plays/trips
// via CASCADE. Called from the Settings screen "Delete All My Data" flow.
router.delete('/me', async (req: Request, res: Response): Promise<void> => {
  try {
    await withTransaction(async (client) => {
      // CASCADE on plays and trips is defined in the schema,
      // but we delete explicitly here for auditability.
      await client.query('DELETE FROM plays WHERE user_id = $1', [req.userId]);
      await client.query('DELETE FROM trips WHERE user_id = $1', [req.userId]);
      await client.query('DELETE FROM users WHERE id = $1', [req.userId]);
    });

    res.status(204).send();
  } catch (err) {
    console.error('DELETE /api/users/me error:', err);
    res.status(500).json({ error: 'Failed to delete account' });
  }
});

export default router;
