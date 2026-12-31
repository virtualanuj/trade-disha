#!/usr/bin/env bash
# The live app on this Mac (docs/deploy.md, Part 5): its home, its releases and its services.
#
#   live.sh release [COMMIT] [APP]   build a commit of the working folder (HEAD), pushed or
#                                    not, as a new release and switch to it
#   live.sh app APP                  switch the app (full, nse, shares, bullion, nse,shares) at
#                                    the commit that runs, building its bundle if it is not there
#   live.sh rollback [RELEASE]       back to the release that ran before, or a named one
#   live.sh rollback --restore       back past a change to the database: the data kept from before
#                                    it, and the release it belongs to. What was done since is lost
#   live.sh tick                     what the page asked for (an upgrade to the source's main, a
#                                    rollback), then look at the source and write updates.json
#   live.sh list | status | logs | start | stop | restart
#   live.sh install | uninstall      the two launchd agents: the app, and the updater (tick)
#
# The home is TRADEDISHA_HOME, else ~/apps/tradedisha: .env, config/, data/ (the machine's state),
# releases/<time>-<commit>/<app>/ (a bundle of scripts/build.sh each), current -> the one that
# runs, build/ (a clone of the source, GitHub's, that the releases are built in, so uncommitted
# work never goes live), before/<time>/ (the data as a switch found it, put back when the release
# does not start), updates.json and requests/ (what the app reads and writes, spec §2.6).
# YES=1 answers the questions (a restart while a market is open).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
home="${TRADEDISHA_HOME:-$HOME/apps/tradedisha}"
label="${TRADEDISHA_SERVICE:-com.tradedisha.live}"
agents="$HOME/Library/LaunchAgents"
plist="$agents/$label.plist"
updater="$agents/$label.updates.plist"
keep="${KEEP:-6}"
stale_s=600 # a request older than this is not acted on (a Mac that slept)
mkdir -p "$home/releases" "$home/data/logs" "$home/requests"
home="$(cd "$home" && pwd)"
# the working folder, when this is its copy of the script (a release's own copy has none)
work="${TRADEDISHA_WORK:-}"
if [[ -z "$work" && -e "$here/../../.git" ]]; then work="$(cd "$here/../.." && pwd)"; fi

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
told() { python3 "$here/updates.py" "$@"; }

current() { [[ -L "$home/current" ]] && readlink "$home/current" || true; } # releases/<id>/<file>
release_of() { echo "$1" | cut -d/ -f2; }
app_of() { sed -n 's/^app: //p' "$home/$1/MANIFEST"; }
schema() { # each package's schema version, as the database has them
    [[ -f "$db" ]] || return 0
    sqlite3 -readonly "$db" "SELECT group_concat(module || ':' || version, ',') FROM
        (SELECT module, version FROM schema_versions ORDER BY module)" 2>/dev/null || true
}

locked=""
building="" # the name of a release not yet whole: a build that fails leaves nothing behind
tidy() {
    [[ -z "$building" ]] || rm -rf "${home:?}/releases/${building:?}"
    [[ -z "$locked" ]] || rm -rf "${home:?}/.lock"
}
trap tidy EXIT
lock() { # one build or switch at a time, the terminal's and the page's alike
    [[ -n "$locked" || -n "${TRADEDISHA_LOCKED:-}" ]] && return 0 # held by the tick that called
    if ! mkdir "$home/.lock" 2>/dev/null; then
        local pid
        pid="$(cat "$home/.lock/pid" 2>/dev/null || true)"
        if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
            return 1
        fi
        rm -rf "$home/.lock" && mkdir "$home/.lock" # its holder is gone
    fi
    echo $$ >"$home/.lock/pid"
    locked=1
}
must_lock() { lock || die "another release or switch is under way (process $(cat "$home/.lock/pid"))"; }

