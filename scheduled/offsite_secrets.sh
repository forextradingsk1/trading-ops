#!/usr/bin/env bash
# Off-site ENCRYPTED backup of what git cannot hold: secrets / env files, the bot state volumes and the
# price-watcher state -> github.com/forextradingsk1/trading-backups (private), folder salattu/.
#
# Encrypted with age to a PUBLIC key (below). The private key is NOT on this server: it lives on Kai's PC
# (C:\Users\kaipi\.age\trading-backups.key) and in the password manager. Without it nobody can open the files.
#
# Timer: trading-offsite-secrets.timer, daily 01:45 UTC (after Sakke's offsite-github 01:30).
# Keeps the last 14 daily bundles + every 1st of the month. Any failure -> Telegram alert.
#
# RESTORE (on any machine with age and the private key):
#   git clone git@github.com:forextradingsk1/trading-backups.git && cd trading-backups
#   age -d -i trading-backups.key salattu/secrets_YYYY-MM-DD.tar.gz.age | tar xzf - -C restore/
#   restore/files/...         -> the files, under their absolute paths (home/kaitsu/..., home/sakke/...)
#   restore/volumes/<v>.tar.gz -> docker volume create <v>
#                                docker run --rm -v <v>:/v -i postgres:16 tar -C /v -xzf - < restore/volumes/<v>.tar.gz
set -euo pipefail

RECIPIENT=age1v53ax6dyxxdsem6f4gq4q2ttvpn67jzv8emdnf86slfpe9dzw9ts2vfetf
REPO_URL=git@github.com:forextradingsk1/trading-backups.git
REPO=$HOME/.cache/trading-backups-salattu
KANSIO=salattu
SAILYTA_PAIVIA=14
MIN_VOLUMES=10
TAR_IMAGE=postgres:16          # any local image with tar; only used to read the volumes (read-only mount)

FILES=(
  /home/kaitsu/trading/setup/.env
  /home/kaitsu/trading/setup/trading-dashboard/.env
  /home/kaitsu/trading/setup/docker-compose.kaitsu-vm.yml
  /home/kaitsu/trading/jobs/strategy-lab/.env
  /home/kaitsu/trading/jobs/scripts/backup.env
  /home/kaitsu/.trading_alerts/telegram_token.txt
  /home/kaitsu/.trading_alerts/telegram_chat_id.txt
  /home/kaitsu/.trading_alerts/seen.json
  /home/kaitsu/.trading_alerts/watch_state.json
)

log() { echo "[$(date '+%F %T')] $*"; }

alert() {
  local msg="🚨 Encrypted off-site backup FAILED ($(date '+%F %T')): $*"
  log "$msg"
  local token chat
  token=$(cat /home/kaitsu/.trading_alerts/telegram_token.txt 2>/dev/null || true)
  chat=$(cat /home/kaitsu/.trading_alerts/telegram_chat_id.txt 2>/dev/null || true)
  [ -n "$token" ] && [ -n "$chat" ] && curl -s -m 15 "https://api.telegram.org/bot${token}/sendMessage" \
      --data-urlencode "chat_id=${chat}" --data-urlencode "text=${msg}" >/dev/null || true
}
trap 'alert "line $LINENO: $BASH_COMMAND"' ERR

W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
chmod 700 "$W"
mkdir -p "$W/bundle/files" "$W/bundle/volumes"

# 1) files (absolute paths kept under files/)
for f in "${FILES[@]}"; do
  [ -r "$f" ] || { alert "missing or unreadable: $f"; exit 1; }
done
tar -C / -cf - "${FILES[@]#/}" | tar -C "$W/bundle/files" -xf -

# 2) bot state volumes, read-only
mapfile -t VOLS < <(docker volume ls -q | grep -E '^trading-setup_.*[-_]state$' | sort)
[ "${#VOLS[@]}" -ge "$MIN_VOLUMES" ] || { alert "only ${#VOLS[@]} state volumes (expected >= $MIN_VOLUMES)"; exit 1; }
for v in "${VOLS[@]}"; do
  docker run --rm --network none -v "$v":/v:ro --entrypoint tar "$TAR_IMAGE" -C /v -czf - . > "$W/bundle/volumes/$v.tar.gz"
  gzip -t "$W/bundle/volumes/$v.tar.gz"
done
printf '%s\n' "created $(date -u '+%F %T') UTC on $(hostname)" "files: ${FILES[*]}" "volumes: ${VOLS[*]}" \
  > "$W/bundle/MANIFEST.txt"

# 3) bundle + encrypt (the plaintext tar never leaves $W, which is removed on exit)
tar -C "$W/bundle" -czf "$W/bundle.tar.gz" .
N=$(tar -tzf "$W/bundle.tar.gz" | grep -vc '/$')
[ "$N" -ge $(( ${#FILES[@]} + MIN_VOLUMES + 1 )) ] || { alert "bundle has only $N files"; exit 1; }
age -r "$RECIPIENT" -o "$W/bundle.tar.gz.age" "$W/bundle.tar.gz"
head -c 21 "$W/bundle.tar.gz.age" | grep -q '^age-encryption.org/v1' || { alert "age output has no age header"; exit 1; }
KOKO=$(stat -c %s "$W/bundle.tar.gz.age")

# 4) repo (own shallow clone, separate from offsite_github.sh's)
if [ ! -d "$REPO/.git" ]; then
  mkdir -p "$(dirname "$REPO")"
  git clone -q --depth 1 "$REPO_URL" "$REPO"
fi
cd "$REPO"
git config user.name "trading-backup (kaitsu-vm)"
git config user.email "forextradingsk1@users.noreply.github.com"
git fetch -q --depth 1 origin main
git reset -q --hard origin/main
mkdir -p "$KANSIO"
TIED="$KANSIO/secrets_$(date -u +%F).tar.gz.age"
cp "$W/bundle.tar.gz.age" "$TIED"

ls -1 "$KANSIO"/secrets_*.tar.gz.age | sort | head -n -"$SAILYTA_PAIVIA" | while read -r f; do
  case "$f" in *-01.tar.gz.age) ;; *) git rm -q "$f" ;; esac
done

git add "$TIED"
git commit -q -m "salattu $(date -u +%F): ${#FILES[@]} files, ${#VOLS[@]} volumes, $((KOKO/1024)) kB (age)"
if ! git push -q origin HEAD:main; then        # offsite_github.sh may have pushed in between
  git pull -q --rebase origin main
  git push -q origin HEAD:main
fi
PAIKALLINEN=$(git rev-parse HEAD)
ETA=$(git ls-remote "$REPO_URL" refs/heads/main | cut -f1)
[ "$PAIKALLINEN" = "$ETA" ] || { alert "push not visible on GitHub (local $PAIKALLINEN, GitHub $ETA)"; exit 1; }
log "✅ encrypted off-site OK: $TIED · ${#FILES[@]} files · ${#VOLS[@]} volumes · $((KOKO/1024)) kB · GitHub ${ETA:0:7}"
