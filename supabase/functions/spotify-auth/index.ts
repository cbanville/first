// POST /functions/v1/spotify-auth
//
// Completes the Spotify OAuth PKCE flow started on the device:
//   1. Exchanges the authorization code + verifier for Spotify tokens.
//   2. Fetches the Spotify profile and upserts the user (storing the refresh
//      token server-side only).
//   3. Mints a Supabase JWT (sub = users.id) so the client can use RLS.
//
// Request:  { code, codeVerifier, redirectUri }
// Response: { supabaseAccessToken, supabaseExpiresIn, spotifyAccessToken,
//             spotifyExpiresIn, spotifyUserId }
import { createClient } from "https://esm.sh/@supabase/supabase-js@2.45.4";
import { corsHeaders, jsonResponse } from "../_shared/cors.ts";
import { exchangeAuthCode, fetchProfile } from "../_shared/spotify.ts";
import { mintSupabaseToken } from "../_shared/jwt.ts";

Deno.serve(async (req) => {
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
    const jwtSecret = Deno.env.get("SUPABASE_JWT_SECRET")!;

    // 1. Exchange the PKCE code for Spotify tokens.
    const tokens = await exchangeAuthCode({
      code,
      codeVerifier,
      redirectUri,
      clientId,
    });

    // 2. Fetch profile + upsert user with the service-role client (bypasses RLS).
    const profile = await fetchProfile(tokens.access_token);
    const admin = createClient(
      Deno.env.get("SUPABASE_URL")!,
      Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!,
    );

    const { data: user, error } = await admin
      .from("users")
      .upsert(
        {
          spotify_user_id: profile.id,
          display_name: profile.display_name,
          refresh_token: tokens.refresh_token,
          updated_at: new Date().toISOString(),
        },
        { onConflict: "spotify_user_id" },
      )
      .select("id")
      .single();

    if (error || !user) {
      console.error("Upsert user failed:", error);
      return jsonResponse({ error: "Failed to persist user" }, 500);
    }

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
});
