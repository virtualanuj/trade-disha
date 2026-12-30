#!/usr/bin/env bash
# Run the app from source in a throwaway home, to see a change working (make try): no bundle
# and no page build. The backend reloads on a change, the page is Vite's dev server.
#
#   scripts/try.sh                       the synthetic feed
#   DAY=2026-12-24 scripts/try.sh        replay that recorded day (one already moved to day files)
#   DAY=2026-12-28 FROM=11:00            the morning flat out, then on at its speed
#   BOOKS=1                              with the trades, the bank, the signals and the parameters
#                                        of that home (no login); in a replay, as they were
#                                        before its day (from the daily backups)
#   LIVE=1                               beside the live app, on its prices: a replay of today
#                                        that goes on as that app records it, with the books
#                                        as they were before today. Its files are only read.
#   APP=nse SPEED=20 PORT=8011 PAGE=5174 the app (or a list run as one: APP=nse,bullion), the
#                                        replay's speed, the backend's port and the page's
#
# A recorded day is cloned from the home that holds the recordings (TRADEDISHA_RECORDED_HOME,
# else ~/apps/tradedisha), which is only read. The home made here is removed at the end.
#
# The shares are played too, in a replay and with LIVE; REPLAY_SHARES=0 leaves them out, and the
# Equity tab with them. MCX's hours are that home's, unless given here.
#
# A change to the Python code starts the backend again. A replay then plays its day again from
# the data it began with: what the run before worked out would be there twice.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
from_home="${TRADEDISHA_RECORDED_HOME:-$HOME/apps/tradedisha}"
from_db="${RECORDED_DB:-$from_home/data/live.sqlite}"
port="${PORT:-8011}"
page="${PAGE:-5174}"
# the app's name, a list in its one order, and its name in files: nse,bullion nse-bullion
resolved="$(cd "$root/backend" && uv run --quiet python -m tradedisha.core.tools.app_name \
    "${APP:-${TRADEDISHA_APP:-full}}")"
read -r app file <<<"$resolved"
bullion=0 # whether the app has it, and so plays the recorded MCX ticks
[[ "$app" == full || ",$app," == *,bullion,* ]] && bullion=1
shares="${REPLAY_SHARES:-1}" # most of a day's ticks: 0 leaves them out, for a quicker start
if [[ "${LIVE:-}" == 1 ]]; then
    [[ -z "${DAY:-}${FROM:-}${SPEED:-}" ]] ||
        { echo "LIVE is today as it goes on: without DAY, FROM or SPEED" >&2; exit 1; }
    DAY="$(TZ=Asia/Kolkata date +%F)" BOOKS=1
    [[ -f "$from_db" ]] || { echo "no live database at $from_db" >&2; exit 1; }
    compgen -G "$(dirname "$from_db")/*instruments-$DAY.json.gz" >/dev/null ||
        { echo "the live app has no instrument file of $DAY yet: start it first" >&2; exit 1; }
