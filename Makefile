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
	format e2e e2e-install build build-multiarch ci flow-check seed-demo precommit hooks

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

# --- not available yet: these fail on purpose until their task is merged ------
# Nothing here pretends to pass: each target prints which task brings it and exits 1.

build: ## Docker image (arrives with T02)
	@echo "make build: not available yet, the Docker image arrives with T02." >&2; exit 1

build-multiarch: ## amd64 + arm64 image with buildx (arrives with T02)
	@echo "make build-multiarch: not available yet, it arrives with T02." >&2; exit 1

ci: ## lint, test, e2e, build, flow_check against the container (arrives with T02)
	@echo "make ci: not available yet, local CI arrives with T02 (it needs T03 too)." >&2; exit 1

seed-demo: ## Demo data (arrives with T53)
	@echo "make seed-demo: not available yet, demo data arrive with T53." >&2; exit 1
