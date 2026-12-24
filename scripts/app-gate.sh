#!/usr/bin/env bash
# One app's gate (spec §29): its own environment, backend/.venv-<app>, holding only that
# app's packages, then mypy, test collection and the app's tests there; then the app's page,
# built through appGuard (no module or connector the app leaves out), and its App tests.
# make check runs it for nse and bullion; `make gate APP=bullion` runs one. A list of apps
# (`make gate APP=nse,bullion`) has one environment with the packages of them all.
set -euo pipefail
usage="usage: scripts/app-gate.sh <nse|bullion|a list of them: nse,bullion>"
cd "$(dirname "$0")/../backend"
resolved="$(uv run --quiet python -m tradedisha.core.tools.app_name "${1:?$usage}")"
read -r app file <<<"$resolved" # nse,bullion nse-bullion
if [[ "$app" == full ]]; then
    echo "the full app needs no gate: make check tests it with every package. $usage" >&2
    exit 1
fi
IFS=, read -ra apps <<<"$app"

export UV_PROJECT_ENVIRONMENT=".venv-$file"
packages=()
tests=(src/apps/apps.test.ts)
for a in "${apps[@]}"; do
    packages+=(--package "tradedisha-app-$a")
    tests+=("src/apps/$a.test.tsx")
done
uv sync "${packages[@]}" --quiet
uv run --no-sync python -m tradedisha.testsupport.gate "$app"

echo "-- frontend: the $app page's bundle (appGuard) and its App tests"
cd ../frontend
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
TRADEDISHA_APP="$app" npx vite build --outDir "$out" --logLevel warn
npx vitest run "${tests[@]}" --silent
