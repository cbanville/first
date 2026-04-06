import * as AuthSession from 'expo-auth-session';

export const SPOTIFY_CLIENT_ID = process.env.EXPO_PUBLIC_SPOTIFY_CLIENT_ID ?? '';

export const SPOTIFY_SCOPES = [
  'user-read-recently-played',
  'user-read-playback-state',
  'playlist-modify-public',
  'playlist-modify-private',
];

// Must match the redirect URI registered in Spotify Developer Dashboard
export const SPOTIFY_REDIRECT_URI = AuthSession.makeRedirectUri({
  scheme: 'soundmap',
  path: 'auth',
});

export const SPOTIFY_DISCOVERY = {
  authorizationEndpoint: 'https://accounts.spotify.com/authorize',
  tokenEndpoint: 'https://accounts.spotify.com/api/token',
};
