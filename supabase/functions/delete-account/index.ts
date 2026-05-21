// POST /functions/v1/delete-account
//
// GDPR right-to-erasure. Deletes the caller's user row; plays and trips cascade.
// Runs with the service role so the refresh token and all Spotify-derived data
// are wiped server-side. Per Spotify Developer Terms, all Spotify-derived data
// must be removed when the user revokes access / deletes their account.
import { createClient } from "https://esm.sh/@supabase/supabase-js@2.45.4";
import { corsHeaders, jsonResponse } from "../_shared/cors.ts";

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

    const { data: claims, error: claimsError } = await admin.auth.getClaims(
      authHeader.slice(7),
    );
    if (claimsError || !claims?.claims?.sub) {
      return jsonResponse({ error: "Invalid token" }, 401);
    }

    // ON DELETE CASCADE removes the user's plays and trips.
    const { error } = await admin
      .from("users")
      .delete()
      .eq("id", claims.claims.sub as string);

    if (error) {
      console.error("delete-account error:", error);
      return jsonResponse({ error: "Failed to delete account" }, 500);
    }

    return jsonResponse({ deleted: true });
  } catch (err) {
    console.error("delete-account error:", err);
    return jsonResponse({ error: String(err) }, 500);
  }
});
