.PHONY: live-check live-app live-install live-logs live-proxy live-proxy-remove live-proxy-status live-start live-status live-stop release releases rollback try accept backup bench bench-attach bench-docker bench-fixture check gate backend build compact env-example frontend dev move-market-data setup split start test user-add user-list user-new user-remove user-reset

# APP=nse, APP=shares or APP=bullion runs that app (TRADEDISHA_APP), APP=nse,shares both as one;
# unset, the .env's or the full app
APP ?=
APP_ENV = $(if $(APP),TRADEDISHA_APP='$(APP)' ,)

setup:          ## install backend and frontend dependencies and git hooks
	cd backend && uv sync
	cd frontend && npm install
	cd backend && uv run pre-commit install --config ../.pre-commit-config.yaml

test:           ## run the tests the changes since its last run need (spec §32); make check runs all
	cd backend && uv run python -m tradedisha.testsupport.affected
	cd frontend && npx vitest run --changed --passWithNoTests

check:          ## run every lint, type and test gate, the app gates included
	./scripts/check.sh

gate:           ## one app's gate in its own environment (APP=nse, shares, bullion or a list)
	./scripts/app-gate.sh '$(or $(APP),$(error APP=nse, APP=shares, APP=bullion or APP=nse,shares))'

backend:        ## run the API with reload, on the .env's TRADEDISHA_BIND_PORT (8000 without one)
	cd backend && $(APP_ENV)exec uv run tradedisha

frontend:       ## run the Vite dev server on http://localhost:5173 (APP=… builds that app's page)
	cd frontend && $(APP_ENV)npm run dev

dev:            ## run both (backend in background; it stops when the frontend does, or on Ctrl-C)
	@$(MAKE) backend & pid=$$!; trap 'kill $$pid 2>/dev/null' EXIT; $(MAKE) frontend

try:            ## uncommitted code from source in a throwaway home, page on :5174, no build: DAY=2026-12-24 replays that day
                ## (APP=, SPEED=; FROM=11:00 gets there flat out); without DAY the synthetic feed;
                ## BOOKS=1 with the live app's trades, bank and parameters; LIVE=1 beside the live
                ## app on its prices, read from its recording
	@$(APP_ENV)LIVE='$(LIVE)' DAY='$(DAY)' SPEED='$(SPEED)' FROM='$(FROM)' BOOKS='$(BOOKS)' ./scripts/try.sh

# The live app on this Mac (docs/deploy.md, Part 5): its home is LIVE_HOME, apart from the repository
LIVE_HOME ?= $(HOME)/apps/tradedisha
LIVE_SH = TRADEDISHA_HOME='$(LIVE_HOME)' YES='$(YES)' ./deploy/mac/live.sh
PROXY_SH = TRADEDISHA_HOME='$(LIVE_HOME)' ./deploy/mac/proxy.sh

release:        ## put a commit on the live app (COMMIT=, default HEAD; APP= to change the app too)
	@$(LIVE_SH) release '$(or $(COMMIT),HEAD)' $(if $(APP),'$(APP)')

live-app:       ## switch the live app to another app at the commit that runs (APP=nse, full, ...)
	@$(LIVE_SH) app '$(or $(APP),$(error APP=full, nse, shares, bullion or a list))'

rollback:       ## the live app back to the release before (TO= a named one; RESTORE=1 past a database change, with the data from before it)
	@$(LIVE_SH) rollback $(if $(RESTORE),--restore) $(TO)

releases:       ## the live app's releases, and which runs
	@$(LIVE_SH) list

live-check:     ## do what the page asked for and look for updates now (the updater does it every 5 minutes)
	@$(LIVE_SH) tick

live-status live-logs live-start live-stop live-install:  ## the live app: what runs, its console, start, stop, the service
	@$(LIVE_SH) $(subst live-,,$@)

live-proxy:     ## the live app at https://tradedisha.local, on the home network too (the sign-in must be on)
	@$(PROXY_SH) install

