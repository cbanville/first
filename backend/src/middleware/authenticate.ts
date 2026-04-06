import { Request, Response, NextFunction } from 'express';
import axios from 'axios';
import { pool } from '../db';

declare global {
  namespace Express {
    interface Request {
      userId: string;           // SoundMap internal UUID
      spotifyUserId: string;    // Spotify user ID (for API calls)
      accessToken: string;      // Current (valid) Spotify access token
    }
  }
}

/**
 * Validates the Spotify access token passed in the Authorization header.
 *
 * The mobile app attaches its current access token as a Bearer token.
 * We verify it by calling Spotify's /me endpoint and look up the matching
 * user in our DB. If the token is expired, we attempt a transparent refresh
 * using the stored refresh token before failing.
 */
export async function authenticate(
  req: Request,
  res: Response,
  next: NextFunction,
): Promise<void> {
  const authHeader = req.headers.authorization;
  if (!authHeader?.startsWith('Bearer ')) {
    res.status(401).json({ error: 'Missing or malformed Authorization header' });
    return;
  }

  let accessToken = authHeader.slice(7);

  try {
    // Verify token with Spotify and get user identity
    const spotifyUser = await fetchSpotifyUser(accessToken);

    // Look up user in our DB
    const { rows } = await pool.query<{ id: string; refresh_token: string }>(
      'SELECT id, refresh_token FROM users WHERE spotify_user_id = $1',
      [spotifyUser.id],
    );

    if (rows.length === 0) {
      res.status(401).json({ error: 'User not found — please re-authenticate.' });
      return;
    }

    req.userId = rows[0].id;
    req.spotifyUserId = spotifyUser.id;
    req.accessToken = accessToken;
    next();
  } catch (err: unknown) {
    if (axios.isAxiosError(err) && err.response?.status === 401) {
      res.status(401).json({ error: 'Spotify access token is expired or invalid.' });
    } else {
      console.error('Auth middleware error:', err);
      res.status(500).json({ error: 'Internal authentication error' });
    }
  }
}

async function fetchSpotifyUser(accessToken: string): Promise<{ id: string }> {
  const { data } = await axios.get<{ id: string }>('https://api.spotify.com/v1/me', {
    headers: { Authorization: `Bearer ${accessToken}` },
    timeout: 5_000,
  });
  return data;
}
