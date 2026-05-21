// Local development gateway (Node.js) — replaces `supabase start` (Docker-free).
//
// Runs on port 54321 and routes:
//   POST /functions/v1/spotify-auth    → Spotify PKCE exchange
//   POST /functions/v1/spotify-refresh → Token refresh
//   POST /functions/v1/delete-account  → GDPR deletion
//   OPTIONS *                          → CORS preflight
//   everything else                    → PostgREST on port 54320
//
// Usage: node gateway.mjs   (reads env from ../.env)
import http from "node:http";
import https from "node:https";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import postgres from "postgres";
import { SignJWT, jwtVerify } from "jose";

const __dir = dirname(fileURLToPath(import.meta.url));

// ── Load ../.env ──────────────────────────────────────────────────────────────
const envPath = join(__dir, "../.env");
try {
  const raw = readFileSync(envPath, "utf8");
  for (const line of raw.split("\n")) {
    const m = line.match(/^([A-Z_][A-Z0-9_]*)=(.*)$/);
    if (m && !process.env[m[1]]) process.env[m[1]] = m[2].trim();
  }
} catch {
  // .env optional — may already be in environment
}

const {
  SPOTIFY_CLIENT_ID,
  SPOTIFY_CLIENT_SECRET,
  APP_JWT_SECRET,
  SUPABASE_DB_URL = "postgresql://postgres:postgres@127.0.0.1:5432/soundmap",
} = process.env;

if (!SPOTIFY_CLIENT_ID || !APP_JWT_SECRET) {
  console.error("ERROR: SPOTIFY_CLIENT_ID and APP_JWT_SECRET must be set");
  process.exit(1);
}

const POSTGREST = "http://127.0.0.1:54320";
const TOKEN_TTL = 3600; // 1 hour

// ── DB connection ─────────────────────────────────────────────────────────────
let sql;
function getSql() {
  if (!sql) sql = postgres(SUPABASE_DB_URL, { prepare: false });
  return sql;
}

// ── JWT helpers ───────────────────────────────────────────────────────────────
const jwtSecretKey = new TextEncoder().encode(APP_JWT_SECRET);

async function mintToken(userId) {
  const token = await new SignJWT({ role: "authenticated", aud: "authenticated" })
    .setProtectedHeader({ alg: "HS256" })
    .setSubject(userId)
    .setIssuedAt()
    .setExpirationTime(`${TOKEN_TTL}s`)
    .sign(jwtSecretKey);
  return { token, expiresIn: TOKEN_TTL };
}

async function verifyToken(token) {
  const { payload } = await jwtVerify(token, jwtSecretKey);
  if (!payload.sub) throw new Error("Token missing sub claim");
  return payload.sub;
}

// ── Spotify API helpers ───────────────────────────────────────────────────────
async function spotifyFetch(url, options = {}) {
  return new Promise((resolve, reject) => {
    const parsed = new URL(url);
    const req = https.request(
      { hostname: parsed.hostname, path: parsed.pathname + parsed.search, ...options },
      (res) => {
        let body = "";
        res.on("data", (c) => (body += c));
        res.on("end", () => resolve({ status: res.statusCode, body: JSON.parse(body) }));
      },
    );
    req.on("error", reject);
    if (options.body) req.write(options.body);
    req.end();
  });
}

async function exchangeAuthCode({ code, codeVerifier, redirectUri, clientId }) {
  const params = new URLSearchParams({
    grant_type: "authorization_code",
    code,
    redirect_uri: redirectUri,
    client_id: clientId,
    code_verifier: codeVerifier,
  });
  const res = await spotifyFetch("https://accounts.spotify.com/api/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded", "Content-Length": Buffer.byteLength(params.toString()) },
    body: params.toString(),
  });
  if (res.status !== 200) throw new Error(`Spotify token exchange failed: ${JSON.stringify(res.body)}`);
  return res.body;
}

async function refreshAccessToken({ refreshToken, clientId, clientSecret }) {
  const params = new URLSearchParams({
    grant_type: "refresh_token",
    refresh_token: refreshToken,
    client_id: clientId,
    client_secret: clientSecret,
  });
  const res = await spotifyFetch("https://accounts.spotify.com/api/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded", "Content-Length": Buffer.byteLength(params.toString()) },
    body: params.toString(),
  });
  if (res.status !== 200) throw new Error(`Spotify refresh failed: ${JSON.stringify(res.body)}`);
  return res.body;
}

