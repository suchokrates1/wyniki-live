#!/usr/bin/env python3
"""Create a backup archive of the live production database over SSH.

Logos and recordings hardly ever change and have their own standing copy (see
wyniki_media_sync.sh), so the archive holds the database only. prod_restore.py knows such an
archive by its name and leaves the other files in the volume alone.
"""
from __future__ import annotations

import argparse
import shlex
import subprocess
import sys


def run_ssh(host: str, command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["ssh", host, command], text=True, capture_output=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="minipc")
    parser.add_argument("--project-path", default="/home/suchokrates1/count/wyniki-v2")
    parser.add_argument("--container", default="wyniki-tenis-v2")
    parser.add_argument("--keep-days", type=int, default=30)
    parser.add_argument("--backup-root", default="/mnt/dysk1tb/wyniki-backups")
    parser.add_argument("--name", default="wyniki")
    args = parser.parse_args()

    remote_script = f"""
set -euo pipefail
backup_root={shlex.quote(args.backup_root)}
project_path={shlex.quote(args.project_path)}
container={shlex.quote(args.container)}
backup_name={shlex.quote(args.name)}
timestamp=$(date -u +%Y%m%dT%H%M%SZ)
if mkdir -p "$backup_root" 2>/dev/null; then
    resolved_root="$backup_root"
else
    resolved_root="$HOME/wyniki-backups"
    mkdir -p "$resolved_root"
fi
target_dir="$resolved_root/$backup_name"
archive="$target_dir/wyniki-db-$timestamp.tar.gz"
checksum="$archive.sha256"
metadata="$archive.json"
mkdir -p "$target_dir"
# The sqlite3 backup API gives a consistent copy while the app keeps writing.
in_container="/tmp/wyniki-backup-$timestamp.sqlite3"
work=$(mktemp -d)
trap 'rm -rf "$work"; docker exec "$container" rm -f "$in_container" || true' EXIT
docker exec "$container" python -c "
import sqlite3
source = sqlite3.connect('/data/wyniki.sqlite3')
target = sqlite3.connect('$in_container')
source.backup(target)
if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
    raise SystemExit('integrity_check failed')
target.close()
source.close()
"
docker cp -q "$container:$in_container" "$work/wyniki.sqlite3"
tar -C "$work" -czf "$archive" wyniki.sqlite3
sha256sum "$archive" > "$checksum"
git_revision=$(git -C "$project_path" rev-parse HEAD)
cat > "$metadata" <<EOF
{{
  "created_at": "$timestamp",
  "host": "{args.host}",
  "project_path": "$project_path",
  "contents": "database",
  "git_revision": "$git_revision",
  "archive": "$archive"
}}
EOF
# Only archives made by this script: older full archives (wyniki-data-*) are left alone.
find "$target_dir" -maxdepth 1 -type f -name 'wyniki-db-*' -mtime +{args.keep_days} -delete
printf '%s\n%s\n%s\n' "$archive" "$checksum" "$metadata"
"""

    result = run_ssh(args.host, f"bash -lc {shlex.quote(remote_script)}")
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        return result.returncode

    sys.stdout.write(result.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())