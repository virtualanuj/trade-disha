#!/usr/bin/env bash
# The live app on this Mac (docs/deploy.md, Part 5): its home, its releases and its service.
#
#   live.sh release [COMMIT] [APP]   build a commit (HEAD) as a new release and switch to it
#   live.sh app APP                  switch the app (full, nse, shares, bullion, nse,shares) at
#                                    the commit that runs, building its bundle if it is not there
#   live.sh rollback [RELEASE]       back to the release that ran before, or a named one
#   live.sh list | status | logs | start | stop | restart
#   live.sh install | uninstall      the launchd service that keeps it running
#
# The home is TRADEDISHA_HOME, else ~/apps/tradedisha: .env, config/, data/ (the machine's state),
# releases/<time>-<commit>/<app>/ (a bundle of scripts/build.sh each), current -> the one that
# runs, build/ (a git worktree the releases are built in, so uncommitted work never goes live).
# YES=1 answers the questions (a restart while a market is open).
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
home="${TRADEDISHA_HOME:-$HOME/apps/tradedisha}"
label="${TRADEDISHA_SERVICE:-com.tradedisha.live}"
plist="$HOME/Library/LaunchAgents/$label.plist"
keep="${KEEP:-5}"
mkdir -p "$home/releases" "$home/data/logs"
home="$(cd "$home" && pwd)"

setting() { # a key of the home's .env, else the default given
    local v=""
    [[ -f "$home/.env" ]] && v="$(sed -n "s/^TRADEDISHA_$1=[[:space:]]*//p" "$home/.env" | tail -1 | tr -d "\"' ")"
    echo "${v:-$2}"
}
port="$(setting BIND_PORT 8000)"
db="$home/$(setting DB_PATH data/tradedisha.sqlite)"
up() { curl -sf --max-time 3 "http://127.0.0.1:$port/api/up"; }
say() { echo "-- $*"; }
die() { echo "$*" >&2; exit 1; }

current() { [[ -L "$home/current" ]] && readlink "$home/current" || true; } # releases/<id>/<file>
release_of() { echo "$1" | cut -d/ -f2; }
app_of() { sed -n 's/^app: //p' "$home/$1/MANIFEST"; }
schema() { # each package's schema version, as the database has them
    [[ -f "$db" ]] || return 0
    sqlite3 -readonly "$db" "SELECT group_concat(module || ':' || version, ',') FROM
        (SELECT module, version FROM schema_versions ORDER BY module)" 2>/dev/null || true
}

# -- the process: launchd's when the service is installed, else one started here ----------
service() { launchctl print "gui/$UID/$label" >/dev/null 2>&1; }
by_hand() { [[ -f "$home/live.pid" ]] && kill -0 "$(cat "$home/live.pid")" 2>/dev/null; }
stop() {
    if service; then
        launchctl bootout "gui/$UID/$label" 2>/dev/null || true
    elif by_hand; then
        local pid
        pid="$(cat "$home/live.pid")"
        pkill -TERM -P "$pid" 2>/dev/null || true
        kill "$pid" 2>/dev/null || true
    fi
    rm -f "$home/live.pid"
    for _ in $(seq 30); do up >/dev/null || return 0; sleep 1; done
    die "the app on port $port did not stop"
}
start() {
    [[ -L "$home/current" ]] || die "no release yet: live.sh release"
    if [[ -f "$plist" ]]; then
        service || launchctl bootstrap "gui/$UID" "$plist"
    else
        # nothing of this script's left open in it, or a pipe this runs in would never end
        TRADEDISHA_HOME="$home" nohup "$home/current/run.sh" \
            >>"$home/data/logs/console.log" 2>&1 </dev/null &
        echo $! >"$home/live.pid"
    fi
}
came_up() {
    for _ in $(seq "${WAIT:-120}"); do up >/dev/null && return 0; sleep 1; done
    return 1
}

may_restart() { # the app says which markets are open: a restart loses their ticks meanwhile
    local open
    open="$(up | python3 -c 'import json,sys; print(", ".join(json.load(sys.stdin)["open_markets"]))' 2>/dev/null || true)"
    [[ -z "$open" || "${YES:-}" == 1 ]] && return 0
    [[ -t 0 ]] || die "open now: $open. A restart loses a few seconds of ticks; YES=1 to go on"
    read -r -p "Open now: $open. A restart loses a few seconds of their ticks. Go on? [y/N] " a
    [[ "$a" == y || "$a" == Y ]] || die "left as it is"
}

