// Shared Spotify Web API constants and helpers for Edge Functions.
//
// IMPORTANT (Feb 2026 API changelog): POST /v1/users/{user_id}/playlists has
// been REMOVED. Always create playlists for the authenticated user via
// POST /v1/me/playlists. Phase 5 playlist generation must use PLAYLIST_CREATE_URL.

export const SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token";
export const SPOTIFY_ME_URL = "https://api.spotify.com/v1/me";

// Use the /me endpoint — the /users/{id}/playlists endpoint was removed.
export const PLAYLIST_CREATE_URL = "https://api.spotify.com/v1/me/playlists";
export const playlistTracksUrl = (playlistId: string) =>
  `https://api.spotify.com/v1/playlists/${playlistId}/tracks`;

export interface SpotifyTokenResponse {
  access_token: string;
  refresh_token?: string;
  expires_in: number;
  token_type: string;
  scope: string;
}

export interface SpotifyProfile {
  id: string;
  display_name: string | null;
}

export async function exchangeAuthCode(params: {
  code: string;
  codeVerifier: string;
  redirectUri: string;
  clientId: string;
}): Promise<SpotifyTokenResponse> {
  const res = await fetch(SPOTIFY_TOKEN_URL, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "authorization_code",
      code: params.code,
      redirect_uri: params.redirectUri,
      client_id: params.clientId,
      code_verifier: params.codeVerifier,
    }),
  });
  if (!res.ok) {
    throw new Error(`Spotify token exchange failed: ${await res.text()}`);
  }
  return res.json();
}

export async function refreshAccessToken(params: {
  refreshToken: string;
  clientId: string;
  clientSecret: string;
}): Promise<SpotifyTokenResponse> {
  const res = await fetch(SPOTIFY_TOKEN_URL, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "refresh_token",
      refresh_token: params.refreshToken,
      client_id: params.clientId,
      client_secret: params.clientSecret,
    }),
  });
  if (!res.ok) {
    throw new Error(`Spotify token refresh failed: ${await res.text()}`);
  }
  return res.json();
}

export async function fetchProfile(accessToken: string): Promise<SpotifyProfile> {
  const res = await fetch(SPOTIFY_ME_URL, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  if (!res.ok) {
    throw new Error(`Spotify profile fetch failed: ${await res.text()}`);
  }
  return res.json();
}
