#!/usr/bin/env bash
# One-time setup of Mobicom on a NEW Ubuntu 22.04+ server so it can be updated from git.
# Run as root. Safe to re-run. Does not touch other projects (LENYES etc.).
#
# Layout (same paths as the old server, so existing systemd units and nginx config keep working):
#   /var/www/mobicom-src            git checkout of this repository (owner: mobicom)
#   /var/www/mobicom   -> /var/www/mobicom-src/backend    (+ untracked .env, .venv, media, logs)
#   /var/www/mobicom-ui -> /var/www/mobicom-src/frontend
set -Eeuo pipefail

REPO_URL="${REPO_URL:-https://github.com/AxrorbekDev93/mobicom-miniapp-telegram.git}"
SRC=/var/www/mobicom-src
APP_USER=mobicom

apt-get update -q
apt-get install -y -q git python3-venv python3-dev build-essential libpq-dev postgresql nginx certbot \
  python3-certbot-nginx curl

id "$APP_USER" >/dev/null 2>&1 || useradd --system --create-home --shell /bin/bash "$APP_USER"

if [[ ! -d "$SRC/.git" ]]; then
  git clone "$REPO_URL" "$SRC"
fi

for link in /var/www/mobicom:/var/www/mobicom-src/backend /var/www/mobicom-ui:/var/www/mobicom-src/frontend; do
  path=${link%%:*}; target=${link#*:}
  if [[ -e "$path" && ! -L "$path" ]]; then
    echo "!!! $path exists and is not a symlink — move it away first (data like media/.env go INTO $target)"
    exit 1
  fi
  ln -sfn "$target" "$path"
done

cd "$SRC/backend"
[[ -d .venv ]] || python3 -m venv .venv
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -r requirements.txt
mkdir -p media logs staticfiles
[[ -f .env ]] || { cp .env.example .env; chmod 600 .env; echo ">>> fill in $SRC/backend/.env"; }

chown -R "$APP_USER:$APP_USER" "$SRC"
chmod +x "$SRC/deploy/server/deploy.sh"
install -d -o "$APP_USER" -g "$APP_USER" /var/log/mobicom-deploy

# The deploy user may restart ONLY Mobicom units — nothing else.
cat >/etc/sudoers.d/mobicom-deploy <<'EOF'
mobicom ALL=(root) NOPASSWD: /bin/systemctl reload-or-restart mobicom-web, /bin/systemctl restart mobicom-web, /bin/systemctl restart mobicom-broadcast-worker, /bin/systemctl restart mobicom-direct-order-groups, /bin/systemctl restart mobicom-sales-conversation
EOF
chmod 440 /etc/sudoers.d/mobicom-deploy
visudo -cf /etc/sudoers.d/mobicom-deploy

install -d -m 700 -o "$APP_USER" -g "$APP_USER" "/home/$APP_USER/.ssh"
touch "/home/$APP_USER/.ssh/authorized_keys"
chown "$APP_USER:$APP_USER" "/home/$APP_USER/.ssh/authorized_keys"
chmod 600 "/home/$APP_USER/.ssh/authorized_keys"

cat <<EOF

Done. Next steps (see deploy/README.md):
  1. Fill $SRC/backend/.env (DJANGO_SECRET_KEY = the current production key, DB_*, tokens).
  2. Restore the database and media, install systemd units and nginx config, issue SSL.
  3. Add the GitHub Actions public key to /home/$APP_USER/.ssh/authorized_keys with a forced command:
     command="$SRC/deploy/server/deploy.sh main",no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-pty ssh-ed25519 AAAA... github-deploy
EOF
