# Mestolo — development commands (see CLAUDE.md, "Comandi").
#
# Ports always come from environment variables; the defaults follow PIANO.md §7.
# Example: MESTOLO_DEV_API_PORT=18100 MESTOLO_DEV_WEB_PORT=18101 make dev

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

MESTOLO_DEV_API_PORT ?= 8000
MESTOLO_DEV_WEB_PORT ?= 5173
export MESTOLO_DEV_API_PORT MESTOLO_DEV_WEB_PORT

# Keep the pre-commit cache inside the repository (ignored by git).
export PRE_COMMIT_HOME := $(CURDIR)/.cache/pre-commit

BACKEND := backend
FRONTEND := frontend

.PHONY: help install dev lint lint-backend lint-frontend test test-backend test-frontend \
	format e2e e2e-install build build-multiarch ci ci-container flow-check seed-demo precommit \
	hooks lighthouse perf

help: ## List the available targets
	@grep -E '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

# --- dependencies --------------------------------------------------------------

$(BACKEND)/.venv: $(BACKEND)/pyproject.toml $(BACKEND)/uv.lock
	cd $(BACKEND) && uv sync --locked
	@touch $@

$(FRONTEND)/node_modules: $(FRONTEND)/package.json $(FRONTEND)/package-lock.json
	cd $(FRONTEND) && npm ci --no-audit --no-fund
	@touch $@

install: $(BACKEND)/.venv $(FRONTEND)/node_modules ## Install backend (uv) and frontend (npm) dependencies

# --- development ---------------------------------------------------------------

dev: install ## Run backend and frontend together (Vite proxies /api to the backend)
	python3 scripts/dev.py

# --- quality -------------------------------------------------------------------

lint: lint-backend lint-frontend ## ruff, mypy (strict on app/domain), eslint, tsc

lint-backend: $(BACKEND)/.venv
	cd $(BACKEND) && uv run --locked ruff check . ../scripts
	cd $(BACKEND) && uv run --locked ruff format --check . ../scripts
	cd $(BACKEND) && uv run --locked mypy
	cd $(BACKEND) && uv run --locked mypy --strict app/domain

lint-frontend: $(FRONTEND)/node_modules
	cd $(FRONTEND) && npm run --silent lint
	cd $(FRONTEND) && npm run --silent typecheck

test: test-backend test-frontend ## pytest + vitest

# The Hypothesis database is removed before every run, so runs are repeatable across
# worktrees (LEZIONI.md §5).
test-backend: $(BACKEND)/.venv
	rm -rf $(BACKEND)/.hypothesis
	cd $(BACKEND) && uv run --locked pytest

test-frontend: $(FRONTEND)/node_modules
	cd $(FRONTEND) && npm run --silent test

# E2E: Playwright builds the SPA and starts its own servers (scripts/e2e_server.py and a
# static server for the fixture pages) on MESTOLO_E2E_PORT / MESTOLO_E2E_FIXTURE_PORT
# (defaults 8765 / 8766). Example: MESTOLO_E2E_PORT=18100 MESTOLO_E2E_FIXTURE_PORT=18101 make e2e
e2e: install e2e-install ## Playwright, mobile + desktop (dedicated server, temporary data dir)
	cd $(FRONTEND) && npm run --silent e2e

e2e-install: $(FRONTEND)/node_modules ## Download Playwright's Chromium into the user cache (once)
	cd $(FRONTEND) && npm run --silent e2e:install

# Lighthouse on the mobile profile (accessibility >= 90 on every page, empty and with the
# demo data) and Chrome's installability check, against the production build of the SPA
# served by FastAPI (scripts/lighthouse/run.mjs, its own package.json with Lighthouse pinned:
# not in the frontend's dependencies nor in the image). It starts its own server on
# MESTOLO_LIGHTHOUSE_PORT (default MESTOLO_E2E_PORT; that port + 2, + 3 and + 4 too), or audits
# MESTOLO_LIGHTHOUSE_URL (e.g. a container). Needs the full Chromium of Playwright (cache).
# Example: MESTOLO_LIGHTHOUSE_PORT=18100 make lighthouse
lighthouse: install ## Lighthouse (mobile) + installability against the production build
	cd $(FRONTEND) && npx playwright install chromium
	cd scripts/lighthouse && npm ci --no-audit --no-fund
	cd scripts/lighthouse && node run.mjs

# Acceptance test via API against a live instance (make dev, the container, ...).
# Example: MESTOLO_FLOW_BASE_URL=http://127.0.0.1:18101 make flow-check
# Extra options: FLOW_CHECK_ARGS="--wait 30 --fixture-host host.docker.internal"
flow-check: ## Acceptance test via API (scripts/flow_check) against MESTOLO_FLOW_BASE_URL
	python3 scripts/flow_check $(FLOW_CHECK_ARGS)

format: $(BACKEND)/.venv ## Apply ruff fixes and formatting (backend and scripts)
	cd $(BACKEND) && uv run --locked ruff check --fix . ../scripts
	cd $(BACKEND) && uv run --locked ruff format . ../scripts

precommit: $(BACKEND)/.venv ## Run the pre-commit hooks on every file
	$(BACKEND)/.venv/bin/pre-commit run --all-files

hooks: $(BACKEND)/.venv ## Install the git pre-commit hook
	$(BACKEND)/.venv/bin/pre-commit install

