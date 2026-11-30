#!/usr/bin/env bash
# =============================================================================
# 02_setup_new_server.sh — run ON THE NEW SERVER (Ubuntu 22.04/24.04) as root.
#
#   bash 02_setup_new_server.sh /root/mobicom-migration-YYYYMMDD-HHMM.tar.gz
#
# Restores code, DB, media, .env, nginx, SSL and systemd units from the archive
# made by 01_backup_old_server.sh. Starts ONLY the web part (gunicorn + nginx).
# Background workers / cron are installed but NOT enabled — enable them only at
# cutover, after they are stopped on the old server (otherwise orders and
# Telegram messages would be processed twice).
# Safe to re-run: the DB restore asks before dropping existing databases.
# =============================================================================
set -euo pipefail

ARCHIVE="${1:?usage: $0 /root/mobicom-migration-*.tar.gz}"
[ "$(id -u)" -eq 0 ] || { echo "Run as root"; exit 1; }
log() { echo "[$(date +%H:%M:%S)] $*"; }

# --- 0. Verify & unpack ---------------------------------------------------------
[ -f "$ARCHIVE.sha256" ] && (cd "$(dirname "$ARCHIVE")" && sha256sum -c "$(basename "$ARCHIVE").sha256")
WORK="$(mktemp -d /root/mobicom-restore.XXXX)"
tar -C "$WORK" -xzf "$ARCHIVE"
SRC="$(find "$WORK" -mindepth 1 -maxdepth 1 -type d | head -1)"
log "Unpacked to $SRC"

# --- 1. Packages ----------------------------------------------------------------
log "Installing packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq postgresql postgresql-contrib nginx python3 python3-venv python3-dev \
  build-essential libpq-dev libjpeg-dev zlib1g-dev certbot python3-certbot-nginx rsync

# --- 2. Files -------------------------------------------------------------------
log "Restoring application files"
for t in "$SRC"/files/*.tar; do tar -C / -xpf "$t"; done
[ -d "$SRC/etc/mobicom" ]     && rsync -a "$SRC/etc/mobicom/"     /etc/mobicom/
[ -d "$SRC/etc/letsencrypt" ] && rsync -a "$SRC/etc/letsencrypt/" /etc/letsencrypt/
[ -d "$SRC/etc/nginx" ]       && rsync -a --exclude 'modules-enabled' "$SRC/etc/nginx/" /etc/nginx/

# owner of the app dir on the old server (www-data by default)
APP_USER="$(stat -c %U /var/www/mobicom 2>/dev/null || echo www-data)"
id "$APP_USER" >/dev/null 2>&1 || useradd --system --home /var/www/mobicom --shell /usr/sbin/nologin "$APP_USER"
chown -R "$APP_USER":"$APP_USER" /var/www/mobicom /var/www/mobicom-ui
mkdir -p /var/www/mobicom/logs && chown "$APP_USER":"$APP_USER" /var/www/mobicom/logs

# --- 3. PostgreSQL --------------------------------------------------------------
log "Restoring PostgreSQL"
systemctl enable --now postgresql
env_get() { grep -E "^$1=" /var/www/mobicom/.env 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '"'"'" ; }
ENV_DB_NAME="$(env_get DB_NAME)"; ENV_DB_USER="$(env_get DB_USER)"
log "  app DB from .env: ${ENV_DB_NAME:-?} (owner ${ENV_DB_USER:-?})"
sudo -u postgres psql -q -f "$SRC/db/globals.sql" 2>&1 | grep -v "already exists" || true
for f in "$SRC"/db/*.dump; do
  db="$(basename "$f" .dump)"
  if sudo -u postgres psql -Atc "select 1 from pg_database where datname='$db'" | grep -q 1; then
    read -r -p "Database $db exists. Drop and restore it? [y/N] " a
    [ "$a" = "y" ] || { log "  skip $db"; continue; }
    sudo -u postgres dropdb "$db"
  fi
  owner=""
  [ "$db" = "$ENV_DB_NAME" ] && owner="$ENV_DB_USER"
  sudo -u postgres createdb ${owner:+-O "$owner"} "$db"
  log "  pg_restore $db"
  sudo -u postgres pg_restore -d "$db" --no-privileges "$f" || log "  (pg_restore reported warnings for $db — check above)"
done

# --- 4. Python venv -------------------------------------------------------------
log "Creating virtualenv"
cd /var/www/mobicom
sudo -u "$APP_USER" python3 -m venv .venv
REQ="$SRC/inventory/pip-freeze.txt"
sudo -u "$APP_USER" .venv/bin/pip install -q --upgrade pip
sudo -u "$APP_USER" .venv/bin/pip install -q -r "$REQ"
sudo -u "$APP_USER" .venv/bin/python manage.py check
sudo -u "$APP_USER" .venv/bin/python manage.py migrate --plan | tail -5   # should say "No planned migration operations."
sudo -u "$APP_USER" .venv/bin/python manage.py collectstatic --noinput -v0

# --- 5. systemd -----------------------------------------------------------------
log "Installing systemd units (web only is started)"
WORKERS=(); WEB_UNITS=()
for u in "$SRC"/etc/systemd/*; do
  [ -f "$u" ] || continue
  cp -a "$u" /etc/systemd/system/
  name="$(basename "$u")"
  if grep -qiE "gunicorn" "$u"; then WEB_UNITS+=("$name"); else WORKERS+=("$name"); fi
done
systemctl daemon-reload
for w in "${WEB_UNITS[@]:-}"; do [ -n "$w" ] && systemctl enable --now "$w"; done

# cron — saved, NOT installed
mkdir -p /root/mobicom-cron-pending
cp -a "$SRC"/inventory/crontab-*.txt /root/mobicom-cron-pending/ 2>/dev/null || true
[ -d "$SRC/etc/cron.d" ] && cp -a "$SRC/etc/cron.d" /root/mobicom-cron-pending/cron.d

# --- 6. nginx -------------------------------------------------------------------
nginx -t && systemctl enable --now nginx && systemctl reload nginx

cat <<EOF

=========================== DONE ===========================
Web started:      ${WEB_UNITS[*]:-<no gunicorn unit found, check $SRC/inventory/server.txt>}
NOT started yet:  ${WORKERS[*]:-<none>}
Cron (pending):   /root/mobicom-cron-pending/
Inventory of old server: $SRC/inventory/server.txt

Next: test via hosts file (see deploy/README.md), then do the cutover.
Delete the archive afterwards: it contains secrets.
EOF
