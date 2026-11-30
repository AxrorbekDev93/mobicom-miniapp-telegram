#!/usr/bin/env bash
# Mobicom deploy: bring /var/www/mobicom-src to origin/<branch> and restart ONLY Mobicom services.
#
# Isolation rules (other projects on the same server, e.g. LENYES, are never touched):
#   * works only inside $APP (git checkout) — .env, media, logs, .venv are untracked and kept;
#   * restarts only the units listed below (all named mobicom-*), never nginx, PostgreSQL or lenyes-*;
#   * one deploy at a time (flock); health check after restart, automatic code rollback on failure.
#
# Usage: deploy.sh [branch]        (run as the "mobicom" user; GitHub Actions calls it over SSH)
set -Eeuo pipefail

APP=/var/www/mobicom-src
BRANCH="${1:-main}"
HEALTH_URL="http://127.0.0.1:8000/api/mobile/v1/health/"
WEB_UNIT="mobicom-web"
WORKER_UNITS=(mobicom-broadcast-worker mobicom-direct-order-groups mobicom-sales-conversation)
LOG=/var/log/mobicom-deploy/deploy.log

mkdir -p "$(dirname "$LOG")"
exec > >(tee -a "$LOG") 2>&1
echo "=== $(date -Is) deploy $BRANCH"

exec 9>/tmp/mobicom-deploy.lock
flock -n 9 || { echo "another Mobicom deploy is running, stop"; exit 1; }

cd "$APP"
PREV=$(git rev-parse HEAD)
git fetch --quiet origin "$BRANCH"
NEXT=$(git rev-parse "origin/$BRANCH")
if [[ "$PREV" == "$NEXT" ]]; then
  echo "already at $NEXT"
  exit 0
fi
CHANGED=$(git diff --name-only "$PREV" "$NEXT")
echo "update ${PREV:0:8} -> ${NEXT:0:8}"
echo "$CHANGED" | sed 's/^/  /'

# reset --hard never deletes untracked files (.env, media, logs, .venv). Never run "git clean" here.
git reset --quiet --hard "$NEXT"

changed() { grep -qE "$1" <<<"$CHANGED"; }

restart_backend() {
  sudo /bin/systemctl reload-or-restart "$WEB_UNIT"
  for unit in "${WORKER_UNITS[@]}"; do
    if systemctl list-unit-files "$unit.service" --no-legend | grep -q .; then
      sudo /bin/systemctl restart "$unit"
    fi
  done
}

healthy() {
  for _ in $(seq 1 30); do
    curl -fsS -m 5 "$HEALTH_URL" >/dev/null 2>&1 && return 0
    sleep 2
  done
  return 1
}

if changed '^backend/'; then
  cd "$APP/backend"
  if changed '^backend/requirements\.txt$'; then
    .venv/bin/pip install --quiet -r requirements.txt
  fi
  .venv/bin/python manage.py migrate --noinput
  .venv/bin/python manage.py collectstatic --noinput --verbosity 0
  restart_backend
  if ! healthy; then
    echo "!!! health check failed, rolling code back to ${PREV:0:8}"
    cd "$APP"
    git reset --quiet --hard "$PREV"
    restart_backend
    healthy && echo "rolled back, site is up" || echo "!!! site still down after rollback — check: journalctl -u $WEB_UNIT"
    echo "note: database migrations are NOT reverted automatically"
    exit 1
  fi
  echo "backend updated, health OK"
fi

if changed '^frontend/'; then
  # /var/www/mobicom-ui is a symlink to $APP/frontend — nginx serves the new files right away.
  echo "mini app frontend updated"
fi

if ! changed '^(backend|frontend)/'; then
  echo "no server-side changes (mobile app / docs only), nothing restarted"
fi
echo "=== done $(git rev-parse --short HEAD)"
