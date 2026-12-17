#!/usr/bin/env bash
# One app's gate (spec §15): its own environment, backend/.venv-<app>, holding only that
# app's packages, then mypy, test collection and the app's tests there. make check runs it
# for nse and bullion; `make gate APP=bullion` runs one.
set -euo pipefail
app="${1:?usage: scripts/app-gate.sh <nse|bullion>}"
cd "$(dirname "$0")/../backend"
export UV_PROJECT_ENVIRONMENT=".venv-$app"
uv sync --package "tradedisha-app-$app" --quiet
uv run --no-sync --package "tradedisha-app-$app" python -m tradedisha.testsupport.gate "$app"
