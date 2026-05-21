// POST /functions/v1/delete-account
//
// GDPR right-to-erasure. Deletes the caller's user row; plays, trips, and the
// private Spotify token row all cascade. Per Spotify Developer Terms, all
// Spotify-derived data must be removed when the user revokes access.
//
// Request:  (Authorization: Bearer <supabase access token>)
import { corsHeaders, jsonResponse } from "../_shared/cors.ts";
import { verifySupabaseToken } from "../_shared/jwt.ts";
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

    // ON DELETE CASCADE removes plays, trips, and private.spotify_tokens.
    const sql = getSql();
    await sql`delete from public.users where id = ${userId}`;

    return jsonResponse({ deleted: true });
  } catch (err) {
    console.error("delete-account error:", err);
    return jsonResponse({ error: String(err) }, 500);
  }
}

if (import.meta.main) Deno.serve(handler);
