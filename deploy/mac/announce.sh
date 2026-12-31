#!/usr/bin/env bash
# Tells the home network that a name is this Mac (docs/deploy.md, Part 5): announce.sh NAME PORT
#
# The Mac keeps its own name. The announcement holds the Mac's address, so it is made again when
# the address changes, and taken back while there is none.
set -uo pipefail

name="$1" port="$2"
every="${EVERY:-10}"
said="" # the address announced
pid=""

address() { # of the first way out that has one here: a VPN's comes first and has none
    local i ip
    for i in $(netstat -rn -f inet | awk '$1 == "default" {print $NF}'); do
        ip="$(ipconfig getifaddr "$i")" && [[ -n "$ip" ]] && { echo "$ip"; return; }
    done
}
hush() {
    [[ -z "$pid" ]] || { kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null; }
    pid="" said=""
}
trap 'hush; exit 0' INT TERM

while true; do
    now="$(address)"
    if [[ "$now" != "$said" ]] || { [[ -n "$pid" ]] && ! kill -0 "$pid" 2>/dev/null; }; then
        hush
        if [[ -n "$now" ]]; then
            dns-sd -P "${name%.local}" _https._tcp local "$port" "$name" "$now" >/dev/null &
            pid=$! said="$now"
            echo "-- $name is $now"
        fi
    fi
    sleep "$every" &
    wait $! # a signal ends the wait, and not a sleep
done
