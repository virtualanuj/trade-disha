#!/usr/bin/env bash
# One-off: move the live app's state out of the repository into its own home (docs/deploy.md,
# Part 5), for a repository that has been the live app's home. Stop the app first.
#
#   deploy/mac/move-home.sh [DATABASE]     the live database's name in data/ (live.sqlite)
#
# Moved: .env, the database's two files and its day files, backups, logs, the instrument and
# margin files. Copied: config/. Left: everything else in data/ (research, benchmarks). The
# repository gets a development .env (the synthetic feed, data/dev.sqlite, port 8001) and keeps a copy of
# the books as they were in data/before-move/. Then: deploy/mac/live.sh release, and install.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
home="${TRADEDISHA_HOME:-$HOME/apps/tradedisha}"
db="${1:-live.sqlite}"
name="${db%.sqlite}"
port="$(sed -n 's/^TRADEDISHA_BIND_PORT=[[:space:]]*//p' "$repo/.env" 2>/dev/null | tail -1)"
cd "$repo"
[[ -f "data/$db" ]] || { echo "no data/$db here" >&2; exit 1; }
[[ ! -e "$home/data/$db" ]] || { echo "$home/data/$db is already there" >&2; exit 1; }
if curl -sf --max-time 3 "http://127.0.0.1:${port:-8000}/api/up" >/dev/null; then
    echo "an app answers on port ${port:-8000}: stop it first" >&2
    exit 1
fi
if ls "data/$db-wal" "data/$name.recorded.sqlite-wal" >/dev/null 2>&1; then
    echo "data/$db has a -wal file: the app did not close it. Start and stop the app once" >&2
    exit 1
fi

mkdir -p "$home/data" data/before-move
cp -c "data/$db" "data/before-move/$db"
for f in "data/$db" "data/$name.recorded.sqlite" "data/$name.days" data/backups data/logs \
    data/*instruments-*.json.gz data/*-margins-*.json.gz; do
    [[ -e "$f" ]] && mv "$f" "$home/data/"
done
mv .env "$home/.env"
chmod 600 "$home/.env"
cp -R config "$home/config"
printf '%s\n' "# Development only: the live app's settings are in its own home (docs/deploy.md)." \
    'TRADEDISHA_FEED_PROVIDER=synthetic' 'TRADEDISHA_DB_PATH=data/dev.sqlite' \
    '# beside the live app, which has port 8000' 'TRADEDISHA_BIND_PORT=8001' >.env
echo "moved to $home. Next: deploy/mac/live.sh release, then deploy/mac/live.sh install"