fi
if [[ -n "${FROM:-}" ]]; then
    [[ -n "${DAY:-}" ]] || { echo "FROM is a replay's: give its DAY too" >&2; exit 1; }
    [[ "$FROM" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] ||
        { echo "FROM is a time, HH:MM: $FROM" >&2; exit 1; }
fi
home="$(mktemp -d "${TMPDIR:-/tmp}/tradedisha-try.XXXXXX")"
backend=""
tidy() {
    trap '' INT TERM # a second Ctrl-C would leave the backend running
    if [[ -n "$backend" ]]; then
        pkill -TERM -P "$backend" 2>/dev/null || kill "$backend" 2>/dev/null || true
        wait "$backend" 2>/dev/null || true # it writes to its home until it has stopped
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

if [[ "${BOOKS:-}" == 1 ]]; then
    (cd "$root/backend" && uv run --quiet python -m tradedisha.core.tools.copy_books \
        "$from_db" "$home/data/try.sqlite" ${DAY:+--before "$DAY"})
fi

run=(tradedisha)
if [[ -n "${DAY:-}" ]]; then
    days="${from_db%.sqlite}.days"
    [[ "${LIVE:-}" == 1 || -f "$days/ticks/$DAY.parquet" || -f "$days/bullion_ticks/$DAY.parquet" ]] ||
        { echo "no day file of $DAY under $days (today's is moved tomorrow)" >&2; exit 1; }
    for table in ticks bullion_ticks; do
        if [[ -f "$days/$table/$DAY.parquet" ]]; then
            mkdir -p "$home/data/try.days/$table"
            cp -c "$days/$table/$DAY.parquet" "$home/data/try.days/$table/"
        fi
    done
    if [[ "$shares" == 1 && -f "$days/share_ticks/$DAY.parquet" ]]; then
        mkdir -p "$home/data/try.days/share_ticks"
        cp -c "$days/share_ticks/$DAY.parquet" "$home/data/try.days/share_ticks/"
        export TRADEDISHA_REPLAY_SHARES=true
    fi
    if [[ "${LIVE:-}" == 1 ]]; then
        export TRADEDISHA_REPLAY_FOLLOW="$from_db"
        [[ "$bullion" == 1 ]] && export TRADEDISHA_REPLAY_BULLION=true
        [[ "$shares" == 1 ]] && export TRADEDISHA_REPLAY_SHARES=true
    fi
    for key in TRADEDISHA_MCX_OPEN TRADEDISHA_MCX_CLOSE; do # they change with the season, by hand
        for env in "$from_home/.env.$file" "$from_home/.env"; do
            [[ -z "${!key:-}" && -f "$env" ]] || continue
            value="$(sed -n "s/^$key=//p" "$env" | tail -1 | tr -d "\"' ")"
            [[ -n "$value" ]] && export "$key=$value"
        done
    done
    for f in "$(dirname "$from_db")"/*-"$DAY".json.gz; do # instruments, and the shares' margins
        [[ -f "$f" ]] && cp -c "$f" "$home/data/"
    done
    # what the day's votes read beside its ticks: GIFT Nifty, FII and DII, the market's days; and
    # the past expiries' chains, which the page shows
    (cd "$root/backend" && uv run --quiet python - "$from_db" "$home/data/try.sqlite" "$DAY" <<'PY'
import sys
from datetime import date
from pathlib import Path

from tradedisha.core.market.days import MarketDays
from tradedisha.core.store.db import connect, read_only
from tradedisha.nse.tools.score import copy_gift, copy_institutions, copy_past_chains

src, dst = read_only(Path(sys.argv[1])), connect(Path(sys.argv[2]))
day = date.fromisoformat(sys.argv[3])
copy_gift(src, dst, day)
copy_institutions(src, dst, day)
copy_past_chains(src, dst, day)
MarketDays(dst).save(MarketDays(src).read(), 0)
PY
    )
    export TRADEDISHA_FEED_PROVIDER=replay TRADEDISHA_REPLAY_DATE="$DAY" \
        TRADEDISHA_REPLAY_SPEED="${SPEED:-10}"
    [[ -n "${FROM:-}" ]] && export TRADEDISHA_REPLAY_FROM="$FROM"
    [[ "$bullion" == 1 && -f "$home/data/try.days/bullion_ticks/$DAY.parquet" ]] &&
        export TRADEDISHA_REPLAY_BULLION=true
    (cd "$root/backend" &&
        uv run --quiet python -m tradedisha.core.tools.accept_disclaimer --yes >/dev/null)
    mv "$home/data" "$home/begin"
    cat >"$home/start.sh" <<'SH'
cd "$TRADEDISHA_HOME" && rm -rf data && cp -cR begin data && cd "$OLDPWD" && exec tradedisha
SH
    export TRADEDISHA_RELOAD=false # watchfiles starts it again, through start.sh
    run=(watchfiles --filter python "bash '$home/start.sh'" packages apps)
else
    export TRADEDISHA_FEED_PROVIDER=synthetic
fi

(cd "$root/backend" && exec uv run "${run[@]}") &
backend=$!
for _ in $(seq 60); do
    curl -sf "http://127.0.0.1:$port/api/up" >/dev/null && break
    kill -0 "$backend" 2>/dev/null || { echo "the backend did not start" >&2; exit 1; }
    sleep 1
done
curl -sf -X POST "http://127.0.0.1:$port/api/disclaimer/accept" \
    -H 'content-type: application/json' -d '{"accepted":true}' >/dev/null
[[ -n "${FROM:-}" ]] && echo "-- $DAY is played flat out to $FROM, then at ${SPEED:-10}x"
[[ "${LIVE:-}" == 1 ]] && echo "-- today is caught up flat out, then goes on with the live app's prices"
echo "-- $app from source: http://localhost:$page (backend on $port, home $home)"
cd "$root/frontend" && npx vite --port "$page" --strictPort
