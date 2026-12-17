#!/usr/bin/env bash
# Builds and starts Verilo on a Linux server, or updates it: the Linux counterpart of deploy.ps1.
#   hosting/deploy.sh            pull the branch this copy follows, back up, migrate, build, restart, check
#   hosting/deploy.sh --no-pull  the same with the code that's here
# A website that doesn't answer within two minutes is undone: the previous code and images come back. Migrations
# already applied stay (they are written to keep working with the code before them).
set -euo pipefail
cd "$(dirname "$0")"

pull=1
for arg in "$@"; do
  case $arg in
    --no-pull) pull=0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done
say() { echo "[$(date '+%F %T')] $*"; }

if [ ! -f .env ]; then
  ./setup-env.sh
  echo "Now fill in hosting/.env (domain, SMTP, NEXT_PUBLIC_*), then run this again." >&2
  exit 1
fi
domain=$(grep -E '^VERILO_DOMAIN=' .env | tail -1 | cut -d= -f2- | tr -d '\r" ' || true)
case $domain in
  "" | *example.com) echo "Set VERILO_DOMAIN in hosting/.env to Verilo's domain." >&2; exit 1 ;;
esac
[ -f ../workers/.env ] || say "No workers/.env: the pipeline runs without AI (no summaries or tags) until you add it."

old=$(git rev-parse HEAD)
if [ "$pull" = 1 ]; then
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    say "This copy has changed files: not updating (git status shows them)." >&2
    exit 1
  fi
  git pull -q --ff-only
fi
new=$(git rev-parse HEAD)
say "Deploying $(git log -1 --format='%h %s')"

docker network inspect web >/dev/null 2>&1 || docker network create web >/dev/null
docker compose up -d --wait --quiet-pull db auth rest gateway
./backup.sh before-update
./migrate.sh

for image in verilo-web verilo-workers; do
  docker image inspect "$image:latest" >/dev/null 2>&1 && docker tag "$image:latest" "$image:previous"
done
docker compose build --pull -q web workers
# The source list and the topics, from workers/data (both are safe to run again)
docker compose run --rm -T workers python -m verilo_workers sync-sources
docker compose run --rm -T workers python -m verilo_workers sync-topics
docker compose up -d --remove-orphans

# The local tagging model, when Ollama is switched on (COMPOSE_PROFILES=ollama)
if docker compose ps --services | grep -qx ollama; then
  tagger=$(grep -hE '^VERILO_AI_TAGGER=ollama:' ../workers/.env 2>/dev/null | tail -1 | cut -d: -f2- | tr -d '\r" ' || true)
  model=${tagger:-gemma4:e4b}
  say "Making sure Ollama has $model (the first time downloads several GB)..."
  docker compose exec -T ollama ollama pull "$model" >/dev/null
fi

answers() {
  docker compose exec -T web node -e "fetch('http://localhost:3001/').then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))" >/dev/null 2>&1
}
for _ in $(seq 60); do answers && break; sleep 2; done
if ! answers; then
  say "The website doesn't answer: going back to $(git log -1 --format=%h "$old")." >&2
  docker compose logs --tail 40 web >&2 || true
  [ "$new" != "$old" ] && git reset -q --keep "$old"
  for image in verilo-web verilo-workers; do
    docker image inspect "$image:previous" >/dev/null 2>&1 && docker tag "$image:previous" "$image:latest"
  done
  docker compose up -d --force-recreate web workers
  exit 1
fi

./proxy/install.sh verilo VERILO_DOMAIN "$domain"
say "Verilo is up at https://$domain"
