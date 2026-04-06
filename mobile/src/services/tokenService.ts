import * as SecureStore from 'expo-secure-store';

const KEYS = {
  ACCESS_TOKEN: 'soundmap_access_token',
  REFRESH_TOKEN: 'soundmap_refresh_token',
  EXPIRES_AT: 'soundmap_token_expires_at',
  SPOTIFY_USER_ID: 'soundmap_spotify_user_id',
} as const;

export interface TokenSet {
  accessToken: string;
  refreshToken: string;
  expiresAt: number; // Unix epoch ms
}

export async function saveTokens(tokens: TokenSet): Promise<void> {
  await Promise.all([
    SecureStore.setItemAsync(KEYS.ACCESS_TOKEN, tokens.accessToken),
    SecureStore.setItemAsync(KEYS.REFRESH_TOKEN, tokens.refreshToken),
    SecureStore.setItemAsync(KEYS.EXPIRES_AT, String(tokens.expiresAt)),
  ]);
}

export async function getTokens(): Promise<TokenSet | null> {
  const [accessToken, refreshToken, expiresAtStr] = await Promise.all([
    SecureStore.getItemAsync(KEYS.ACCESS_TOKEN),
    SecureStore.getItemAsync(KEYS.REFRESH_TOKEN),
    SecureStore.getItemAsync(KEYS.EXPIRES_AT),
  ]);

  if (!accessToken || !refreshToken || !expiresAtStr) return null;

  return {
    accessToken,
    refreshToken,
    expiresAt: Number(expiresAtStr),
  };
}

export async function clearTokens(): Promise<void> {
  await Promise.all([
    SecureStore.deleteItemAsync(KEYS.ACCESS_TOKEN),
    SecureStore.deleteItemAsync(KEYS.REFRESH_TOKEN),
    SecureStore.deleteItemAsync(KEYS.EXPIRES_AT),
    SecureStore.deleteItemAsync(KEYS.SPOTIFY_USER_ID),
  ]);
}

export async function isTokenExpired(): Promise<boolean> {
  const expiresAtStr = await SecureStore.getItemAsync(KEYS.EXPIRES_AT);
  if (!expiresAtStr) return true;
  // Consider token expired 60 seconds before actual expiry to avoid edge cases
  return Date.now() >= Number(expiresAtStr) - 60_000;
}

export async function saveSpotifyUserId(userId: string): Promise<void> {
  await SecureStore.setItemAsync(KEYS.SPOTIFY_USER_ID, userId);
}

export async function getSpotifyUserId(): Promise<string | null> {
  return SecureStore.getItemAsync(KEYS.SPOTIFY_USER_ID);
}
