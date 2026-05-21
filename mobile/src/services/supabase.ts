import 'react-native-url-polyfill/auto';
import { createClient } from '@supabase/supabase-js';
import { SUPABASE_URL, SUPABASE_ANON_KEY, EDGE_FUNCTIONS } from '../constants/spotify';
import {
  getSupabaseToken,
  isSupabaseTokenExpired,
  saveSession,
  getSpotifyUserId,
} from './tokenService';

let refreshPromise: Promise<boolean> | null = null;

// Supabase client using third-party auth: the `accessToken` callback supplies
// our edge-function-minted JWT on every request. We keep that token fresh via
// ensureFreshSession(), so PostgREST/Storage calls run under the correct RLS uid.
export const supabase = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
  auth: { persistSession: false, autoRefreshToken: false },
  accessToken: async () => {
    await ensureFreshSession();
    return (await getSupabaseToken()) ?? '';
  },
});

/**
 * Refreshes the Supabase + Spotify tokens via the spotify-refresh Edge Function
 * when the Supabase JWT is near expiry. De-duplicates concurrent refreshes.
 */
export async function ensureFreshSession(): Promise<boolean> {
  if (!(await isSupabaseTokenExpired())) return true;
  if (refreshPromise) return refreshPromise;

  refreshPromise = (async () => {
    try {
      const current = await getSupabaseToken();
      if (!current) return false;

      const res = await fetch(EDGE_FUNCTIONS.spotifyRefresh, {
        method: 'POST',
        headers: { Authorization: `Bearer ${current}` },
      });
      if (!res.ok) return false;

      const data = (await res.json()) as {
        spotifyAccessToken: string;
        spotifyExpiresIn: number;
        supabaseAccessToken: string;
        supabaseExpiresIn: number;
      };

      await saveSession({
        spotifyAccessToken: data.spotifyAccessToken,
        spotifyExpiresAt: Date.now() + data.spotifyExpiresIn * 1_000,
        supabaseAccessToken: data.supabaseAccessToken,
        supabaseExpiresAt: Date.now() + data.supabaseExpiresIn * 1_000,
      });
      return true;
    } catch {
      return false;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

// ── Plays data access (replaces the old Express /api/plays endpoints) ──────────
export type Play = {
  trackId: string;
  trackName: string;
  artistName: string;
  albumArtUrl: string | null;
  playedAt: string;
  lat: number;
  lng: number;
};

export async function getPlays(limit = 500): Promise<Play[]> {
  const { data, error } = await supabase
    .from('plays')
    .select('spotify_track_id, track_name, artist_name, album_art_url, played_at, lat, lng')
    .order('played_at', { ascending: false })
    .limit(limit);

  if (error) throw error;

  return (data ?? []).map((row) => ({
    trackId: row.spotify_track_id,
    trackName: row.track_name,
    artistName: row.artist_name,
    albumArtUrl: row.album_art_url,
    playedAt: row.played_at,
    lat: row.lat,
    lng: row.lng,
  }));
}

export async function insertPlays(plays: Play[]): Promise<void> {
  const userId = await getSpotifyUserId(); // RLS uses auth.uid(); user_id set below
  if (!userId) throw new Error('Not authenticated');

  // user_id is the SoundMap users.id (== auth.uid()); the spotify-auth function
  // returns it as the JWT sub. We resolve it once and cache via the users row.
  const { data: me, error: meErr } = await supabase.from('users').select('id').single();
  if (meErr || !me) throw meErr ?? new Error('User row not found');

  const rows = plays.map((p) => ({
    user_id: me.id,
    spotify_track_id: p.trackId,
    track_name: p.trackName,
    artist_name: p.artistName,
    album_art_url: p.albumArtUrl,
    played_at: p.playedAt,
    lat: p.lat,
    lng: p.lng,
  }));

  // Idempotent: the (user_id, spotify_track_id, played_at) unique constraint
  // dedupes replays from the offline queue.
  const { error } = await supabase
    .from('plays')
    .upsert(rows, { onConflict: 'user_id,spotify_track_id,played_at', ignoreDuplicates: true });

  if (error) throw error;
}
