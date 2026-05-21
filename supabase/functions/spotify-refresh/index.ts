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
import { createClient } from "https://esm.sh/@supabase/supabase-js@2.45.4";
import { corsHeaders, jsonResponse } from "../_shared/cors.ts";
import { refreshAccessToken } from "../_shared/spotify.ts";
import { mintSupabaseToken } from "../_shared/jwt.ts";

Deno.serve(async (req) => {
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

    const admin = createClient(
      Deno.env.get("SUPABASE_URL")!,
      Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!,
    );

    // Resolve the caller's user id from their Supabase JWT.
    const { data: claims, error: claimsError } = await admin.auth.getClaims(
      authHeader.slice(7),
    );
    if (claimsError || !claims?.claims?.sub) {
      return jsonResponse({ error: "Invalid token" }, 401);
    }
    const userId = claims.claims.sub as string;

    const { data: user, error } = await admin
      .from("users")
      .select("refresh_token")
      .eq("id", userId)
      .single();

    if (error || !user) {
      return jsonResponse({ error: "User not found" }, 404);
    }

    const clientId = Deno.env.get("SPOTIFY_CLIENT_ID")!;
    const clientSecret = Deno.env.get("SPOTIFY_CLIENT_SECRET")!;
    const tokens = await refreshAccessToken({
      refreshToken: user.refresh_token,
      clientId,
      clientSecret,
    });

    // Persist a rotated refresh token if Spotify issued one.
    if (tokens.refresh_token) {
      await admin
        .from("users")
        .update({
          refresh_token: tokens.refresh_token,
          updated_at: new Date().toISOString(),
        })
        .eq("id", userId);
    }

    const jwtSecret = Deno.env.get("SUPABASE_JWT_SECRET")!;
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
});
