// Mints a Supabase-compatible access token so the mobile client can talk to
// PostgREST/Storage under RLS as the Spotify-authenticated user.
//
// The token is signed with the project's JWT secret (HS256) and carries the
// standard Supabase claims. `sub` is set to the SoundMap users.id, which RLS
// policies read via auth.uid().
import { create, getNumericDate } from "https://deno.land/x/djwt@v3.0.2/mod.ts";

const TOKEN_TTL_SECONDS = 60 * 60; // 1 hour, matching Supabase defaults

export async function mintSupabaseToken(
  userId: string,
  jwtSecret: string,
): Promise<{ token: string; expiresIn: number }> {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(jwtSecret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign", "verify"],
  );

  const token = await create(
    { alg: "HS256", typ: "JWT" },
    {
      sub: userId,
      role: "authenticated",
      aud: "authenticated",
      exp: getNumericDate(TOKEN_TTL_SECONDS),
      iat: getNumericDate(0),
    },
    key,
  );

  return { token, expiresIn: TOKEN_TTL_SECONDS };
}