async function fetchSpotifyProfile(accessToken) {
  const res = await spotifyFetch("https://api.spotify.com/v1/me", {
    method: "GET",
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  if (res.status !== 200) throw new Error(`Spotify profile fetch failed: ${JSON.stringify(res.body)}`);
  return res.body;
}

// ── CORS headers ──────────────────────────────────────────────────────────────
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
};

function jsonRes(res, body, status = 200) {
  const data = JSON.stringify(body);
  res.writeHead(status, { "Content-Type": "application/json", ...CORS });
  res.end(data);
}

async function readBody(req) {
  return new Promise((resolve, reject) => {
    let data = "";
    req.on("data", (c) => (data += c));
    req.on("end", () => { try { resolve(JSON.parse(data || "{}")); } catch (e) { reject(e); } });
    req.on("error", reject);
  });
}

// ── Route handlers ────────────────────────────────────────────────────────────
async function handleSpotifyAuth(req, res) {
  const { code, codeVerifier, redirectUri } = await readBody(req);
  if (!code || !codeVerifier || !redirectUri) {
    return jsonRes(res, { error: "code, codeVerifier, and redirectUri are required" }, 400);
  }
  const tokens = await exchangeAuthCode({ code, codeVerifier, redirectUri, clientId: SPOTIFY_CLIENT_ID });
  const profile = await fetchSpotifyProfile(tokens.access_token);
  const db = getSql();
  const [user] = await db`
    insert into public.users (spotify_user_id, display_name)
    values (${profile.id}, ${profile.display_name})
    on conflict (spotify_user_id)
    do update set display_name = excluded.display_name, updated_at = now()
    returning id
  `;
  await db`
    insert into private.spotify_tokens (user_id, refresh_token)
    values (${user.id}, ${tokens.refresh_token})
    on conflict (user_id)
    do update set refresh_token = excluded.refresh_token, updated_at = now()
  `;
  const { token, expiresIn } = await mintToken(user.id);
  jsonRes(res, {
    supabaseAccessToken: token,
    supabaseExpiresIn: expiresIn,
    spotifyAccessToken: tokens.access_token,
    spotifyExpiresIn: tokens.expires_in,
    spotifyUserId: profile.id,
  });
}

async function handleSpotifyRefresh(req, res) {
  const auth = req.headers.authorization;
  if (!auth?.startsWith("Bearer ")) return jsonRes(res, { error: "Missing Authorization" }, 401);
  let userId;
  try { userId = await verifyToken(auth.slice(7)); } catch { return jsonRes(res, { error: "Invalid token" }, 401); }
  const db = getSql();
  const rows = await db`select refresh_token from private.spotify_tokens where user_id = ${userId}`;
  if (!rows.length) return jsonRes(res, { error: "User not found" }, 404);
  const tokens = await refreshAccessToken({ refreshToken: rows[0].refresh_token, clientId: SPOTIFY_CLIENT_ID, clientSecret: SPOTIFY_CLIENT_SECRET });
  if (tokens.refresh_token) {
    await db`update private.spotify_tokens set refresh_token = ${tokens.refresh_token}, updated_at = now() where user_id = ${userId}`;
  }
  const { token, expiresIn } = await mintToken(userId);
  jsonRes(res, { spotifyAccessToken: tokens.access_token, spotifyExpiresIn: tokens.expires_in, supabaseAccessToken: token, supabaseExpiresIn: expiresIn });
}

async function handleDeleteAccount(req, res) {
  const auth = req.headers.authorization;
  if (!auth?.startsWith("Bearer ")) return jsonRes(res, { error: "Missing Authorization" }, 401);
  let userId;
  try { userId = await verifyToken(auth.slice(7)); } catch { return jsonRes(res, { error: "Invalid token" }, 401); }
  const db = getSql();
  await db`delete from public.users where id = ${userId}`;
  jsonRes(res, { deleted: true });
}

// ── PostgREST proxy ───────────────────────────────────────────────────────────
async function proxyToPostgrest(req, res) {
  // Supabase client sends to /rest/v1/*; PostgREST expects /* (no prefix).
  // Also pass through /auth/v1/* so health checks work.
  const pgrPath = req.url.replace(/^\/rest\/v1/, "");
  const url = `${POSTGREST}${pgrPath}`;
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  const body = Buffer.concat(chunks);

  try {
    const upstream = await fetch(url, {
      method: req.method,
      headers: Object.fromEntries(
        Object.entries(req.headers).filter(([k]) => k !== "host"),
      ),
      body: body.length ? body : undefined,
    });
    const respBody = await upstream.arrayBuffer();
    res.writeHead(upstream.status, Object.fromEntries(upstream.headers.entries()));
    res.end(Buffer.from(respBody));
  } catch (err) {
    jsonRes(res, { error: `PostgREST unreachable: ${err.message}` }, 502);
  }
}

// ── Main server ───────────────────────────────────────────────────────────────
const routes = {
  "/functions/v1/spotify-auth": handleSpotifyAuth,
  "/functions/v1/spotify-refresh": handleSpotifyRefresh,
  "/functions/v1/delete-account": handleDeleteAccount,
};

const server = http.createServer(async (req, res) => {
  if (req.method === "OPTIONS") {
    res.writeHead(200, CORS);
    return res.end("ok");
  }
  const path = req.url.split("?")[0];
  const handler = routes[path];
  try {
    if (handler) {
      await handler(req, res);
    } else {
      await proxyToPostgrest(req, res);
    }
  } catch (err) {
    console.error(`[${path}]`, err.message);
    jsonRes(res, { error: String(err.message) }, 500);
  }
});

server.listen(54321, "127.0.0.1", () => {
  console.log("SoundMap local gateway running on http://127.0.0.1:54321");
  console.log("  /functions/v1/* → Node.js handlers");
  console.log("  /rest/v1/*      → PostgREST http://127.0.0.1:54320");
});
