// POST /functions/v1/spotify-auth
//
// Completes the Spotify OAuth PKCE flow started on the device:
//   1. Exchanges the authorization code + verifier for Spotify tokens.
//   2. Fetches the Spotify profile and upserts the user, storing the refresh
//      token in the private schema (server-side only).
//   3. Mints a Supabase JWT (sub = users.id) so the client can use RLS.
//
// Request:  { code, codeVerifier, redirectUri }
// Response: { supabaseAccessToken, supabaseExpiresIn, spotifyAccessToken,
//             spotifyExpiresIn, spotifyUserId }
import { corsHeaders, jsonResponse } from "../_shared/cors.ts";
import { exchangeAuthCode, fetchProfile } from "../_shared/spotify.ts";
import { mintSupabaseToken } from "../_shared/jwt.ts";
import { getSql } from "../_shared/db.ts";

export async function handler(req: Request): Promise<Response> {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: corsHeaders });
  }
  if (req.method !== "POST") {
    return jsonResponse({ error: "Method not allowed" }, 405);
  }

  try {
    const { code, codeVerifier, redirectUri } = await req.json();
    if (!code || !codeVerifier || !redirectUri) {
      return jsonResponse(
        { error: "code, codeVerifier, and redirectUri are required" },
        400,
      );
    }

    const clientId = Deno.env.get("SPOTIFY_CLIENT_ID")!;
    const jwtSecret = Deno.env.get("APP_JWT_SECRET")!;

    // 1. Exchange the PKCE code for Spotify tokens.
    const tokens = await exchangeAuthCode({
      code,
      codeVerifier,
      redirectUri,
      clientId,
    });

    // 2. Fetch profile and upsert user + token (direct SQL, service-level).
    const profile = await fetchProfile(tokens.access_token);
    const sql = getSql();

    const [user] = await sql`
      insert into public.users (spotify_user_id, display_name)
      values (${profile.id}, ${profile.display_name})
      on conflict (spotify_user_id)
      do update set display_name = excluded.display_name, updated_at = now()
      returning id
    `;

    await sql`
      insert into private.spotify_tokens (user_id, refresh_token)
      values (${user.id}, ${tokens.refresh_token})
      on conflict (user_id)
      do update set refresh_token = excluded.refresh_token, updated_at = now()
    `;

    // 3. Mint a Supabase JWT for the client.
    const { token, expiresIn } = await mintSupabaseToken(user.id, jwtSecret);

    return jsonResponse({
      supabaseAccessToken: token,
      supabaseExpiresIn: expiresIn,
      spotifyAccessToken: tokens.access_token,
      spotifyExpiresIn: tokens.expires_in,
      spotifyUserId: profile.id,
    });
  } catch (err) {
    console.error("spotify-auth error:", err);
    return jsonResponse({ error: String(err) }, 500);
  }
}

if (import.meta.main) Deno.serve(handler);
