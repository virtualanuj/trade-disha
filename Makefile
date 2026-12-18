.PHONY: check gate backend compact env-example frontend dev setup start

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

start:          ## build the web app and serve everything from http://127.0.0.1:8000
	cd frontend && $(APP_ENV)npm run build
	cd backend && $(APP_ENV)TRADEDISHA_SERVE_FRONTEND=true TRADEDISHA_RELOAD=false uv run tradedisha

compact:        ## give deleted ticks' space back to the disk (stop the app first)
	cd backend && uv run python -m tradedisha.core.tools.compact

env-example:    ## write .env.example from the settings models (a test checks it is current)
	cd backend && uv run python -m tradedisha.core.tools.env_example full > ../.env.example
