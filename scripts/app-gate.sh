#!/usr/bin/env bash
# One app's gate (spec §29): its own environment, backend/.venv-<app>, holding only that
# app's packages, then mypy, test collection and the app's tests there; then the app's page,
# built through flavourGuard (no module or connector the app leaves out), and its App tests.
# make check runs it for nse and bullion; `make gate APP=bullion` runs one.
set -euo pipefail
app="${1:?usage: scripts/app-gate.sh <nse|bullion>}"
cd "$(dirname "$0")/../backend"
export UV_PROJECT_ENVIRONMENT=".venv-$app"
uv sync --package "tradedisha-app-$app" --quiet
uv run --no-sync --package "tradedisha-app-$app" python -m tradedisha.testsupport.gate "$app"

echo "-- frontend: the $app page's bundle (flavourGuard) and its App tests"
cd ../frontend
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
TRADEDISHA_APP="$app" npx vite build --outDir "$out" --logLevel warn
npx vitest run "src/apps/$app.test.tsx" --silent