live-proxy-status live-proxy-remove:  ## the proxy: what runs and answers; take it out (the app is not restarted)
	@$(PROXY_SH) $(if $(filter %-remove,$@),uninstall,status)

build:          ## build an app's bundle in dist/<app>/ (wheels, page, config, run.sh)
	./scripts/build.sh '$(APP)'

start:          ## build the working folder's bundle and run it on the .env's port, the repo as its home
	./scripts/build.sh --run '$(APP)'

accept:         ## accept today's disclaimer without the page (YES=1: without asking, for scripts;
                ## NAME=... says who, where people sign in)
	@cd backend && $(APP_ENV)uv run --quiet python -m tradedisha.core.tools.accept_disclaimer$(if $(YES), --yes)$(if $(NAME), --name "$$NAME")

# The people who sign in where TRADEDISHA_SIGN_IN is on (spec §9.6). QR=file.png saves the QR
# code as a picture too; NOCHECK=1 asks for no code from the phone, for a picture sent to someone
USERS = cd backend && $(APP_ENV)uv run --quiet python -m tradedisha.core.tools.users
KEY_ARGS = $(if $(QR), --qr "$(abspath $(QR))")$(if $(NOCHECK), --no-check)
named = $(if $(NAME),,$(error NAME="the user's name"))
export NAME

user-new:       ## a user for a server not started yet: into deploy/home.env, which git ignores
	@$(named)$(USERS) new --env "$(CURDIR)/deploy/home.env"$(KEY_ARGS)$(if $(YES), --yes) "$$NAME"

user-add:       ## add a user to this home's database, with a QR code to scan (NAME=...)
	@$(named)$(USERS) add$(KEY_ARGS) "$$NAME"

user-list:      ## the users, and when each last signed in
	@$(USERS) list

user-reset:     ## a new key for a user who lost their phone; the old one ends (NAME=...)
	@$(named)$(USERS) reset$(KEY_ARGS) "$$NAME"

user-remove:    ## end a user's access, at once (NAME=...; YES=1: without asking)
	@$(named)$(USERS) remove$(if $(YES), --yes) "$$NAME"

compact:        ## give deleted ticks' space back to the disk (stop the app first)
	cd backend && uv run python -m tradedisha.core.tools.compact

split:          ## one-off: divide a database made before the books and the recorded data were two files (stop the app first)
	cd backend && $(APP_ENV)uv run python -m tradedisha.core.tools.split

move-market-data: ## move the days before today out of the database into day files (stop the app first; the app does it daily by itself)
	cd backend && $(APP_ENV)uv run python -m tradedisha.core.tools.move_market_data

backup:         ## back the books up now, into the backups folder (the app does it daily by itself)
	@cd backend && $(APP_ENV)uv run --quiet python -m tradedisha.core.tools.backup

# APPS="nse shares" limits the apps compared; ARGS passes more (--help lists them)
BENCH = cd backend && uv run python -m tradedisha.testsupport.bench
BENCH_APPS = $(if $(APPS),--apps $(APPS))

bench-fixture:  ## copy the recorded stretch the benchmark replays (once; reads live.sqlite)
	$(BENCH) fixture --db '$(LIVE_HOME)/data/live.sqlite' $(ARGS)

bench:          ## compare what the apps cost to run: CPU, memory, disk, latency (spec §12.6)
	$(BENCH) run $(BENCH_APPS) $(ARGS)

bench-attach:   ## measure the app already running on :8000 for ten minutes (reads only)
	$(BENCH) attach $(ARGS)

bench-docker:   ## find the smallest server each app runs on (Docker must be running)
	$(BENCH) docker $(BENCH_APPS) $(ARGS)

env-example:    ## write .env.example from the settings models (a test checks it is current)
	cd backend && uv run python -m tradedisha.core.tools.env_example full > ../.env.example