# --- docker -------------------------------------------------------------------
# Image name and buildx builder from variables, so that parallel agents do not collide
# (e.g. MESTOLO_IMAGE=mestolo-t02:latest make build).

MESTOLO_IMAGE ?= mestolo:latest
MESTOLO_BUILDER ?= mestolo
MESTOLO_PLATFORMS ?= linux/amd64,linux/arm64
MESTOLO_OCI_DEST ?= $(CURDIR)/.cache/docker/mestolo-multiarch.oci.tar

build: ## Docker image for this machine's platform (MESTOLO_IMAGE, default mestolo:latest)
	docker build --tag $(MESTOLO_IMAGE) .

# The builder is a buildx "docker-container" builder named MESTOLO_BUILDER (created once,
# remove it with `docker buildx rm <name>`); the image is exported as an OCI archive, no push.
build-multiarch: ## amd64 + arm64 image with buildx, exported as an OCI archive (no push)
	docker buildx inspect $(MESTOLO_BUILDER) >/dev/null 2>&1 \
		|| docker buildx create --name $(MESTOLO_BUILDER) --driver docker-container
	mkdir -p $(dir $(MESTOLO_OCI_DEST))
	docker buildx build --builder $(MESTOLO_BUILDER) --platform $(MESTOLO_PLATFORMS) \
		--output type=oci,dest=$(MESTOLO_OCI_DEST) .

# --- local CI -------------------------------------------------------------------
# `make ci`: lint, test, e2e, image build, flow_check against the container just built.
# Ports from the environment (8080 is often busy), e.g.:
#   MESTOLO_E2E_PORT=18100 MESTOLO_E2E_FIXTURE_PORT=18101 MESTOLO_HOST_PORT=18104 make ci
# The container is started under the Compose project MESTOLO_CI_PROJECT (must start with
# "mestolo") and removed at the end (also on failure or Ctrl-C), together with its volume
# and, unless MESTOLO_CI_KEEP_IMAGE=1, the image MESTOLO_CI_IMAGE. On Linux the fixture
# server must listen on the Docker bridge too: MESTOLO_CI_FIXTURE_BIND=0.0.0.0.

MESTOLO_HOST_PORT ?= 8080
MESTOLO_CI_IMAGE ?= mestolo-ci:latest
MESTOLO_CI_PROJECT ?= mestolo-ci
MESTOLO_CI_FIXTURE_BIND ?= 127.0.0.1
MESTOLO_CI_KEEP_IMAGE ?=

ci: ## lint, test, e2e, build, flow_check against the container just built
	@echo "==> [ci 1/5] lint (ruff, mypy, eslint, tsc)"
	@$(MAKE) --no-print-directory lint
	@echo "==> [ci 2/5] test (pytest, vitest)"
	@$(MAKE) --no-print-directory test
	@echo "==> [ci 3/5] e2e (Playwright, mobile + desktop)"
	@$(MAKE) --no-print-directory e2e
	@echo "==> [ci 4/5] build of the image $(MESTOLO_CI_IMAGE)"
	@$(MAKE) --no-print-directory build MESTOLO_IMAGE=$(MESTOLO_CI_IMAGE)
	@echo "==> [ci 5/5] flow_check against the container"
	@$(MAKE) --no-print-directory ci-container
	@echo "==> [ci] all green"

ci-container: ## flow_check against a container of the already built MESTOLO_CI_IMAGE (then removed)
	python3 scripts/ci_container.py --image $(MESTOLO_CI_IMAGE) --project $(MESTOLO_CI_PROJECT) \
		--port $(MESTOLO_HOST_PORT) --fixture-bind $(MESTOLO_CI_FIXTURE_BIND) \
		$(if $(MESTOLO_CI_KEEP_IMAGE),--keep-image)

# --- demo data -------------------------------------------------------------------
# `make seed-demo` (T53): ~18 recipes, two weeks of plan (one past), a started pantry and
# some ratings, through the public API of a running instance (idempotent). The instance
# is MESTOLO_SEED_URL, or by default the backend of `make dev` (MESTOLO_DEV_API_PORT);
# the container (MESTOLO_HOST_PORT) only with an explicit MESTOLO_SEED_URL. Its recipe
# book must be empty (or hold only the demo recipes). Example, with `make dev` running:
#   MESTOLO_DEV_API_PORT=18100 make seed-demo
# Other day: MESTOLO_SEED_TODAY=2027-03-10 make seed-demo

seed-demo: $(BACKEND)/.venv ## Demo data on MESTOLO_SEED_URL (default: the backend of make dev)
	cd $(BACKEND) && uv run --locked python ../scripts/seed_demo.py

# --- performance -------------------------------------------------------------------
# `make perf` (T60): server time of the shopping list and of the home with 500 recipes and
# a year of plan and pantry events, generated through the API on a temporary data folder,
# in process (no port). Fails if a median or p95 reaches 500 ms. About half an hour (the
# year is written through the API): not part of `make test` (backend/tests/test_perf_check.py
# runs it on a tiny kitchen). --data-dir keeps the data: a second run only measures them.
# Example: make perf PERF_ARGS="--data-dir .cache/perf --json .cache/perf.json"
perf: $(BACKEND)/.venv ## Shopping list and home server time with 500 recipes and a year of events
	cd $(BACKEND) && uv run --locked python ../scripts/perf_check.py $(PERF_ARGS)
