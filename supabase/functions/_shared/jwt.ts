// Mint/verify Supabase-compatible JWTs (HS256) signed with the project's JWT
// secret. Implemented directly with the Web Crypto API — no external deps.
// Minted tokens let the mobile client talk to PostgREST under RLS as the
// Spotify-authenticated user: `sub` = SoundMap users.id, which RLS reads via
// auth.uid(). The same secret verifies tokens on the spotify-refresh /
// delete-account functions to identify the caller.

const TOKEN_TTL_SECONDS = 60 * 60; // 1 hour, matching Supabase defaults

function b64url(data: Uint8Array): string {
  return btoa(String.fromCharCode(...data))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

function b64urlFromStr(s: string): string {
  return b64url(new TextEncoder().encode(s));
}

function b64urlDecode(s: string): Uint8Array {
  const padded = s.replace(/-/g, "+").replace(/_/g, "/");
  const bin = atob(padded);
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}

async function importKey(jwtSecret: string): Promise<CryptoKey> {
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
  const now = Math.floor(Date.now() / 1000);
  const header = b64urlFromStr(JSON.stringify({ alg: "HS256", typ: "JWT" }));
  const payload = b64urlFromStr(
    JSON.stringify({
      sub: userId,
      role: "authenticated",
      aud: "authenticated",
      exp: now + TOKEN_TTL_SECONDS,
      iat: now,
    }),
  );
  const signing = new TextEncoder().encode(`${header}.${payload}`);
  const key = await importKey(jwtSecret);
  const sigBytes = await crypto.subtle.sign("HMAC", key, signing);
  const token = `${header}.${payload}.${b64url(new Uint8Array(sigBytes))}`;
  return { token, expiresIn: TOKEN_TTL_SECONDS };
}

/** Returns the `sub` (SoundMap users.id) for a valid token, or throws. */
export async function verifySupabaseToken(
  token: string,
  jwtSecret: string,
): Promise<string> {
  const parts = token.split(".");
  if (parts.length !== 3) throw new Error("Malformed JWT");
  const [header, payload, sig] = parts;
  const signing = new TextEncoder().encode(`${header}.${payload}`);
  const key = await importKey(jwtSecret);
  const valid = await crypto.subtle.verify(
    "HMAC",
    key,
    b64urlDecode(sig),
    signing,
  );
  if (!valid) throw new Error("Invalid JWT signature");
  const claims = JSON.parse(new TextDecoder().decode(b64urlDecode(payload)));
  const now = Math.floor(Date.now() / 1000);
  if (claims.exp && claims.exp < now) throw new Error("JWT expired");
  if (!claims.sub || typeof claims.sub !== "string") {
    throw new Error("Token missing sub claim");
  }
  return claims.sub;
}
