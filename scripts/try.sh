#!/usr/bin/env bash
# Run the app from source in a throwaway home, to see a change working (make try): no bundle
# and no page build. The backend reloads on a change, the page is Vite's dev server.
#
#   scripts/try.sh                       the synthetic feed
#   DAY=2026-12-24 scripts/try.sh        replay that recorded day (one already moved to day files)
#   APP=nse SPEED=20 PORT=8011 PAGE=5174 the app, the replay's speed, the backend's port and
#                                        the page's
#
# A recorded day is cloned from the home that holds the recordings (TRADEDISHA_RECORDED_HOME,
# else ~/apps/tradedisha), which is only read. The home made here is removed at the end.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
from_home="${TRADEDISHA_RECORDED_HOME:-$HOME/apps/tradedisha}"
from_db="${RECORDED_DB:-$from_home/data/live.sqlite}"
port="${PORT:-8011}"
page="${PAGE:-5174}"
app="${APP:-${TRADEDISHA_APP:-full}}"
home="$(mktemp -d "${TMPDIR:-/tmp}/tradedisha-try.XXXXXX")"
backend=""
tidy() {
    if [[ -n "$backend" ]]; then
        pkill -TERM -P "$backend" 2>/dev/null || true
        kill "$backend" 2>/dev/null || true
    fi
    rm -rf "$home"
}
trap tidy EXIT
mkdir -p "$home/data"
cp -R "$root/config" "$home/config"

export TRADEDISHA_HOME="$home" TRADEDISHA_APP="$app" TRADEDISHA_BIND_PORT="$port" \
    TRADEDISHA_DB_PATH=data/try.sqlite TRADEDISHA_MOVE_MARKET_DATA=false \
    TRADEDISHA_BACKUP_KEEP_DAYS=0 TRADEDISHA_FRONTEND_URL="http://localhost:$page" \
    TRADEDISHA_CORS_ORIGINS="[\"http://localhost:$page\",\"http://127.0.0.1:$page\"]"

if [[ -n "${DAY:-}" ]]; then
    days="${from_db%.sqlite}.days"
    [[ -f "$days/ticks/$DAY.parquet" || -f "$days/bullion_ticks/$DAY.parquet" ]] ||
        { echo "no day file of $DAY under $days (today's is moved tomorrow)" >&2; exit 1; }
    for table in ticks bullion_ticks; do # shares' are many times the size: REPLAY_SHARES=1
        if [[ -f "$days/$table/$DAY.parquet" ]]; then
            mkdir -p "$home/data/try.days/$table"
            cp -c "$days/$table/$DAY.parquet" "$home/data/try.days/$table/"
        fi
    done
    if [[ "${REPLAY_SHARES:-}" == 1 && -f "$days/share_ticks/$DAY.parquet" ]]; then
        mkdir -p "$home/data/try.days/share_ticks"
        cp -c "$days/share_ticks/$DAY.parquet" "$home/data/try.days/share_ticks/"
        export TRADEDISHA_REPLAY_SHARES=true
    fi
    for f in "$(dirname "$from_db")"/*instruments-"$DAY".json.gz; do
        [[ -f "$f" ]] && cp -c "$f" "$home/data/"
    done
    # what the day's votes read beside its ticks: GIFT Nifty, FII and DII, the market's days
    (cd "$root/backend" && uv run --quiet python - "$from_db" "$home/data/try.sqlite" "$DAY" <<'PY'
import sys
from datetime import date
from pathlib import Path

from tradedisha.core.market.days import MarketDays
from tradedisha.core.store.db import connect, read_only
from tradedisha.nse.tools.score import copy_gift, copy_institutions

src, dst = read_only(Path(sys.argv[1])), connect(Path(sys.argv[2]))
day = date.fromisoformat(sys.argv[3])
copy_gift(src, dst, day)
copy_institutions(src, dst, day)
MarketDays(dst).save(MarketDays(src).read(), 0)
PY
    )
    export TRADEDISHA_FEED_PROVIDER=replay TRADEDISHA_REPLAY_DATE="$DAY" \
        TRADEDISHA_REPLAY_SPEED="${SPEED:-10}"
    [[ "$app" == full && -f "$home/data/try.days/bullion_ticks/$DAY.parquet" ]] &&
        export TRADEDISHA_REPLAY_BULLION=true
else
    export TRADEDISHA_FEED_PROVIDER=synthetic
fi

(cd "$root/backend" && exec uv run tradedisha) &
backend=$!
for _ in $(seq 60); do
    curl -sf "http://127.0.0.1:$port/api/up" >/dev/null && break
    kill -0 "$backend" 2>/dev/null || { echo "the backend did not start" >&2; exit 1; }
    sleep 1
done
curl -sf -X POST "http://127.0.0.1:$port/api/disclaimer/accept" \
    -H 'content-type: application/json' -d '{"accepted":true}' >/dev/null
echo "-- $app from source: http://localhost:$page (backend on $port, home $home)"
cd "$root/frontend" && npx vite --port "$page" --strictPort
