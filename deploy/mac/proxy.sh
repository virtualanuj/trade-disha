#!/usr/bin/env bash
# The live app by a name of its own on the home network, over HTTPS (docs/deploy.md, Part 5).
#
#   proxy.sh install     Caddy in front of the app, as on a server, and the name announced
#   proxy.sh status      what runs, and whether the page answers by its name
#   proxy.sh uninstall   both gone; the app itself is not touched, nor started again
#
# SITE is the name (tradedisha.local; with a port, for a trial: trial.local:8443) and HTTP_PORT the
# port that sends http:// on (80). The home is TRADEDISHA_HOME, else ~/apps/tradedisha: proxy/ in it
# holds the configuration and Caddy's own certificate authority. Two launchd agents, <service>.proxy
# and <service>.name, apart from the app's, so a release never touches them.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
home="$(cd "${TRADEDISHA_HOME:-$HOME/apps/tradedisha}" && pwd)"
label="${TRADEDISHA_SERVICE:-com.tradedisha.live}"
agents="$HOME/Library/LaunchAgents"
own="$home/proxy"
log="$home/data/logs/proxy.log"
root="$own/data/caddy/pki/authorities/local/root.crt"
say() { echo "-- $*"; }
die() { echo "$*" >&2; exit 1; }

setting() { # a key of the home's .env, else the default given
    local v=""
    [[ -f "$home/.env" ]] && v="$(sed -n "s/^TRADEDISHA_$1=[[:space:]]*//p" "$home/.env" | tail -1 | tr -d "\"' ")"
    echo "${v:-$2}"
}
app_port="$(setting BIND_PORT 8000)"
closed() { # the app asks who is there: only then may others reach it
    [[ "$(curl -s -o /dev/null --max-time 3 -w '%{http_code}' "http://127.0.0.1:$app_port/api/health" || true)" == 401 ]]
}
service() { launchctl print "gui/$UID/$1" >/dev/null 2>&1; }
stop() {
    local s
    for s in "$label.name" "$label.proxy"; do
        service "$s" || continue
        launchctl bootout "gui/$UID/$s" 2>/dev/null || true
        for _ in $(seq 30); do service "$s" || break; sleep 1; done
        ! service "$s" || die "the service $s did not stop"
    done
}
start() { # launchd may refuse a service it has only just let go of
    for _ in $(seq 10); do
        launchctl bootstrap "gui/$UID" "$agents/$1.plist" 2>/dev/null && return 0
        sleep 1
    done
    launchctl bootstrap "gui/$UID" "$agents/$1.plist"
}
remove() {
    stop
    rm -f "${agents:?}/${label:?}.proxy.plist" "${agents:?}/${label:?}.name.plist"
}
in_use() { nc -z 127.0.0.1 "$1" >/dev/null 2>&1; }
answers() { # the page, through the proxy; a second argument finds it by its announced name
    local name="${1%%:*}" port="443"
    [[ "$1" != *:* ]] || port="${1##*:}"
    if [[ -n "${2:-}" ]]; then
        curl -sf -o /dev/null --max-time 6 --cacert "$root" "https://$1/api/up"
    else
        curl -sf -o /dev/null --max-time 6 --cacert "$root" --resolve "$name:$port:127.0.0.1" "https://$1/api/up"
    fi
}

case "${1:-}" in
install)
    site="${SITE:-tradedisha.local}"
    http_port="${HTTP_PORT:-80}"
    [[ "$site" =~ ^[a-z0-9-]+\.local(:[0-9]+)?$ ]] || die "not a name for the home network: $site (tradedisha.local)"
    [[ "$http_port" =~ ^[0-9]+$ ]] || die "not a port: $http_port"
    name="${site%%:*}" port=443
    [[ "$site" != *:* ]] || port="${site##*:}"
    caddy="$(command -v caddy)" || die "Caddy is not installed: brew install caddy"
    case "$(setting SIGN_IN false | tr '[:upper:]' '[:lower:]')" in
    true | 1 | yes | on) ;;
    *) die "the sign-in is off: anyone on the network could use the app. Add a user, then TRADEDISHA_SIGN_IN=true in $home/.env" ;;
    esac
    closed || die "the app on port $app_port does not ask for a sign-in, or does not run: start it again with TRADEDISHA_SIGN_IN=true"
    stop
    for p in "$port" "$http_port"; do
        ! in_use "$p" || die "port $p is in use by another program"
    done
    mkdir -p "$agents" "$own" "$(dirname "$log")"
    chmod 700 "$own" # its authority's key signs for any site, on a device that trusts it
    cp "$here/../proxy/Caddyfile" "$own/Caddyfile"
    cp "$here/announce.sh" "$own/announce.sh"
    fill() {
        sed "s|@LABEL@|$label|g; s|@HOME@|$home|g; s|@CADDY@|$caddy|g; s|@SITE@|$site|g; s|@NAME@|$name|g
            s|@PORT@|$port|g; s|@APP_PORT@|$app_port|g; s|@HTTP_PORT@|$http_port|g" "$here/$1"
    }
    fill proxy.plist.template >"$agents/$label.proxy.plist"
    fill announce.plist.template >"$agents/$label.name.plist"
    if ! { start "$label.proxy" && start "$label.name"; }; then
        remove
        die "launchd did not take the services: nothing is installed"
    fi
    up=""
    for _ in $(seq "${WAIT:-30}"); do answers "$site" && { up=1; break; }; sleep 1; done
    [[ -n "$up" ]] || { remove; die "the proxy did not answer, and was taken out again. See $log"; }
    say "https://$site is the app on port $app_port, for this Mac and the home network"
    echo "Each device is told once to trust its certificate, $root"
    echo "  this Mac:  security add-trusted-cert -r trustRoot -p ssl -k ~/Library/Keychains/login.keychain-db '$root'"
    echo "  an iPhone: AirDrop that file to it, install the profile in Settings, then switch it on in"
    echo "             Settings > General > About > Certificate Trust Settings"
    echo "Send no other file of $own to anyone."
    ;;
status)
    plist="$agents/$label.proxy.plist"
    [[ -f "$plist" ]] || { echo "not installed"; exit 0; }
    site="$(plutil -extract EnvironmentVariables.TRADEDISHA_SITE raw "$plist")"
    for s in "$label.proxy" "$label.name"; do
        echo "$s: $(service "$s" && echo runs || echo "not running")"
    done
    echo "https://$site: $(answers "$site" && echo answers || echo "no answer") on this Mac, $(answers "$site" by-name && echo found || echo "not found") by its name"
    closed || echo "WARNING: the app does not ask for a sign-in, or does not run. With the sign-in off, take the proxy out (make live-proxy-remove)"
    ;;
uninstall)
    remove
    say "the proxy and the name are gone; the app is at http://127.0.0.1:$app_port"
    [[ ! -d "$own" ]] || echo "The certificate authority is kept in $own for another time. To be rid of it, delete that folder and the certificate on each device."
    ;;
*) sed -n '2,12p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' ; exit 1 ;;
esac
