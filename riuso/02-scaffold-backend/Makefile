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
	format e2e e2e-install flow-check build build-multiarch ci ci-container seed-demo precommit \
	hooks catalog-review coverage-restrictions coverage-planner coverage-plan coverage-scaling \
	coverage-shopping coverage-staples coverage-plan-generation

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

test: test-backend test-frontend coverage-restrictions coverage-planner coverage-plan coverage-scaling coverage-shopping coverage-staples coverage-plan-generation ## pytest + vitest (+ coverage of restrictions engine, planner, plan rules, scaling, shopping list and staples)

test-backend: $(BACKEND)/.venv
	cd $(BACKEND) && uv run --locked pytest

test-frontend: $(FRONTEND)/node_modules
	cd $(FRONTEND) && npm run --silent test

# PIANO §6: coverage >= 95% of the restrictions engine (T06), measured on its
# example-based tests alone (fast, deterministic: the Hypothesis properties run in
# test-backend). Data file in .cache/ (ignored by git).
coverage-restrictions: $(BACKEND)/.venv ## Coverage of app/domain/restrictions.py (fails below 95%)
	mkdir -p .cache/coverage
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/restrictions uv run --locked coverage run \
		--branch --source=app.domain.restrictions -m pytest -q -p no:cacheprovider \
		tests/test_restrictions.py
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/restrictions uv run --locked coverage report \
		--show-missing --fail-under=95

# PIANO §6: coverage >= 90% of the domain, here the plan generator (T23), measured on
# its example-based tests alone (the Hypothesis properties run in test-backend), breakfast
# (D9, P03) included.
coverage-planner: $(BACKEND)/.venv ## Coverage of app/domain/planner.py (fails below 90%)
	mkdir -p .cache/coverage
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/planner uv run --locked coverage run \
		--branch --source=app.domain.planner -m pytest -q -p no:cacheprovider \
		tests/test_planner.py tests/test_planner_breakfast.py
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/planner uv run --locked coverage report \
		--show-missing --fail-under=90

# PIANO §6: coverage >= 90% of the domain, here the server guard of the generator (T23b).
coverage-plan-generation: $(BACKEND)/.venv ## Coverage of app/domain/plan_generation.py (fails below 90%)
	mkdir -p .cache/coverage
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/plan_generation uv run --locked coverage run \
		--branch --source=app.domain.plan_generation -m pytest -q -p no:cacheprovider \
		tests/test_plan_generation_domain.py
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/plan_generation uv run --locked coverage report \
		--show-missing --fail-under=90

# PIANO §6: coverage >= 90% of the domain, here the rules of the weekly plan (T20) and
# of leftovers (T22).
coverage-plan: $(BACKEND)/.venv ## Coverage of app/domain/plan.py and leftovers.py (fails below 90%)
	mkdir -p .cache/coverage
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/plan uv run --locked coverage run \
		--branch --source=app.domain.plan,app.domain.leftovers -m pytest -q -p no:cacheprovider \
		tests/test_plan_domain.py tests/test_leftovers_domain.py
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/plan uv run --locked coverage report \
		--show-missing --fail-under=90

# PIANO §6: coverage >= 90% of the domain, here portions and scaling (T16).
coverage-scaling: $(BACKEND)/.venv ## Coverage of app/domain/scaling.py (fails below 90%)
	mkdir -p .cache/coverage
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/scaling uv run --locked coverage run \
		--branch --source=app.domain.scaling -m pytest -q -p no:cacheprovider \
		tests/test_scaling.py
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/scaling uv run --locked coverage report \
		--show-missing --fail-under=90

# PIANO §6: coverage >= 90% of the domain, here the shopping list (T24).
coverage-shopping: $(BACKEND)/.venv ## Coverage of app/domain/shopping.py (fails below 90%)
	mkdir -p .cache/coverage
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/shopping uv run --locked coverage run \
		--branch --source=app.domain.shopping -m pytest -q -p no:cacheprovider \
		tests/test_shopping_domain.py
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/shopping uv run --locked coverage report \
		--show-missing --fail-under=90

# PIANO §6: coverage >= 90% of the domain, here the base pantry products (T28).
coverage-staples: $(BACKEND)/.venv ## Coverage of app/domain/staples.py (fails below 90%)
	mkdir -p .cache/coverage
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/staples uv run --locked coverage run \
		--branch --source=app.domain.staples -m pytest -q -p no:cacheprovider \
		tests/test_staples_domain.py
	cd $(BACKEND) && COVERAGE_FILE=../.cache/coverage/staples uv run --locked coverage report \
		--show-missing --fail-under=90

