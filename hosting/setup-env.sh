#!/usr/bin/env bash
# Makes hosting/.env from .env.example, filling in every secret that's still empty: the database password, the
# JWT secret and the two keys signed with it, and the website's secrets. Safe to run again: it never replaces a
# value already set (to move from home-server, put UNSUBSCRIBE_SECRET in first; see HOSTING.md).
set -euo pipefail
cd "$(dirname "$0")"

[ -f .env ] || cp .env.example .env

value() { grep -E "^$1=" .env | tail -1 | cut -d= -f2- | tr -d '\r'; }
set_value() {
  grep -v "^$1=" .env > .env.new || true
  echo "$1=$2" >> .env.new
  mv .env.new .env
}
random() { openssl rand -hex "$1"; }
b64url() { openssl base64 -A | tr '+/' '-_' | tr -d '='; }
# An HS256 token for a database role, valid ten years
jwt() {
  local now header payload signature
  now=$(date +%s)
  header=$(printf '{"alg":"HS256","typ":"JWT"}' | b64url)
  payload=$(printf '{"role":"%s","iss":"supabase","iat":%s,"exp":%s}' "$1" "$now" "$((now + 315360000))" | b64url)
  signature=$(printf '%s.%s' "$header" "$payload" | openssl dgst -sha256 -hmac "$2" -binary | b64url)
  printf '%s.%s.%s' "$header" "$payload" "$signature"
}

for name in POSTGRES_PASSWORD REVALIDATE_SECRET BRIEFING_SECRET UNSUBSCRIBE_SECRET; do
  [ -n "$(value $name)" ] || set_value "$name" "$(random 24)"
done
if [ -z "$(value JWT_SECRET)" ]; then
  set_value JWT_SECRET "$(random 32)"
  # New secret, so new keys
  set_value ANON_KEY ""
  set_value SERVICE_ROLE_KEY ""
fi
secret=$(value JWT_SECRET)
[ -n "$(value ANON_KEY)" ] || set_value ANON_KEY "$(jwt anon "$secret")"
[ -n "$(value SERVICE_ROLE_KEY)" ] || set_value SERVICE_ROLE_KEY "$(jwt service_role "$secret")"
chmod 600 .env

echo "hosting/.env is ready. Fill in VERILO_DOMAIN, the SMTP settings and what the site shows (NEXT_PUBLIC_*)."
