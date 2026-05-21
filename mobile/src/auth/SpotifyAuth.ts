/**
 * Spotify OAuth 2.0 PKCE flow via expo-auth-session.
 *
 * PKCE (Proof Key for Code Exchange) is the recommended approach for mobile
 * apps because it avoids embedding a client secret in the bundle.
 *
 * Flow:
 *   1. App generates a code_verifier and code_challenge (handled by expo-auth-session).
 *   2. App opens Spotify's /authorize URL with the challenge.
 *   3. Spotify redirects back with an authorization code.
 *   4. App sends the code + verifier to the `spotify-auth` Supabase Edge Function,
 *      which holds the client secret, exchanges for tokens, stores the Spotify
 *      refresh token server-side, and mints a Supabase JWT for RLS access.
 */

import * as AuthSession from 'expo-auth-session';
import * as WebBrowser from 'expo-web-browser';
import {
  SPOTIFY_CLIENT_ID,
  SPOTIFY_DISCOVERY,
  SPOTIFY_REDIRECT_URI,
  SPOTIFY_SCOPES,
  SUPABASE_ANON_KEY,
  EDGE_FUNCTIONS,
} from '../constants/spotify';
import { saveSession, saveSpotifyUserId } from '../services/tokenService';

// Required: complete any pending auth sessions on component mount
WebBrowser.maybeCompleteAuthSession();

export type AuthResult =
  | { success: true }
  | { success: false; error: string };

/**
 * Sends the PKCE code to the Edge Function and persists the resulting session.
 */
export async function exchangeCodeForTokens(
  code: string,
  codeVerifier: string,
): Promise<AuthResult> {
  try {
    const res = await fetch(EDGE_FUNCTIONS.spotifyAuth, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        // Edge Functions require the anon key as apikey even when verify_jwt=false
        apikey: SUPABASE_ANON_KEY,
        Authorization: `Bearer ${SUPABASE_ANON_KEY}`,
      },
      body: JSON.stringify({
        code,
        codeVerifier,
        redirectUri: SPOTIFY_REDIRECT_URI,
      }),
    });

    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      return { success: false, error: body.error ?? `Auth failed (${res.status})` };
    }

    const data = (await res.json()) as {
      supabaseAccessToken: string;
      supabaseExpiresIn: number;
      spotifyAccessToken: string;
      spotifyExpiresIn: number;
      spotifyUserId: string;
    };

    await saveSession({
      spotifyAccessToken: data.spotifyAccessToken,
      spotifyExpiresAt: Date.now() + data.spotifyExpiresIn * 1_000,
      supabaseAccessToken: data.supabaseAccessToken,
      supabaseExpiresAt: Date.now() + data.supabaseExpiresIn * 1_000,
    });
    await saveSpotifyUserId(data.spotifyUserId);

    return { success: true };
  } catch (err: unknown) {
    return {
      success: false,
      error: err instanceof Error ? err.message : 'Unknown error during token exchange',
    };
  }
}

/**
 * Build the auth request config used by useAuthRequest.
 */
export function buildAuthRequestConfig(): AuthSession.AuthRequestConfig {
  return {
    clientId: SPOTIFY_CLIENT_ID,
    scopes: SPOTIFY_SCOPES,
    redirectUri: SPOTIFY_REDIRECT_URI,
    usePKCE: true,
    extraParams: {
      // Force the Spotify account picker so users can switch accounts
      show_dialog: 'true',
    },
  };
}

export { SPOTIFY_DISCOVERY };
