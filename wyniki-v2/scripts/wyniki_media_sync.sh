#!/usr/bin/env bash
# One standing copy of the wyniki files that hardly ever change (logos, name recordings,
# lector audio) instead of the same archive every night. Called by backup.sh.
# Source: ~/backup/snapshots, refreshed by wyniki-db-snapshot.sh at 02:55.
# NAS and 1 TB disk: only new or changed files are copied, nothing is deleted there, and
# a file that is about to be replaced stays next to the new one as <name>.prev-<date>.
# Google Drive: one encrypted archive (without lector-chunks), sent only when files changed.
set -uo pipefail
source "${CONFIG_FILE_MEDIA:-$HOME/backup/backup.conf}"
SNAP="$HOME/backup/snapshots"
STATE="$HOME/backup/wyniki-media.sent"
RECIPIENT="$HOME/backup/backup-recipient.age.pub"
DISK=/mnt/dysk1tb
FAILED=0
SYNC=(rsync -a --backup --suffix=".prev-$(date +%Y%m%d)" --stats)
NAS_SSH=(-o ConnectTimeout=10 -o BatchMode=yes)
[[ -n "${NAS_SSH_KEY:-}" && -f "$NAS_SSH_KEY" ]] && NAS_SSH=(-i "$NAS_SSH_KEY" "${NAS_SSH[@]}")
NAS_TARGET="$(dirname "$NAS_BACKUP_DIR")/wyniki-media"

sent() { awk -F': ' '/files transferred/ {print $2}'; }
if [[ -z "$(ls -A "$SNAP/wyniki-media/name-audio" 2>/dev/null)" ]]; then
  echo "source is missing or empty: $SNAP/wyniki-media"; exit 1
fi

if mountpoint -q "$DISK"; then
  mkdir -p "$DISK/backups/wyniki-media"
  if out=$("${SYNC[@]}" "$SNAP/wyniki-media" "$SNAP/wyniki-lector-chunks" "$DISK/backups/wyniki-media/"); then
    echo "disk ok, new files: $(sent <<<"$out")"
  else echo "disk FAILED"; FAILED=1; fi
else echo "disk not mounted, skipped"; fi

if ssh -n "${NAS_SSH[@]}" "$NAS_HOST" "mkdir -p '$NAS_TARGET'" 2>/dev/null; then
  if out=$("${SYNC[@]}" -z -e "ssh ${NAS_SSH[*]}" "$SNAP/wyniki-media" "$SNAP/wyniki-lector-chunks" "$NAS_HOST:$NAS_TARGET/"); then
    echo "NAS ok, new files: $(sent <<<"$out")"
  else echo "NAS FAILED"; FAILED=1; fi
else echo "NAS not reachable, skipped"; fi

now=$(cd "$SNAP/wyniki-media" && find . -type f -exec sha256sum {} + | sort -k2 | sha256sum | cut -d' ' -f1)
if [[ "$now" == "$(cat "$STATE" 2>/dev/null)" ]]; then
  echo "gdrive ok, nothing changed"
else
  tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
  if tar -czf - -C "$SNAP" wyniki-media | age -R "$RECIPIENT" -o "$tmp/wyniki-media.tar.gz.age" \
    && rclone copy "$tmp/wyniki-media.tar.gz.age" "$(dirname "$GDRIVE_REMOTE")/wyniki-media/"; then
    echo "$now" > "$STATE"; echo "gdrive ok, sent a new archive"
  else echo "gdrive FAILED"; FAILED=1; fi
fi
exit $FAILED
