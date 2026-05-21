// POST /functions/v1/spotify-refresh
//
// Silently refreshes the caller's Spotify access token. The device never holds
// the Spotify refresh token; it authenticates with its Supabase JWT and we look
// up the stored refresh token server-side, rotate it if Spotify returns a new
// one, and return a fresh access token. Also mints a fresh Supabase JWT.
//
// Request:  (Authorization: Bearer <supabase access token>)
// Response: { spotifyAccessToken, spotifyExpiresIn,
//             supabaseAccessToken, supabaseExpiresIn }
import { corsHeaders, jsonResponse } from "../_shared/cors.ts";
import { refreshAccessToken } from "../_shared/spotify.ts";
import { mintSupabaseToken, verifySupabaseToken } from "../_shared/jwt.ts";
import { getSql } from "../_shared/db.ts";

export async function handler(req: Request): Promise<Response> {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: corsHeaders });
  }
  if (req.method !== "POST") {
    return jsonResponse({ error: "Method not allowed" }, 405);
  }

  try {
    const authHeader = req.headers.get("Authorization");
    if (!authHeader?.startsWith("Bearer ")) {
      return jsonResponse({ error: "Missing Authorization header" }, 401);
    }

    const jwtSecret = Deno.env.get("APP_JWT_SECRET")!;
    let userId: string;
    try {
      userId = await verifySupabaseToken(authHeader.slice(7), jwtSecret);
    } catch {
      return jsonResponse({ error: "Invalid token" }, 401);
    }

    const sql = getSql();
    const rows = await sql`
      select refresh_token from private.spotify_tokens where user_id = ${userId}
    `;
    if (rows.length === 0) {
      return jsonResponse({ error: "User not found" }, 404);
    }

    const clientId = Deno.env.get("SPOTIFY_CLIENT_ID")!;
    const clientSecret = Deno.env.get("SPOTIFY_CLIENT_SECRET")!;
    const tokens = await refreshAccessToken({
      refreshToken: rows[0].refresh_token,
      clientId,
      clientSecret,
    });

    // Persist a rotated refresh token if Spotify issued one.
    if (tokens.refresh_token) {
      await sql`
        update private.spotify_tokens
        set refresh_token = ${tokens.refresh_token}, updated_at = now()
        where user_id = ${userId}
      `;
    }

    const { token, expiresIn } = await mintSupabaseToken(userId, jwtSecret);

    return jsonResponse({
      spotifyAccessToken: tokens.access_token,
      spotifyExpiresIn: tokens.expires_in,
      supabaseAccessToken: token,
      supabaseExpiresIn: expiresIn,
    });
  } catch (err) {
    console.error("spotify-refresh error:", err);
    return jsonResponse({ error: String(err) }, 500);
  }
}

if (import.meta.main) Deno.serve(handler);