# -- the process: launchd's when the service is installed, else one started here ----------
service() { launchctl print "gui/$UID/$label" >/dev/null 2>&1; }
by_hand() { [[ -f "$home/live.pid" ]] && kill -0 "$(cat "$home/live.pid")" 2>/dev/null; }
family() { # a process and every one it started
    local child
    echo "$1"
    for child in $(pgrep -P "$1" 2>/dev/null || true); do family "$child"; done
}
any_alive() {
    local pid
    for pid in "$@"; do kill -0 "$pid" 2>/dev/null && return 0; done
    return 1
}
stop() {
    local pid="" all=""
    if service; then
        pid="$(launchctl print "gui/$UID/$label" | sed -n 's/^[[:space:]]*pid = //p' | head -1 || true)"
        [[ -z "$pid" ]] || all="$(family "$pid")"
        launchctl bootout "gui/$UID/$label" 2>/dev/null || true
    elif by_hand; then
        pid="$(cat "$home/live.pid")"
        all="$(family "$pid")"
        pkill -TERM -P "$pid" 2>/dev/null || true
        kill "$pid" 2>/dev/null || true
    fi
    # gone means the service too: launchd keeps it a moment after the port closes, and a start
    # in that moment would take it for running and start nothing. And every process: one that
    # never answered may still have the database open
    for _ in $(seq "${STOP_WAIT:-30}"); do
        # shellcheck disable=SC2086 # a list of process ids
        up >/dev/null || service || any_alive $all || { rm -f "$home/live.pid"; return 0; }
        sleep 1
    done
    die "the app on port $port did not stop"
}
start() {
    [[ -L "$home/current" ]] || die "no release yet: live.sh release"
    if [[ -f "$plist" ]]; then
        service && return 0
        for _ in $(seq 10); do # launchd may refuse a service it has only just let go of
            launchctl bootstrap "gui/$UID" "$plist" 2>/dev/null && return 0
            sleep 1
        done
        launchctl bootstrap "gui/$UID" "$plist" || die "launchd did not take the service"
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
    [[ -t 0 ]] || die "open now: $open. A restart loses about 20 seconds of ticks; YES=1 to go on"
    read -r -p "Open now: $open. A restart loses about 20 seconds of their ticks. Go on? [y/N] " a
    [[ "$a" == y || "$a" == Y ]] || die "left as it is"
}

# -- the data: the books, the recorded file and the day files, which a release may change --
data_files() { # their names in the database's folder: four files, and the folder of day files
    local name stem end
    name="$(basename "$db")"
    stem="${name%.*}"
    end="${name##*.}"
    echo "$name $name-wal $stem.recorded.$end $stem.recorded.$end-wal $stem.days"
}
aside="" # the folder this switch put the data in, as it found it
set_aside() { # the data as it is, into before/<time>/ (clones: at once, and no space until it changes)
    local of="$1" from f
    from="$(dirname "$db")"
    aside="$home/before/$(date +%Y%m%d-%H%M%S)"
    mkdir -p "$aside.part" || return 1
    for f in $(data_files); do
        [[ ! -e "$from/$f" ]] || cp -cR "$from/$f" "$aside.part/$f" || return 1
    done
    echo "release: $of" >"$aside.part/RELEASE" || return 1
    mv "$aside.part" "$aside"
}
put_back() { # the data set aside in a folder, which keeps it: what was not there then goes
    local from="$1" to f
    to="$(dirname "$db")"
    for f in $(data_files); do # all of it beside its place first, so a full disk changes nothing
        rm -rf "${to:?}/${f:?}.back" || return 1
        [[ ! -e "$from/$f" ]] || cp -cR "$from/$f" "$to/$f.back" || return 1
    done
    for f in $(data_files); do
        rm -rf "${to:?}/${f:?}" "${to:?}/${f:?}-shm" || return 1
        [[ ! -e "$to/$f.back" ]] || mv "$to/$f.back" "$to/$f" || return 1
    done
}
kept() { # the data kept from before a change to the database: at most one folder
    local d
    for d in "$home/before"/*/; do
        [[ -f "$d/RELEASE" && "$d" != *.part/ ]] && { echo "${d%/}"; return 0; }
    done
    return 1
}
kept_of() { sed -n 's/^release: //p' "$1/RELEASE"; }
kept_at() { # DD/MM/YYYY HH:MM
    basename "$1" | sed 's/^\(....\)\(..\)\(..\)-\(..\)\(..\).*/\3\/\2\/\1 \4:\5/'
}

go_back() { # a release that did not start: the one before again, on the data as it was
    local to="$1" from="$2" where="" id
    id="$(release_of "$to")"
    echo "$to did not come up" >&2
    [[ -z "$aside" ]] || where=" The data as it was before is in $aside"
    (stop) || die "the new release neither started nor stopped, and nothing was put back.$where"
    [[ -z "$aside" ]] || put_back "$aside" || die "nothing runs: the data could not be put back.$where"
    # a release that never ran is no release: not listed, not kept, not gone back to
    grep -q '^switched: ' "$home/releases/$id/RELEASE" 2>/dev/null ||
        rm -rf "${home:?}/releases/${id:?}"
    if [[ -n "$from" ]]; then
        ln -sfn "$from" "$home/current"
        if (start) && came_up; then
            [[ -z "$aside" ]] || rm -rf "${aside:?}"
            die "the new release did not start; the one before runs again, on its database as it was"
        fi
    fi
    die "nothing runs. See $home/data/logs/console.log.$where"
}

