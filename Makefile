.PHONY: admin-key admin-keys-new admin-lock-off admin-lock-on admin-key-remove admin-keys bench bench-attach bench-docker bench-fixture check gate backend build compact env-example frontend dev owner-new setup start

# APP=nse or APP=bullion runs that app (TRADEDISHA_APP); unset, the .env's or the full app
APP ?=
APP_ENV = $(if $(APP),TRADEDISHA_APP=$(APP) ,)

setup:          ## install backend and frontend dependencies and git hooks
	cd backend && uv sync
	cd frontend && npm install
	cd backend && uv run pre-commit install --config ../.pre-commit-config.yaml

check:          ## run every lint, type and test gate, the app gates included
	./scripts/check.sh

gate:           ## one app's gate in its own environment (APP=nse or APP=bullion)
	./scripts/app-gate.sh $(or $(APP),$(error APP=nse or APP=bullion))

backend:        ## run the API on http://127.0.0.1:8000 with reload
	cd backend && $(APP_ENV)uv run tradedisha

frontend:       ## run the Vite dev server on http://localhost:5173 (APP=… builds that app's page)
	cd frontend && $(APP_ENV)npm run dev

dev:            ## run both (backend in background; Ctrl-C stops the frontend)
	$(MAKE) backend & $(MAKE) frontend

build:          ## build an app's bundle in dist/<app>/ (wheels, page, config, run.sh)
	./scripts/build.sh $(APP)

start:          ## build the app's bundle and run it on http://127.0.0.1:8000, the repo as its home
	./scripts/build.sh --run $(APP)

compact:        ## give deleted ticks' space back to the disk (stop the app first)
	cd backend && uv run python -m tradedisha.core.tools.compact

# Admin's lock (spec §14.5): NAME="My phone" names the key
ADMIN_KEY = cd backend && $(APP_ENV)uv run python -m tradedisha.core.tools.admin_key
export NAME

admin-key:      ## add a phone whose codes open Admin: draws a QR code (NAME="My phone")
	@$(if $(NAME),,$(error NAME="My phone"))$(ADMIN_KEY) add "$$NAME"

admin-keys:     ## list the phones whose codes open Admin
	@$(ADMIN_KEY) list

admin-key-remove: ## end one phone's codes (NAME="My phone")
	@$(if $(NAME),,$(error NAME="My phone"))$(ADMIN_KEY) remove "$$NAME"

admin-lock-off: ## open Admin without a code on this machine; the keys are kept
	@$(ADMIN_KEY) off

admin-lock-on:  ## ask for a code again
	@$(ADMIN_KEY) on

# keys for a server made here, before it is deployed: into deploy/home.env, the QR codes into
# deploy/keys/ (both ignored by git)
admin-keys-new: ## keys to deploy to a server (NAMES="'Phone 1' 'Phone 2'")
	@$(if $(NAMES),,$(error NAMES="'Phone 1' 'Phone 2'"))$(ADMIN_KEY) new \
		--env "$(CURDIR)/deploy/home.env" --qr "$(CURDIR)/deploy/keys" $(NAMES)

# the owner of a server other people use (spec §14.6); then set TRADEDISHA_ACCOUNTS=true there
export PHONE
owner-new:      ## the owner's sign-in for a server with accounts (NAME="Your name" PHONE=98...)
	@$(if $(and $(NAME),$(PHONE)),,$(error NAME="Your name" PHONE=9800000000))$(ADMIN_KEY) owner \
		--env "$(CURDIR)/deploy/home.env" --qr "$(CURDIR)/deploy/keys" "$$NAME" "$$PHONE"

# APPS="nse bullion" limits the apps compared; ARGS passes more (--help lists them)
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
