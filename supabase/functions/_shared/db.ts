// Direct Postgres access for Edge Functions.
//
// We connect straight to the database (via the auto-injected SUPABASE_DB_URL)
// rather than going through PostgREST so we can read/write the `private` schema
// that holds Spotify refresh tokens. That schema is intentionally NOT in the
// API's exposed schemas, so it is unreachable via the REST surface.
import postgres from "https://deno.land/x/postgresjs@v3.4.5/mod.js";

let sql: ReturnType<typeof postgres> | null = null;

export function getSql() {
  if (!sql) {
    sql = postgres(Deno.env.get("SUPABASE_DB_URL")!, {
      prepare: false, // required for the Supabase connection pooler
    });
  }
  return sql;
}