# E2E: Playwright builds the SPA and starts its own servers (scripts/e2e_server.py and a
# static server for the fixture pages) on MESTOLO_E2E_PORT / MESTOLO_E2E_FIXTURE_PORT
# (defaults 8765 / 8766). Example: MESTOLO_E2E_PORT=18402 MESTOLO_E2E_FIXTURE_PORT=18403 make e2e
e2e: install e2e-install ## Playwright, mobile + desktop (dedicated server, temporary data dir)
	cd $(FRONTEND) && npm run --silent e2e

e2e-install: $(FRONTEND)/node_modules ## Download Playwright's Chromium into the user cache (once)
	cd $(FRONTEND) && npm run --silent e2e:install

# Acceptance test via API against a live instance (make dev, the container, ...).
# Example: MESTOLO_FLOW_BASE_URL=http://127.0.0.1:18401 make flow-check
# Extra options: FLOW_CHECK_ARGS="--wait 30 --fixture-host host.docker.internal"
flow-check: ## Acceptance test via API (scripts/flow_check) against MESTOLO_FLOW_BASE_URL
	python3 scripts/flow_check $(FLOW_CHECK_ARGS)

format: $(BACKEND)/.venv ## Apply ruff fixes and formatting (backend and scripts)
	cd $(BACKEND) && uv run --locked ruff check --fix . ../scripts
	cd $(BACKEND) && uv run --locked ruff format . ../scripts

catalog-review: $(BACKEND)/.venv ## Regenerate docs/catalogo-revisione.md from the ingredient catalog YAML
	cd $(BACKEND) && uv run --locked python -m app.services.catalog_review

precommit: $(BACKEND)/.venv ## Run the pre-commit hooks on every file
	$(BACKEND)/.venv/bin/pre-commit run --all-files

hooks: $(BACKEND)/.venv ## Install the git pre-commit hook
	$(BACKEND)/.venv/bin/pre-commit install

# --- docker -------------------------------------------------------------------
# Image name and buildx builder from variables, so that parallel agents and CI do not collide.

MESTOLO_IMAGE ?= mestolo:latest
MESTOLO_BUILDER ?= mestolo
MESTOLO_PLATFORMS ?= linux/amd64,linux/arm64
MESTOLO_OCI_DEST ?= $(CURDIR)/.cache/docker/mestolo-multiarch.oci.tar

build: ## Docker image for this machine's platform (MESTOLO_IMAGE, default mestolo:latest)
	docker build --tag $(MESTOLO_IMAGE) .

build-multiarch: ## amd64 + arm64 build with buildx, exported as an OCI archive (no push)
	docker buildx inspect $(MESTOLO_BUILDER) >/dev/null 2>&1 \
		|| docker buildx create --name $(MESTOLO_BUILDER) --driver docker-container
	mkdir -p $(dir $(MESTOLO_OCI_DEST))
	docker buildx build --builder $(MESTOLO_BUILDER) --platform $(MESTOLO_PLATFORMS) \
		--output type=oci,dest=$(MESTOLO_OCI_DEST) .

# --- CI -----------------------------------------------------------------------
# `make ci` runs locally the same steps as the GitHub Actions workflow .github/workflows/ci.yml,
# which only calls it (until the owner adds that file, its content is in docs/pr/T02.md).
# Ports from the environment, e.g.:
#   MESTOLO_E2E_PORT=18402 MESTOLO_E2E_FIXTURE_PORT=18403 MESTOLO_HOST_PORT=18404 make ci
# The container is started under the Compose project MESTOLO_CI_PROJECT and removed at the
# end (also on failure or Ctrl-C), together with its volume and, unless
# MESTOLO_CI_KEEP_IMAGE=1, the image MESTOLO_CI_IMAGE. On Linux the fixture server must
# listen on the Docker bridge too: MESTOLO_CI_FIXTURE_BIND=0.0.0.0 (the workflow sets it).

MESTOLO_HOST_PORT ?= 8080
MESTOLO_CI_IMAGE ?= mestolo-ci:latest
MESTOLO_CI_PROJECT ?= mestolo-ci
MESTOLO_CI_FIXTURE_BIND ?= 127.0.0.1
MESTOLO_CI_KEEP_IMAGE ?=

ci: ## lint, test, e2e, image build, flow_check on the container: the same steps as GitHub CI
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

# --- not available yet: these fail on purpose until their task is merged ------

seed-demo: ## Demo data (arrives with T29)
	@echo "make seed-demo: not available yet, demo data arrive with T29." >&2; exit 1
