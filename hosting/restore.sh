#!/usr/bin/env bash
# Puts the data from a database dump into this server's Verilo: a nightly file from backup.sh, or the dump made
# on home-server when moving (HOSTING.md, "Moving from home-server"). The tables come from the migrations, so the
# dump must be from the same version of Verilo (the same migrations); the data comes from the dump.
# EVERYTHING in this server's database is replaced: stories, readers and their accounts.
#   hosting/restore.sh <file.dump> --yes
set -euo pipefail
cd "$(dirname "$0")"

dump=${1:-}
if [ -z "$dump" ] || [ ! -f "$dump" ] || [ "${2:-}" != "--yes" ]; then
  echo "Usage: hosting/restore.sh <file.dump> --yes   (replaces everything in this server's Verilo database)" >&2
  exit 2
fi

as_admin() { docker compose exec -T -e PGOPTIONS="-c client_min_messages=warning" db psql -U supabase_admin -d postgres -v ON_ERROR_STOP=1 -q "$@"; }

echo "Stopping the website and the pipeline..."
docker compose stop web workers >/dev/null 2>&1 || true
docker compose up -d --wait db auth rest gateway
./migrate.sh

# Compare the migrations: data only fits the tables of the same version
docker compose cp "$dump" db:/tmp/restore.dump >/dev/null 2>&1
theirs=$(docker compose exec -T db sh -c "pg_restore --data-only -n supabase_migrations -t schema_migrations -f - /tmp/restore.dump" \
  | grep -oE "^[0-9]{14}" | sort | tail -1 || true)
ours=$(ls ../supabase/migrations | grep -oE "^[0-9]{14}" | sort | tail -1)
if [ -n "$theirs" ] && [ "$theirs" != "$ours" ]; then
  echo "The dump's newest migration is $theirs and this code's is $ours: deploy the same version on both first." >&2
  exit 1
fi

echo "Emptying this database..."
as_admin <<'SQL'
do $$
declare t text;
begin
  select string_agg(format('%I.%I', schemaname, tablename), ', ') into t
    from pg_tables where schemaname = 'public';
  if t is not null then execute 'truncate ' || t || ' restart identity cascade'; end if;
end $$;
truncate auth.users cascade;
SQL

echo "Loading the accounts and the data..."
# Triggers stay off while loading (a new account would otherwise get a second profile row)
docker compose exec -T db pg_restore -U supabase_admin -d postgres --data-only --disable-triggers --single-transaction \
  -n auth -t users -t identities /tmp/restore.dump
docker compose exec -T db pg_restore -U supabase_admin -d postgres --data-only --disable-triggers --single-transaction \
  -n public /tmp/restore.dump
docker compose exec -T db rm -f /tmp/restore.dump

echo "Starting the website and the pipeline..."
docker compose up -d
as_admin -At -c "select 'Restored: ' || (select count(*) from auth.users) || ' accounts, ' || (select count(*) from public.stories) || ' stories.'"
