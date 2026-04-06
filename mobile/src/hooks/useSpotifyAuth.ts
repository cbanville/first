import { useEffect, useCallback } from 'react';
import * as AuthSession from 'expo-auth-session';
import {
  buildAuthRequestConfig,
  exchangeCodeForTokens,
  SPOTIFY_DISCOVERY,
} from '../auth/SpotifyAuth';

interface UseSpotifyAuthOptions {
  onSuccess: () => void;
  onError: (message: string) => void;
}

/**
 * Encapsulates the Spotify PKCE auth flow.
 *
 * Usage in a screen:
 *   const { promptAsync, isLoading } = useSpotifyAuth({ onSuccess, onError });
 *   <Button onPress={promptAsync} disabled={isLoading} title="Connect Spotify" />
 */
export function useSpotifyAuth({ onSuccess, onError }: UseSpotifyAuthOptions) {
  const [request, response, promptAsync] = AuthSession.useAuthRequest(
    buildAuthRequestConfig(),
    SPOTIFY_DISCOVERY,
  );

  useEffect(() => {
    if (!response) return;

    if (response.type === 'success') {
      const { code } = response.params;
      const codeVerifier = request?.codeVerifier;

      if (!code || !codeVerifier) {
        onError('Missing authorization code or PKCE verifier.');
        return;
      }

      exchangeCodeForTokens(code, codeVerifier).then((result) => {
        if (result.success) {
          onSuccess();
        } else {
          onError(result.error);
        }
      });
    } else if (response.type === 'error') {
      onError(response.error?.message ?? 'Authorization was declined.');
    } else if (response.type === 'cancel' || response.type === 'dismiss') {
      // User dismissed — no-op, let them try again
    }
  }, [response]);

  const isLoading = response === null && request !== null;

  return {
    promptAsync: useCallback(() => promptAsync(), [promptAsync]),
    isLoading,
    isReady: !!request,
  };
}
