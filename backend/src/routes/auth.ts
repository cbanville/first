/**
 * Auth routes — public (no authenticate middleware).
 *
 * POST /api/auth/callback  — exchanges PKCE auth code for tokens, upserts user
 * POST /api/auth/refresh   — silently refreshes an expired access token
 */
import { Router, Request, Response } from 'express';
import axios from 'axios';
import { pool } from '../db';

const router = Router();

const SPOTIFY_TOKEN_URL = 'https://accounts.spotify.com/api/token';
const CLIENT_ID = process.env.SPOTIFY_CLIENT_ID ?? '';
const CLIENT_SECRET = process.env.SPOTIFY_CLIENT_SECRET ?? '';

// ── POST /api/auth/callback ───────────────────────────────────────────────────
// Called by the mobile app after the user completes the Spotify PKCE flow.
// Exchanges the authorization code + verifier for access/refresh tokens.
router.post('/callback', async (req: Request, res: Response): Promise<void> => {
  const { code, codeVerifier, redirectUri } = req.body as {
    code?: string;
    codeVerifier?: string;
    redirectUri?: string;
  };

  if (!code || !codeVerifier || !redirectUri) {
    res.status(400).json({ error: 'code, codeVerifier, and redirectUri are required' });
    return;
  }

  try {
    // Exchange code for tokens
    const tokenResponse = await axios.post<SpotifyTokenResponse>(
      SPOTIFY_TOKEN_URL,
      new URLSearchParams({
        grant_type: 'authorization_code',
        code,
        redirect_uri: redirectUri,
        client_id: CLIENT_ID,
        code_verifier: codeVerifier,
      }),
      { headers: { 'Content-Type': 'application/x-www-form-urlencoded' } },
    );

    const { access_token, refresh_token, expires_in } = tokenResponse.data;

    // Fetch Spotify user profile
    const profileResponse = await axios.get<{ id: string; display_name: string }>(
      'https://api.spotify.com/v1/me',
      { headers: { Authorization: `Bearer ${access_token}` } },
    );

    const { id: spotifyUserId, display_name } = profileResponse.data;

    // Upsert user — update refresh token on subsequent logins
    await pool.query(
      `INSERT INTO users (spotify_user_id, display_name, refresh_token)
       VALUES ($1, $2, $3)
       ON CONFLICT (spotify_user_id)
       DO UPDATE SET
         display_name  = EXCLUDED.display_name,
         refresh_token = EXCLUDED.refresh_token,
         updated_at    = NOW()`,
      [spotifyUserId, display_name, refresh_token],
    );

    res.json({
      accessToken: access_token,
      refreshToken: refresh_token,
      expiresIn: expires_in,
      spotifyUserId,
    });
  } catch (err) {
    console.error('Auth callback error:', err);
    if (axios.isAxiosError(err)) {
      res.status(err.response?.status ?? 502).json({
        error: err.response?.data?.error_description ?? 'Spotify token exchange failed',
      });
    } else {
      res.status(500).json({ error: 'Internal server error' });
    }
  }
});

// ── POST /api/auth/refresh ────────────────────────────────────────────────────
// Silently refreshes an expired Spotify access token using the stored refresh
// token. Called by the mobile app's axios interceptor before retrying requests.
router.post('/refresh', async (req: Request, res: Response): Promise<void> => {
  const { refreshToken } = req.body as { refreshToken?: string };

  if (!refreshToken) {
    res.status(400).json({ error: 'refreshToken is required' });
    return;
  }

  try {
    const tokenResponse = await axios.post<SpotifyTokenResponse>(
      SPOTIFY_TOKEN_URL,
      new URLSearchParams({
        grant_type: 'refresh_token',
        refresh_token: refreshToken,
        client_id: CLIENT_ID,
        client_secret: CLIENT_SECRET,
      }),
      { headers: { 'Content-Type': 'application/x-www-form-urlencoded' } },
    );

    const { access_token, refresh_token: new_refresh_token, expires_in } = tokenResponse.data;

    // If Spotify rotates the refresh token, persist the new one
    if (new_refresh_token) {
      await pool.query(
        `UPDATE users SET refresh_token = $1, updated_at = NOW()
         WHERE refresh_token = $2`,
        [new_refresh_token, refreshToken],
      );
    }

    res.json({
      accessToken: access_token,
      // Return new refresh token only if Spotify issued one
      ...(new_refresh_token ? { refreshToken: new_refresh_token } : {}),
      expiresIn: expires_in,
    });
  } catch (err) {
    console.error('Token refresh error:', err);
    if (axios.isAxiosError(err)) {
      res.status(err.response?.status ?? 502).json({
        error: err.response?.data?.error_description ?? 'Token refresh failed',
      });
    } else {
      res.status(500).json({ error: 'Internal server error' });
    }
  }
});

interface SpotifyTokenResponse {
  access_token: string;
  refresh_token?: string;
  expires_in: number;
  token_type: string;
  scope: string;
}

export default router;
