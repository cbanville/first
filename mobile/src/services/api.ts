import axios from 'axios';
import { getTokens, saveTokens, isTokenExpired } from './tokenService';

const BASE_URL = process.env.EXPO_PUBLIC_API_BASE_URL ?? 'http://localhost:3000';

export const api = axios.create({
  baseURL: BASE_URL,
  timeout: 10_000,
});

// Attach access token to every request
api.interceptors.request.use(async (config) => {
  const tokens = await getTokens();
  if (tokens) {
    config.headers.Authorization = `Bearer ${tokens.accessToken}`;
  }
  return config;
});

// On 401, attempt a token refresh then retry once
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true;
      const refreshed = await refreshAccessToken();
      if (refreshed) {
        originalRequest.headers.Authorization = `Bearer ${refreshed.accessToken}`;
        return api(originalRequest);
      }
    }
    return Promise.reject(error);
  },
);

async function refreshAccessToken() {
  const tokens = await getTokens();
  if (!tokens?.refreshToken) return null;

  try {
    const { data } = await axios.post<{
      accessToken: string;
      expiresIn: number;
    }>(`${BASE_URL}/api/auth/refresh`, { refreshToken: tokens.refreshToken });

    const newTokens = {
      accessToken: data.accessToken,
      refreshToken: tokens.refreshToken,
      expiresAt: Date.now() + data.expiresIn * 1_000,
    };
    await saveTokens(newTokens);
    return newTokens;
  } catch {
    return null;
  }
}

export type Play = {
  trackId: string;
  trackName: string;
  artistName: string;
  albumArtUrl: string;
  playedAt: string;
  lat: number;
  lng: number;
};

export async function postPlays(plays: Play[]): Promise<void> {
  await api.post('/api/plays', { plays });
}

export async function getPlays(): Promise<Play[]> {
  const { data } = await api.get<{ plays: Play[] }>('/api/plays');
  return data.plays;
}