switch() { # to the bundle releases/<id>/<file>, on the data as it is or (a second argument) on the
    # data kept in that folder; and back, with the data as it was, if it does not start
    local to="$1" data="${2:-}" from before after d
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
    if [[ -f "$db" ]]; then # after the stop: nothing is recorded or traded between the two
        say "setting the data aside"
        if ! set_aside "$from"; then
            rm -rf "${aside:?}.part"
            [[ -z "$from" ]] || { (start) && came_up; } || die "no switch, and $from did not come up again"
            die "the data could not be set aside, so no switch: the release before still runs"
        fi
    fi
    if [[ -n "$data" ]]; then put_back "$data" || go_back "$to" "$from"; fi
    ln -sfn "$to" "$home/current"
    { (start) && came_up; } || go_back "$to" "$from"
    after="$(schema)"
    {
        echo "switched: $(date -u +%Y-%m-%dT%H:%M:%SZ) to $to"
        echo "previous: $from"
        echo "schema-before: $before"
        echo "schema-after: $after"
    } >>"$home/releases/$(release_of "$to")/RELEASE"
    if [[ -n "$aside" && -z "$data" && "$before" == "$after" ]]; then
        rm -rf "${aside:?}" # the release before opens the database as it now is
    elif [[ -n "$aside" ]]; then
        for d in "$home/before"/*; do [[ "$d" == "$aside" ]] || rm -rf "${d:?}"; done
        say "the data as it was before is kept until the next release"
    fi
    say "running $to ($(app_of "$to"), port $port)"
}

# -- the source: a clone of GitHub's, in which each release is built ----------------------
git_quiet() { GIT_TERMINAL_PROMPT=0 git "$@"; }
clone() {
    if [[ -f "$home/build/.git" ]]; then # the worktree of the working folder it once was
        [[ -n "$work" ]] && git -C "$work" worktree remove --force "$home/build" 2>/dev/null
        rm -rf "$home/build"
        [[ -n "$work" ]] && git -C "$work" worktree prune
    fi
    [[ -d "$home/build/.git" ]] && return 0
    local url="${TRADEDISHA_ORIGIN:-}"
    [[ -z "$url" && -n "$work" ]] && url="$(git -C "$work" remote get-url origin)"
    [[ -n "$url" ]] || die "no source to clone: TRADEDISHA_ORIGIN=<its address>"
    say "cloning the source (once)"
    # the working folder's objects are borrowed for speed, then made the clone's own
    git_quiet clone --quiet ${work:+--reference-if-able "$work" --dissociate} "$url" "$home/build"
}
from_work() { # the working folder's commits, pushed or not, into the clone
    [[ -n "$work" ]] || die "releasing a commit by hand is done from the working folder"
    git_quiet -C "$home/build" fetch --quiet "$work" '+refs/heads/*:refs/remotes/work/*'
}
build() { # the commit's bundle of an app into releases/<id>/
    local commit="$1" id="$2" app="$3" stamp
    git -C "$home/build" checkout --quiet --detach "$commit"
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

wrapper() { # ~/apps/tradedisha/live: the running release's own copy of this script, which no
    # checkout or build replaces while it runs; the agents and the page's requests go through it
    cat >"$home/live" <<'WRAP'
#!/usr/bin/env bash
home="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
script="$home/releases/$(readlink "$home/current" | cut -d/ -f2)/deploy/live.sh"
[[ -x "$script" ]] || script="$(ls -1d "$home"/releases/*/deploy/live.sh 2>/dev/null | sort | tail -1)"
[[ -x "$script" ]] || { echo "no release holds its script" >&2; exit 1; }
TRADEDISHA_HOME="$home" exec "$script" "$@"
WRAP
    chmod +x "$home/live"
}