switch() { # to the bundle releases/<id>/<file>: back the books up, restart, and go back if it fails
    local to="$1" from before
    from="$(current)"
    [[ "$to" != "$from" ]] || { say "already running $to"; return 0; }
    [[ -x "$home/$to/run.sh" ]] || die "no bundle at $home/$to"
    may_restart
    before="$(schema)"
    if [[ -n "$from" && -f "$db" ]]; then
        say "backing the books up"
        (cd "$home/$from" && TRADEDISHA_HOME="$home" TRADEDISHA_APP="$(app_of "$from")" uv run --no-sync --quiet \
            python -m tradedisha.core.tools.backup) || die "no backup, so no switch"
    fi
    stop
    ln -sfn "$to" "$home/current"
    start
    if ! came_up; then
        echo "$to did not come up" >&2
        stop || true
        if [[ -n "$from" ]]; then
            ln -sfn "$from" "$home/current"
            start
            came_up && die "back on $from, which runs. See $home/data/logs/console.log"
        fi
        die "nothing runs. See $home/data/logs/console.log"
    fi
    {
        echo "switched: $(date -u +%Y-%m-%dT%H:%M:%SZ) to $to"
        echo "previous: $from"
        echo "schema-before: $before"
        echo "schema-after: $(schema)"
    } >>"$home/releases/$(release_of "$to")/RELEASE"
    say "running $to ($(app_of "$to"), port $port)"
}

build() { # the commit's bundle of an app into releases/<id>/; prints nothing but progress
    local commit="$1" id="$2" app="$3" stamp
    if [[ -d "$home/build/.git" || -f "$home/build/.git" ]]; then
        git -C "$home/build" checkout --quiet --detach "$commit"
    else
        git -C "$repo" worktree add --quiet --detach "$home/build" "$commit"
    fi
    stamp="$(cat "$home/build/backend/uv.lock" "$home/build/frontend/package-lock.json" | shasum | cut -c1-40)"
    if [[ "$(cat "$home/build/.libraries" 2>/dev/null)" != "$stamp" ]]; then
        say "libraries (only when they change)"
        (cd "$home/build/backend" && uv sync --quiet)
        (cd "$home/build/frontend" && npm ci --silent)
        echo "$stamp" >"$home/build/.libraries"
    fi
    say "building $app at $(git -C "$home/build" rev-parse --short HEAD)"
    TRADEDISHA_DIST="$home/releases/$id" "$home/build/scripts/build.sh" "$app" >/dev/null
}
bundle_of() { # the folder build.sh gave an app in a release: nse,shares is nse-shares
    local id="$1" app="$2" d
    for d in "$home/releases/$id"/*/; do
        [[ "$(sed -n 's/^app: //p' "$d/MANIFEST" 2>/dev/null)" == "$app" ]] && { basename "$d"; return 0; }
    done
    return 1
}
canonical() { (cd "$home/build/backend" && uv run --quiet python -m tradedisha.core.tools.app_name "$1" | cut -d' ' -f1); }

prune() { # the newest $keep releases, and always the one that runs and the one before it
    local cur prev n=0 id
    cur="$(release_of "$(current)")"
    prev="$(sed -n 's/^previous: releases\/\([^/]*\).*/\1/p' "$home/releases/$cur/RELEASE" 2>/dev/null | tail -1)"
    for id in $(ls -1 "$home/releases" | sort -r); do
        n=$((n + 1))
        if [[ $n -gt $keep && "$id" != "$cur" && "$id" != "$prev" ]]; then
            rm -rf "${home:?}/releases/$id"
            say "removed release $id"
        fi
    done
}

