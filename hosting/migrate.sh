#!/usr/bin/env bash
# Applies the migrations in supabase/migrations that the database hasn't had yet, oldest first, each in one
# transaction, as the Supabase CLI does: it keeps the same record (supabase_migrations.schema_migrations), so a
# database copied from home-server already counts the migrations it has. Needs the db and auth services running
# (auth creates the auth schema the migrations refer to). deploy.sh runs it.
set -euo pipefail
cd "$(dirname "$0")"

psql() { docker compose exec -T -e PGOPTIONS="-c client_min_messages=warning" db psql -h localhost -U postgres -d postgres -v ON_ERROR_STOP=1 -q "$@"; }

psql <<'SQL'
create schema if not exists supabase_migrations;
create table if not exists supabase_migrations.schema_migrations (
  version text primary key,
  statements text[],
  name text
);
SQL

applied=$(psql -At -c "select version from supabase_migrations.schema_migrations")
count=0
for file in ../supabase/migrations/*.sql; do
  base=$(basename "$file" .sql)
  version=${base%%_*}
  name=${base#*_}
  grep -qx "$version" <<<"$applied" && continue
  echo "Migration $base"
  {
    echo "begin;"
    cat "$file"
    echo
    echo "insert into supabase_migrations.schema_migrations (version, name) values ('$version', '$name');"
    echo "commit;"
  } | psql
  count=$((count + 1))
done
echo "Migrations: $count applied, $(grep -c . <<<"$applied" || true) already there."
