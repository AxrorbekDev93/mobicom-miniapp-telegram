#!/usr/bin/env bash
# Resumable download of /var/www/mobicom/media from the old server in small chunks.
# Read-only on the server: streams tar to the local machine, nothing written there.
# Re-run safely: finished chunks are skipped.
set -u
DEST="${1:-/c/Users/user/mobicom-migration-20261124/files/media}"
HOST=root@165.227.172.183
SSH=(ssh -i "$HOME/.ssh/mobicom_migration_ed25519" -o IdentitiesOnly=yes -o BatchMode=yes -o ServerAliveInterval=15 -o ConnectTimeout=20 "$HOST")
mkdir -p "$DEST/lists" "$DEST/parts"
cd "$DEST"

if [ ! -s lists/all.txt ]; then
  "${SSH[@]}" "cd /var/www/mobicom && find media -type f | sort" > lists/all.txt || exit 1
fi
rm -f lists/chunk_*
split -l 300 -d -a 3 lists/all.txt lists/chunk_
total=$(ls lists/chunk_* | wc -l); n=0; fail=0
for c in lists/chunk_*; do
  n=$((n+1)); name=$(basename "$c"); out="parts/$name.tar"
  [ -f "parts/$name.ok" ] && continue
  ok=0
  for try in 1 2 3 4 5; do
    "${SSH[@]}" "cd /var/www/mobicom && nice -n 19 ionice -c3 tar -c -T - 2>/dev/null" < "$c" > "$out"
    if tar -tf "$out" >/dev/null 2>&1; then ok=1; break; fi
    echo "  $name try $try failed, retry"; sleep 5
  done
  if [ $ok = 1 ]; then touch "parts/$name.ok"; echo "[$n/$total] $name ok $(du -h "$out" | cut -f1)"
  else echo "[$n/$total] $name FAILED"; fail=$((fail+1)); fi
done
echo "DONE: $(ls parts/*.ok | wc -l)/$total chunks, failed=$fail, size $(du -sh parts | cut -f1)"