case "${1:-}" in
release)
    commit="$(git -C "$repo" rev-parse --verify --quiet "${2:-HEAD}^{commit}")" || die "no commit ${2:-HEAD}"
    git -C "$repo" diff --quiet HEAD -- || say "uncommitted changes in $repo are not part of a release"
    cur="$(current)"
    app="${3:-$([[ -n "$cur" ]] && app_of "$cur" || echo full)}"
    id="$(date +%Y%m%d-%H%M%S)-$(git -C "$repo" rev-parse --short "$commit")"
    build "$commit" "$id" "$app"
    app="$(canonical "$app")"
    file="$(bundle_of "$id" "$app")"
    say "its libraries"
    (cd "$home/releases/$id/$file" && unset VIRTUAL_ENV UV_PROJECT_ENVIRONMENT && uv sync --quiet)
    echo "commit: $commit" >"$home/releases/$id/RELEASE"
    switch "releases/$id/$file"
    prune
    ;;
app)
    [[ -n "${2:-}" ]] || die "live.sh app APP"
    cur="$(current)"
    [[ -n "$cur" ]] || die "no release yet: live.sh release"
    id="$(release_of "$cur")"
    commit="$(sed -n 's/^commit: //p' "$home/releases/$id/RELEASE" | head -1)"
    [[ -n "$commit" ]] || commit="$(sed -n 's/^commit: //p' "$home/$cur/MANIFEST")"
    if [[ ! -d "$home/build" ]]; then build "$commit" "$id" "$2"; fi
    app="$(canonical "$2")"
    if ! file="$(bundle_of "$id" "$app")"; then
        build "$commit" "$id" "$app"
        file="$(bundle_of "$id" "$app")"
        (cd "$home/releases/$id/$file" && unset VIRTUAL_ENV UV_PROJECT_ENVIRONMENT && uv sync --quiet)
    fi
    switch "releases/$id/$file"
    ;;
rollback)
    cur="$(current)"
    [[ -n "$cur" ]] || die "nothing runs"
    record="$home/releases/$(release_of "$cur")/RELEASE"
    if [[ -n "${2:-}" ]]; then
        to="releases/$2/$(basename "$cur")"
    else
        to="$(sed -n 's/^previous: //p' "$record" | tail -1)"
    fi
    [[ -n "$to" && -d "$home/$to" ]] || die "no earlier release to go back to (live.sh list)"
    now="$(schema)"
    was="$(sed -n 's/^schema-after: //p' "$home/releases/$(release_of "$to")/RELEASE" 2>/dev/null | tail -1)"
    if [[ -n "$was" && "$was" != "$now" ]]; then
        die "the database was upgraded since $to ran ($was, now $now): an earlier build cannot
open it. Fix it in a new release instead."
    fi
    switch "$to"
    ;;
list)
    cur="$(current)"
    for id in $(ls -1 "$home/releases" | sort -r); do
        for d in "$home/releases/$id"/*/; do
            [[ -f "$d/MANIFEST" ]] || continue
            mark="  "
            [[ "releases/$id/$(basename "$d")" == "$cur" ]] && mark="->"
            echo "$mark $id  $(sed -n 's/^app: //p' "$d/MANIFEST")  commit $(sed -n 's/^commit: //p' "$d/MANIFEST")"
        done
    done
    ;;
status)
    echo "home:    $home"
    echo "runs:    $(current) ($(service && echo "the service $label" || { by_hand && echo "started by hand"; } || echo "not running"))"
    echo "answers: $(up || echo "nothing on port $port")"
    echo "schema:  $(schema)"
    ;;
logs) exec tail -n 40 -F "$home/data/logs/console.log" ;;
start) start && came_up && say "running on port $port" ;;
stop) may_restart && stop && say "stopped" ;;
restart) may_restart && stop && start && came_up && say "running on port $port" ;;
install)
    [[ -L "$home/current" ]] || die "no release yet: live.sh release"
    uv_dir="$(dirname "$(command -v uv)")"
    may_restart
    stop
    mkdir -p "$(dirname "$plist")"
    sed "s|@LABEL@|$label|g; s|@HOME@|$home|g; s|@PATH@|$uv_dir:/usr/local/bin:/usr/bin:/bin|g" \
        "$repo/deploy/mac/service.plist.template" >"$plist"
    start
    came_up || die "the service did not come up. See $home/data/logs/console.log"
    say "$label runs $home/current, starts at login and after a crash"
    ;;
uninstall)
    may_restart
    stop
    rm -f "$plist"
    say "the service is gone; live.sh start runs the app by hand"
    ;;
*) sed -n '2,10p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' ; exit 1 ;;
esac
