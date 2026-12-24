#!/usr/bin/env bash
# One app's gate (spec §29): its own environment, backend/.venv-<app>, holding only that
# app's packages, then mypy, test collection and the app's tests there; then the app's page,
# built through appGuard (no module or connector the app leaves out), and its App tests.
# make check runs it for nse, shares, bullion and a list; `make gate APP=bullion` runs one. A
# list of apps (`make gate APP=nse,shares`) has one environment with the packages of them all.
set -euo pipefail
usage="usage: scripts/app-gate.sh <nse|shares|bullion|a list of them: nse,shares>"
cd "$(dirname "$0")/../backend"
resolved="$(uv run --quiet python -m tradedisha.core.tools.app_name "${1:?$usage}")"
read -r app file <<<"$resolved" # nse,shares nse-shares
if [[ "$app" == full ]]; then
    echo "the full app needs no gate: make check tests it with every package. $usage" >&2
    exit 1
fi
IFS=, read -ra apps <<<"$app"

export UV_PROJECT_ENVIRONMENT=".venv-$file"
tests=(src/apps/apps.test.ts)
for a in "${apps[@]}"; do
    tests+=("src/apps/$a.test.tsx")
done
# The first app's packages exactly, then each other app's added to them. One sync naming several
# packages would also install the workspace root's dev group, which holds every app.
uv sync --package "tradedisha-app-${apps[0]}" --quiet
for a in "${apps[@]:1}"; do
    uv sync --package "tradedisha-app-$a" --inexact --quiet
done
uv run --no-sync python -m tradedisha.testsupport.gate "$app"

echo "-- frontend: the $app page's bundle (appGuard) and its App tests"
cd ../frontend
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
TRADEDISHA_APP="$app" npx vite build --outDir "$out" --logLevel warn
npx vitest run "${tests[@]}" --silent
