/**
 * Spotify OAuth 2.0 PKCE flow via expo-auth-session.
 *
 * PKCE (Proof Key for Code Exchange) is the recommended approach for mobile
 * apps because it avoids embedding a client secret in the bundle.
 *
 * Flow:
 *   1. App generates a code_verifier (random string) and code_challenge (SHA-256 hash).
 *   2. App opens Spotify's /authorize URL in an in-app browser with the challenge.
 *   3. Spotify redirects back with an authorization code.
 *   4. App exchanges the code + verifier for access/refresh tokens via the backend,
 *      which keeps the client_secret server-side.
 */

import * as AuthSession from 'expo-auth-session';
import * as WebBrowser from 'expo-web-browser';
import axios from 'axios';
import {
  SPOTIFY_CLIENT_ID,
  SPOTIFY_DISCOVERY,
  SPOTIFY_REDIRECT_URI,
  SPOTIFY_SCOPES,
} from '../constants/spotify';
import { saveTokens, saveSpotifyUserId } from '../services/tokenService';

// Required: complete any pending auth sessions on component mount
WebBrowser.maybeCompleteAuthSession();

const API_BASE = process.env.EXPO_PUBLIC_API_BASE_URL ?? 'http://localhost:3000';

export type AuthResult =
  | { success: true }
  | { success: false; error: string };

/**
 * Launches the Spotify OAuth PKCE flow and persists tokens on success.
 *
 * This function is called from the UI layer (hooks/useSpotifyAuth.ts).
 * The heavy lifting is done by expo-auth-session's useAuthRequest hook;
 * this module handles the token exchange and storage side.
 */
export async function exchangeCodeForTokens(
  code: string,
  codeVerifier: string,
): Promise<AuthResult> {
  try {
    const response = await axios.post<{
      accessToken: string;
      refreshToken: string;
      expiresIn: number;
      spotifyUserId: string;
    }>(`${API_BASE}/api/auth/callback`, {
      code,
      codeVerifier,
      redirectUri: SPOTIFY_REDIRECT_URI,
    });

    const { accessToken, refreshToken, expiresIn, spotifyUserId } = response.data;

    await saveTokens({
      accessToken,
      refreshToken,
      expiresAt: Date.now() + expiresIn * 1_000,
    });

    await saveSpotifyUserId(spotifyUserId);

    return { success: true };
  } catch (err: unknown) {
    const message =
      axios.isAxiosError(err)
        ? err.response?.data?.error ?? err.message
        : 'Unknown error during token exchange';
    return { success: false, error: message };
  }
}

/**
 * Build the auth request config used by useAuthRequest.
 * Exported so the hook can call useAuthRequest with these params.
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