release() { # a commit the clone has, as a new release of an app, and switch to it
    local commit="$1" app="$2" id file
    may_restart # asked before the minutes of building, not after
    id="$(date +%Y%m%d-%H%M%S)-$(git -C "$home/build" rev-parse --short "$commit")"
    building="$id"
    build "$commit" "$id" "$app"
    app="$(canonical "$app")"
    file="$(bundle_of "$id" "$app")"
    say "its libraries"
    (cd "$home/releases/$id/$file" && unset VIRTUAL_ENV UV_PROJECT_ENVIRONMENT && uv sync --quiet)
    echo "commit: $(git -C "$home/build" rev-parse "$commit")" >"$home/releases/$id/RELEASE"
    cp -R "$home/build/deploy/mac" "$home/releases/$id/deploy"
    building=""
    YES=1 switch "releases/$id/$file"
    [[ -d "$aside" ]] || rm -rf "${home:?}/before" # an earlier change's: this release is past it
    wrapper
    prune
}
running_app() { local cur; cur="$(current)"; [[ -n "$cur" ]] && app_of "$cur" || echo full; }

ran_as() { # the bundle a release last ran, releases/<id>/<file>: its app need not be today's
    sed -n 's/^switched: .* to //p' "$home/releases/$1/RELEASE" 2>/dev/null | tail -1 || true
}
rollback() { # to releases/<id>/<file>, unless the database was upgraded since it ran
    local to="$1" now was data
    [[ -n "$to" && -d "$home/$to" ]] || die "no earlier release to go back to (live.sh list)"
    now="$(schema)"
    was="$(sed -n 's/^schema-after: //p' "$home/releases/$(release_of "$to")/RELEASE" 2>/dev/null | tail -1)"
    if [[ -n "$was" && "$was" != "$now" ]]; then
        if data="$(kept)" && [[ "$(kept_of "$data")" == "$to" ]]; then
            die "the database was upgraded since $to ran: an earlier build cannot open it. make rollback RESTORE=1 goes back with the data of $(kept_at "$data")"
        fi
        die "the database was upgraded since $to ran: an earlier build cannot open it"
    fi
    switch "$to"
}
restore() { # the data kept from before a change to the database, and the release it belongs to
    local data to a=""
    data="$(kept)" || die "no data is kept from before a change to the database"
    to="$(kept_of "$data")"
    [[ -x "$home/$to/run.sh" ]] || die "the release that data belongs to is gone: $to"
    # YES=1 does not answer this one: it is for a restart while a market is open
    echo "Back to $to with its data of $(kept_at "$data")."
    echo "Every trade, setting and tick since then is lost. Go on? [y/N]"
    read -r a || true
    [[ "$a" == y || "$a" == Y ]] || die "left as it is"
    switch "$to" "$data"
}

check() { # what the app is told of its updates
    [[ -L "$home/current" && -d "$home/build/.git" ]] || return 0
    told check --home "$home" --build "$home/build" --db "$db" || true
}

asked() { # carry out requests/<kind>.json, left by the page: `upgrade` or `rollback`
    local kind="$1" file="$home/requests/$1.json" what at log="$home/data/logs/updates.log" why
    [[ -f "$file" ]] || return 0
    if ! read -r what at < <(told request "$file"); then
        rm -f "$file"
        return 0
    fi
    if (($(date +%s) - at / 1000 > stale_s)); then
        told mark --home "$home" --kind "$kind" --state failed \
            --message "it was asked for too long ago to act on now: ask again"
        rm -f "$file"
        return 0
    fi
    told mark --home "$home" --kind "$kind" --state running
    say "$kind to $what, asked from the page" >>"$log"
    # as a command of its own: inside an `if`, a step that fails would not stop the rest
    if YES=1 TRADEDISHA_LOCKED=1 "${BASH_SOURCE[0]}" "_$kind" "$what" >>"$log" 2>&1; then
        told clear --home "$home"
    else
        why="$(grep -v '^--' "$log" | grep -v '^[[:space:]]*$' | tail -1)"
        told mark --home "$home" --kind "$kind" --state failed --message "${why:-it failed}"
    fi
    rm -f "$file"
}

path_for_agents() { # where uv, node and git are, for a launchd job, which has no shell's PATH
    local dirs="" t d
    for t in uv npm git python3 sqlite3; do
        d="$(dirname "$(command -v "$t")")"
        [[ ":$dirs:" == *":$d:"* ]] || dirs="${dirs:+$dirs:}$d"
    done
    echo "$dirs:/usr/local/bin:/usr/bin:/bin"
}

case "${1:-}" in
release)
    [[ -n "$work" ]] || die "releasing a commit by hand is done from the working folder"
    commit="$(git -C "$work" rev-parse --verify --quiet "${2:-HEAD}^{commit}")" || die "no commit ${2:-HEAD}"
    git -C "$work" diff --quiet HEAD -- || say "uncommitted changes in $work are not part of a release"
    must_lock
    clone
    from_work
    release "$commit" "${3:-$(running_app)}"
    told clear --home "$home" # what the page last asked for is over
    check
    ;;
