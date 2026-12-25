.PHONY: accept bench bench-attach bench-docker bench-fixture check gate backend build compact env-example frontend dev setup start test

# APP=nse, APP=shares or APP=bullion runs that app (TRADEDISHA_APP), APP=nse,shares both as one;
# unset, the .env's or the full app
APP ?=
APP_ENV = $(if $(APP),TRADEDISHA_APP='$(APP)' ,)

setup:          ## install backend and frontend dependencies and git hooks
	cd backend && uv sync
	cd frontend && npm install
	cd backend && uv run pre-commit install --config ../.pre-commit-config.yaml

test:           ## run the tests the changes since its last run need (spec §29); make check runs all
	cd backend && uv run python -m tradedisha.testsupport.affected
	cd frontend && npx vitest run --changed --passWithNoTests

check:          ## run every lint, type and test gate, the app gates included
	./scripts/check.sh

gate:           ## one app's gate in its own environment (APP=nse, shares, bullion or a list)
	./scripts/app-gate.sh '$(or $(APP),$(error APP=nse, APP=shares, APP=bullion or APP=nse,shares))'

backend:        ## run the API on http://127.0.0.1:8000 with reload
	cd backend && $(APP_ENV)uv run tradedisha

frontend:       ## run the Vite dev server on http://localhost:5173 (APP=… builds that app's page)
	cd frontend && $(APP_ENV)npm run dev

dev:            ## run both (backend in background; Ctrl-C stops the frontend)
	$(MAKE) backend & $(MAKE) frontend

build:          ## build an app's bundle in dist/<app>/ (wheels, page, config, run.sh)
	./scripts/build.sh '$(APP)'

start:          ## build the app's bundle and run it on http://127.0.0.1:8000, the repo as its home
	./scripts/build.sh --run '$(APP)'

accept:         ## accept today's disclaimer without the page (YES=1: without asking, for scripts)
	@cd backend && $(APP_ENV)uv run --quiet python -m tradedisha.core.tools.accept_disclaimer$(if $(YES), --yes)

compact:        ## give deleted ticks' space back to the disk (stop the app first)
	cd backend && uv run python -m tradedisha.core.tools.compact

# APPS="nse shares" limits the apps compared; ARGS passes more (--help lists them)
BENCH = cd backend && uv run python -m tradedisha.testsupport.bench
BENCH_APPS = $(if $(APPS),--apps $(APPS))

bench-fixture:  ## copy the recorded stretch the benchmark replays (once; reads live.sqlite)
	$(BENCH) fixture $(ARGS)

bench:          ## compare what the apps cost to run: CPU, memory, disk, latency (spec §13.6)
	$(BENCH) run $(BENCH_APPS) $(ARGS)

bench-attach:   ## measure the app already running on :8000 for ten minutes (reads only)
	$(BENCH) attach $(ARGS)

bench-docker:   ## find the smallest server each app runs on (Docker must be running)
	$(BENCH) docker $(BENCH_APPS) $(ARGS)

env-example:    ## write .env.example from the settings models (a test checks it is current)
	cd backend && uv run python -m tradedisha.core.tools.env_example full > ../.env.example
