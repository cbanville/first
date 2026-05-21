#!/usr/bin/env bash
# Starts the SoundMap local dev stack without Docker.
#
# Pre-requisites (one-time):
#   sudo -u postgres pg_ctlcluster 16 main start
#   sudo -u postgres psql -c "ALTER USER postgres PASSWORD 'postgres';"
#   sudo -u postgres psql -c "ALTER USER authenticator PASSWORD 'postgres';" 2>/dev/null || \
#     sudo -u postgres psql -c "CREATE ROLE authenticator NOINHERIT LOGIN PASSWORD 'postgres';"
#   sudo -u postgres psql -c "CREATE DATABASE soundmap;"
#   sudo -u postgres psql -d soundmap -c "CREATE EXTENSION postgis; CREATE EXTENSION pgcrypto;"
#   sudo -u postgres psql -d soundmap -f migrations/0001_init.sql
#
# PostgREST binary expected at /tmp/postgrest:
#   curl -sL https://github.com/PostgREST/postgrest/releases/download/v12.2.0/postgrest-v12.2.0-linux-static-x64.tar.xz | tar -xJ -C /tmp

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ── Load .env ────────────────────────────────────────────────────────────────
ENV_FILE="$SCRIPT_DIR/.env"
if [[ ! -f "$ENV_FILE" ]]; then
  echo "ERROR: $ENV_FILE not found. Copy .env.example and fill in values." >&2
  exit 1
fi
set -o allexport
# shellcheck disable=SC1090
source "$ENV_FILE"
set +o allexport

# ── PostgREST config ─────────────────────────────────────────────────────────
PGREST_BIN="${POSTGREST_BIN:-/tmp/postgrest}"
if [[ ! -x "$PGREST_BIN" ]]; then
  echo "ERROR: PostgREST not found at $PGREST_BIN" >&2
  echo "  curl -sL https://github.com/PostgREST/postgrest/releases/download/v12.2.0/postgrest-v12.2.0-linux-static-x64.tar.xz | tar -xJ -C /tmp" >&2
  exit 1
fi

cat > /tmp/postgrest.conf <<PGCONF
db-uri = "postgresql://authenticator:postgres@127.0.0.1:5432/soundmap"
db-schemas = "public"
db-anon-role = "anon"
jwt-secret = "${APP_JWT_SECRET}"
jwt-secret-is-base64 = false
server-host = "127.0.0.1"
server-port = 54320
PGCONF

# ── Start PostgREST ──────────────────────────────────────────────────────────
echo "Starting PostgREST on :54320..."
"$PGREST_BIN" /tmp/postgrest.conf > /tmp/postgrest.log 2>&1 &
PGREST_PID=$!

# ── Start Node.js gateway ────────────────────────────────────────────────────
echo "Starting gateway on :54321..."
node "$SCRIPT_DIR/local-server/gateway.mjs" &
GATEWAY_PID=$!

echo ""
echo "Local stack up:"
echo "  Supabase URL : http://127.0.0.1:54321"
echo "  PostgREST    : http://127.0.0.1:54320 (internal)"
echo "  DB           : postgresql://postgres@127.0.0.1:5432/soundmap"
echo ""
echo "Press Ctrl-C to stop."
trap "kill $PGREST_PID $GATEWAY_PID 2>/dev/null; exit" INT TERM
wait