app)
    [[ -n "${2:-}" ]] || die "live.sh app APP"
    cur="$(current)"
    [[ -n "$cur" ]] || die "no release yet: live.sh release"
    must_lock
    clone
    id="$(release_of "$cur")"
    commit="$(sed -n 's/^commit: //p' "$home/releases/$id/RELEASE" 2>/dev/null | head -1)"
    [[ -n "$commit" ]] || commit="$(sed -n 's/^commit: //p' "$home/$cur/MANIFEST")"
    git -C "$home/build" cat-file -e "$commit^{commit}" 2>/dev/null || from_work
    app="$(canonical "$2")"
    if ! file="$(bundle_of "$id" "$app")"; then
        build "$commit" "$id" "$app"
        file="$(bundle_of "$id" "$app")"
        (cd "$home/releases/$id/$file" && unset VIRTUAL_ENV UV_PROJECT_ENVIRONMENT && uv sync --quiet)
    fi
    switch "releases/$id/$file"
    check
    ;;
rollback)
    cur="$(current)"
    [[ -n "$cur" ]] || die "nothing runs"
    must_lock
    if [[ "${2:-}" == --restore ]]; then
        [[ -z "${3:-}" ]] || die "--restore goes to the release its data belongs to: name none"
        restore
    elif [[ -n "${2:-}" ]]; then
        to="releases/$2/$(basename "$cur")" # the app that runs, where that release has it
        [[ -d "$home/$to" ]] || to="$(ran_as "$2")"
        rollback "$to"
    else
        rollback "$(sed -n 's/^previous: //p' "$home/releases/$(release_of "$cur")/RELEASE" 2>/dev/null | tail -1)"
    fi
    told clear --home "$home"
    check
    ;;
_upgrade) # the page's: to a commit of the source's main, forwards only
    what="$2"
    git_quiet -C "$home/build" fetch --quiet --tags origin main
    cur="$(sed -n 's/^commit: //p' "$home/releases/$(release_of "$(current)")/RELEASE" | head -1)"
    git -C "$home/build" merge-base --is-ancestor "$what" origin/main ||
        die "the source's main no longer holds that commit"
    git -C "$home/build" merge-base --is-ancestor "$cur" "$what" ||
        die "the app runs commits that commit does not have"
    release "$what" "$(running_app)"
    ;;
_rollback) rollback "$(ran_as "$2")" ;; # the page's: what ran before, its app too
tick)
    lock || exit 0 # a release is under way: the next tick looks again
    asked upgrade
    asked rollback
    check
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
    if data="$(kept)"; then echo "kept:    the data of $(kept_at "$data"), of $(kept_of "$data") (live.sh rollback --restore)"; fi
    echo "updater: $(launchctl print "gui/$UID/$label.updates" >/dev/null 2>&1 && echo "the service $label.updates" || echo "not installed: live.sh tick by hand")"
    ;;
logs) exec tail -n 40 -F "$home/data/logs/console.log" ;;
start) start && came_up && say "running on port $port" ;;
stop) may_restart && stop && say "stopped" ;;
restart) may_restart && stop && start && came_up && say "running on port $port" ;;
install)
    [[ -L "$home/current" ]] || die "no release yet: live.sh release"
    [[ -x "$home/live" ]] || wrapper
    path="$(path_for_agents)"
    fill() { sed "s|@LABEL@|$label|g; s|@HOME@|$home|g; s|@PATH@|$path|g" "$here/$1"; }
    mkdir -p "$agents"
    if [[ ! -f "$plist" ]] || ! service; then # the app's: a restart only where it is not yet one
        may_restart
        stop
        fill service.plist.template >"$plist"
        start
        came_up || die "the service did not come up. See $home/data/logs/console.log"
    fi
    launchctl bootout "gui/$UID/$label.updates" 2>/dev/null || true
    fill updates.plist.template >"$updater"
    launchctl bootstrap "gui/$UID" "$updater"
    say "$label runs $home/current, from login on and after a crash; $label.updates looks for updates"
    ;;
uninstall)
    may_restart
    launchctl bootout "gui/$UID/$label.updates" 2>/dev/null || true
    stop
    rm -f "$plist" "$updater"
    say "the services are gone; live.sh start runs the app by hand"
    ;;
*) sed -n '2,15p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' ; exit 1 ;;
esac
