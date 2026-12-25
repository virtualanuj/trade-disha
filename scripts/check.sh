#!/usr/bin/env bash
# Runs every quality gate, every test included (`make test` runs only those a change needs).
# A milestone is not done while this is red.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== backend: ruff check"
(cd backend && uv run ruff check .)
echo "== backend: ruff format --check"
(cd backend && uv run ruff format --check .)
echo "== backend: mypy"
(cd backend && uv run mypy)
echo "== backend: pytest"
(cd backend && uv run pytest -q -n auto --maxprocesses 8)
for app in nse shares bullion nse,shares; do
  echo "== backend: app gate $app"
  scripts/app-gate.sh "$app"
done

echo "== frontend: typecheck + lint + format + test"
(cd frontend && npm run check --silent)

echo
echo "All checks passed."
