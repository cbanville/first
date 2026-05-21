// Mint/verify Supabase-compatible JWTs (HS256) signed with the project's JWT
// secret. Minted tokens let the mobile client talk to PostgREST under RLS as the
// Spotify-authenticated user: `sub` = SoundMap users.id, which RLS reads via
// auth.uid(). The same secret verifies tokens on the spotify-refresh /
// delete-account functions to identify the caller.
import {
  create,
  getNumericDate,
  verify,
} from "https://deno.land/x/djwt@v3.0.2/mod.ts";

const TOKEN_TTL_SECONDS = 60 * 60; // 1 hour, matching Supabase defaults

function importKey(jwtSecret: string): Promise<CryptoKey> {
  return crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(jwtSecret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign", "verify"],
  );
}

export async function mintSupabaseToken(
  userId: string,
  jwtSecret: string,
): Promise<{ token: string; expiresIn: number }> {
  const key = await importKey(jwtSecret);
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

/** Returns the `sub` (SoundMap users.id) for a valid token, or throws. */
export async function verifySupabaseToken(
  token: string,
  jwtSecret: string,
): Promise<string> {
  const key = await importKey(jwtSecret);
  const payload = await verify(token, key);
  if (!payload.sub || typeof payload.sub !== "string") {
    throw new Error("Token missing sub claim");
  }
  return payload.sub;
}
