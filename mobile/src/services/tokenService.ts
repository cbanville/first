import * as SecureStore from 'expo-secure-store';

const KEYS = {
  SPOTIFY_ACCESS_TOKEN: 'soundmap_spotify_access_token',
  SPOTIFY_EXPIRES_AT: 'soundmap_spotify_expires_at',
  SUPABASE_ACCESS_TOKEN: 'soundmap_supabase_access_token',
  SUPABASE_EXPIRES_AT: 'soundmap_supabase_expires_at',
  SPOTIFY_USER_ID: 'soundmap_spotify_user_id',
} as const;

export interface SessionTokens {
  spotifyAccessToken: string;
  spotifyExpiresAt: number; // Unix epoch ms
  supabaseAccessToken: string;
  supabaseExpiresAt: number; // Unix epoch ms
}

export async function saveSession(tokens: SessionTokens): Promise<void> {
  await Promise.all([
    SecureStore.setItemAsync(KEYS.SPOTIFY_ACCESS_TOKEN, tokens.spotifyAccessToken),
    SecureStore.setItemAsync(KEYS.SPOTIFY_EXPIRES_AT, String(tokens.spotifyExpiresAt)),
    SecureStore.setItemAsync(KEYS.SUPABASE_ACCESS_TOKEN, tokens.supabaseAccessToken),
    SecureStore.setItemAsync(KEYS.SUPABASE_EXPIRES_AT, String(tokens.supabaseExpiresAt)),
  ]);
}

export async function getSupabaseToken(): Promise<string | null> {
  return SecureStore.getItemAsync(KEYS.SUPABASE_ACCESS_TOKEN);
}

export async function getSpotifyToken(): Promise<string | null> {
  return SecureStore.getItemAsync(KEYS.SPOTIFY_ACCESS_TOKEN);
}

async function isExpired(key: string): Promise<boolean> {
  const value = await SecureStore.getItemAsync(key);
  if (!value) return true;
  // Treat as expired 60s early to avoid edge-of-window failures.
  return Date.now() >= Number(value) - 60_000;
}

export function isSupabaseTokenExpired(): Promise<boolean> {
  return isExpired(KEYS.SUPABASE_EXPIRES_AT);
}

export function isSpotifyTokenExpired(): Promise<boolean> {
  return isExpired(KEYS.SPOTIFY_EXPIRES_AT);
}

export async function hasSession(): Promise<boolean> {
  const token = await getSupabaseToken();
  return !!token;
}

export async function saveSpotifyUserId(userId: string): Promise<void> {
  await SecureStore.setItemAsync(KEYS.SPOTIFY_USER_ID, userId);
}

export async function getSpotifyUserId(): Promise<string | null> {
  return SecureStore.getItemAsync(KEYS.SPOTIFY_USER_ID);
}

export async function clearSession(): Promise<void> {
  await Promise.all(Object.values(KEYS).map((k) => SecureStore.deleteItemAsync(k)));
}
