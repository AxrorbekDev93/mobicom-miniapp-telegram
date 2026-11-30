#!/usr/bin/env bash
# =============================================================================
# 01_backup_old_server.sh — run ON THE OLD SERVER (165.227.172.183) as root.
# READ-ONLY for production: stops nothing, changes nothing, only reads and
# writes one archive to /root/mobicom-migration-<date>/.
#
#   bash 01_backup_old_server.sh
#
# Result: /root/mobicom-migration-<date>.tar.gz  (+ .sha256)
# =============================================================================
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run as root (sudo -i)"; exit 1; }

STAMP="$(date +%Y%m%d-%H%M)"
OUT="/root/mobicom-migration-$STAMP"
mkdir -p "$OUT"/{db,files,etc,inventory}
log() { echo "[$(date +%H:%M:%S)] $*"; }

BACKEND=/var/www/mobicom
FRONTEND=/var/www/mobicom-ui

# --- 1. Inventory: what is running and how -----------------------------------
log "Inventory"
{
  echo "## host";        hostnamectl 2>/dev/null || hostname
  echo "## os";          cat /etc/os-release
  echo "## disk";        df -h
  echo "## python";      "$BACKEND/.venv/bin/python" --version 2>&1 || true
  echo "## postgres";    sudo -u postgres psql -Atc "select version()" 2>&1 || true
  echo "## listening";   ss -ltnp 2>/dev/null || true
  echo "## services";    systemctl list-units --type=service --all --no-pager | grep -Ei "mobicom|gunicorn|smartup|celery|worker|bot|nginx|postgres|redis" || true
  echo "## timers";      systemctl list-timers --all --no-pager || true
  echo "## processes";   ps aux | grep -Ei "gunicorn|manage.py|python|node" | grep -v grep || true
} > "$OUT/inventory/server.txt" 2>&1
"$BACKEND/.venv/bin/pip" freeze > "$OUT/inventory/pip-freeze.txt" 2>/dev/null || true

# crontabs of all users
for u in $(cut -d: -f1 /etc/passwd); do
  c="$(crontab -l -u "$u" 2>/dev/null || true)"
  [ -n "$c" ] && printf '%s\n' "$c" > "$OUT/inventory/crontab-$u.txt"
done
cp -a /etc/cron.d "$OUT/etc/" 2>/dev/null || true

# --- 2. Databases (every DB + roles) -----------------------------------------
log "PostgreSQL dumps"
sudo -u postgres pg_dumpall --globals-only > "$OUT/db/globals.sql"
for db in $(sudo -u postgres psql -Atc "select datname from pg_database where not datistemplate and datname<>'postgres'"); do
  log "  pg_dump $db"
  sudo -u postgres pg_dump -Fc "$db" > "$OUT/db/$db.dump"
done
sudo -u postgres psql -Atc "select datname, pg_size_pretty(pg_database_size(datname)) from pg_database" > "$OUT/inventory/db-sizes.txt"

# --- 3. Application files (code, frontend, media, .env) -----------------------
log "Application files"
EXCL=(--exclude='.venv' --exclude='venv' --exclude='node_modules' --exclude='__pycache__' --exclude='*.pyc')
tar -C / "${EXCL[@]}" -cf "$OUT/files/var-www-mobicom.tar"    "${BACKEND#/}"
tar -C / "${EXCL[@]}" -cf "$OUT/files/var-www-mobicom-ui.tar" "${FRONTEND#/}"
for d in /opt/mobicom-*; do
  [ -e "$d" ] && tar -C / "${EXCL[@]}" -cf "$OUT/files/opt-$(basename "$d").tar" "${d#/}"
done

# --- 4. System configs --------------------------------------------------------
log "System configs"
cp -a /etc/mobicom              "$OUT/etc/" 2>/dev/null || true
cp -a /etc/nginx                "$OUT/etc/" 2>/dev/null || true
cp -a /etc/letsencrypt          "$OUT/etc/" 2>/dev/null || true
mkdir -p "$OUT/etc/systemd"
grep -rlEi "mobicom|gunicorn|/var/www|/opt/mobicom" /etc/systemd/system/ 2>/dev/null \
  | xargs -r -I{} cp -a {} "$OUT/etc/systemd/" || true

# --- 5. Pack ------------------------------------------------------------------
log "Packing"
tar -C /root -czf "$OUT.tar.gz" "$(basename "$OUT")"
sha256sum "$OUT.tar.gz" > "$OUT.tar.gz.sha256"
chmod 600 "$OUT.tar.gz" "$OUT.tar.gz.sha256"
rm -rf "$OUT"

log "DONE: $OUT.tar.gz ($(du -h "$OUT.tar.gz" | cut -f1))"
echo "This archive contains SECRETS (.env, DB, SSL keys). Copy it only to the new server, then delete it."
