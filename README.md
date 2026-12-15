# Mestolo

**A self-hosted kitchen companion for one household: recipes, weekly meal plan, a shopping list that writes itself, and a pantry that estimates what you have without making you count.**

Mestolo (Italian for *ladle*) is a web app built for the home lab. It is designed for the phone at the supermarket and in the kitchen, and for the computer when you add recipes and plan the week. It needs no account and no cloud service, and it does not use AI. Its guiding rule is **few taps**: a typical week (14 meals, one shopping trip) takes about 10–15 taps, almost all of them at shopping time.

> **Status:** v3 feature-complete (27/27 planned tasks). Built for a single user on a home network. The UI is available in Italian and English; most of the project documentation is in Italian, except [How Mestolo works](docs/how-it-works.md).

<p align="center">
  <img src="docs/images/mobile-today.png" alt="Today: meals of the day and feedback cards" width="200">
  <img src="docs/images/mobile-shopping.png" alt="Shopping list with the Check before you go section" width="200">
  <img src="docs/images/mobile-pantry.png" alt="Pantry with estimated states" width="200">
  <img src="docs/images/mobile-cook.png" alt="Cooking mode with a timer" width="200">
</p>

<p align="center"><img src="docs/images/desktop-plan.png" alt="Weekly plan on a computer" width="820"></p>

<p align="center"><sub>Today, shopping list, pantry and cooking mode on a phone; the weekly plan on a computer. Screenshots taken with the built-in demo data.</sub></p>

---

## Table of contents

- [Features](#features)
- [How it works](#how-it-works)
- [Quick start (Docker)](#quick-start-docker)
- [Configuration](#configuration)
- [Data and backups](#data-and-backups)
- [Updating](#updating)
- [Installing on your phone](#installing-on-your-phone)
- [Development](#development)
- [Testing](#testing)
- [Project structure](#project-structure)
- [Architecture](#architecture)
- [Documentation](#documentation)
- [Known limitations](#known-limitations)
- [Contributing](#contributing)
- [Acknowledgements](#acknowledgements)
- [License](#license)

## Features

- **Recipe book**: write recipes by hand or **import them from a link**. Import is tested against GialloZafferano, Cookist, Fatto in casa da Benedetta and Budget Bytes, and works on any site with schema.org/JSON-LD or WP Recipe Maker markup. A tolerant ingredient parser shows a recognition preview that you can fix with one tap. The book also has search, quick filters, tags, photos, servings that rescale quantities, and stats (times cooked, last cooked, 👍/👎).
- **Weekly plan**: lunch and dinner for the whole week, guests and servings, "skipped" meals, leftovers, and "repeat a past week". **"Suggest meals"** fills every free meal with a draft that you accept in one tap; it takes into account your tastes, this week's cravings and the ingredients you need to use up.
- **Shopping list**: computed automatically from the plan and the pantry, from today to Sunday, and grouped by aisle in your own order. It includes a short **"Check before you go"** section, a bulk **"I went shopping"** confirmation, a "what is it for?" view for each item, manual items and an optional **"Send to Bring!"** button.
- **Pantry**: estimates quantities from what you bought and what you cooked, so there is nothing to keep in sync by hand. *When in doubt it estimates less, never more*, and it never marks a product as "finished" without your explicit answer. It also tracks staples with a buying rhythm and expiry dates, and reads **barcodes** via Open Food Facts.
- **Today**: the day's meals on the home screen, with at most 2 feedback cards and 2 questions a day. Every question can be ignored.
- **Cooking mode**: large steps, timers with notifications, screen kept awake, adjustable servings, and "cook now" for meals outside the plan.
- **Demo data**: load a realistic sample dataset from the empty recipe book (or with `make seed-demo`) to try everything out.

Planned meals count as cooked once their date has passed, and the app never asks you to confirm a meal.

## How it works

Mestolo connects four things: the **plan** decides what you will cook, the **shopping list** is derived from the plan and the pantry every time you open it, the **pantry** is estimated from purchases and cooked meals, and your one-tap answers correct the estimate. The estimate errs on the safe side: when it is unsure, it puts the item in **Check before you go** instead of assuming you have it.

A typical week looks like this:

| When | What you do | Taps |
|---|---|---|
| Sunday | **Suggest meals**, change a couple of suggestions, **Accept all** | ≈ 4 |
| Before shopping | Answer **Check before you go** (about 5 items) | ≈ 5 |
| At the supermarket | **I went shopping**, untick what you didn't find, **Confirm** | ≈ 3 |
| During the week | Feedback cards and questions on the home screen | 0 required |

The full explanation (how the list is built, how the pantry estimate moves and is calibrated, which rules you can change) is in **[How Mestolo works](docs/how-it-works.md)**.

## Quick start (Docker)

You need Docker with Compose v2. The image runs on `amd64` and `arm64`.

```bash
git clone git@github.com:FrancescoCaglioti98/Mestolo.git
cd Mestolo
docker compose up -d --build
```

Then open `http://<your-computer-ip>:8080/` from any device on the same network. The database is created and migrated automatically on first start.

> [!WARNING]
> **Mestolo has no authentication.** Expose it only on your LAN or through a VPN (Tailscale, WireGuard), never directly on the Internet. For remote access, put a reverse proxy with authentication in front of it (for example Authelia, or basic auth on Caddy or Traefik).

## Configuration

Every setting is optional; the defaults work out of the box. Put the values in a `.env` file next to `docker-compose.yml` (start from `.env.example`) or pass them on the command line.

| Variable | Default | Description |
|---|---|---|
| `MESTOLO_HOST_PORT` | `8080` | Port published on the host |
| `TZ` | `Europe/Rome` | Container time zone |
| `MESTOLO_OFF_BASE_URL` | `https://world.openfoodfacts.org` | Open Food Facts endpoint used for barcode lookups |
| `MESTOLO_OFF_TIMEOUT_SECONDS` | `4` | Timeout of one barcode lookup; if it expires, the app falls back to manual entry |
| `BRING_EMAIL`, `BRING_PASSWORD` | *(unset)* | Credentials for the optional Bring! integration. Without them the "Send to Bring!" button is hidden |
| `MESTOLO_IMAGE` | `mestolo:latest` | Name of the image built by Compose |

Secrets are read only from environment variables. They are never stored in the database, written to logs or returned by the API.

## Data and backups

All data lives in the `data/` folder next to `docker-compose.yml`: the SQLite database (`mestolo.db`, with its `-wal`/`-shm` files) and the `photos/` folder. To back it up, copy the folder **while the container is stopped**:

```bash
docker compose stop
cp -a data/ ../mestolo-backup-$(date +%F)/
docker compose start
```

To restore, stop the container, put the `data/` folder back and start it again.

## Updating

```bash
git pull
docker compose up -d --build
```

Database migrations (Alembic) run on startup. If the ingredient parser or catalogue changed, the app re-reads the ingredient lines it parsed itself; lines you corrected by hand are left as they are.

## Installing on your phone

The reference device is **Android with Chrome**; iPhone and Safari are not tested. Chrome installs Mestolo as an app only from **HTTPS** (or `localhost`): serve it through a reverse proxy with a certificate, or through Tailscale. Over plain `http://<ip>:<port>` you can only add a home-screen shortcut.

The app needs a network connection. Without one, the last loaded shopping list stays visible in read-only mode.

## Development

**Requirements:** Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js ≥ 22.12, npm, GNU Make, and Docker (only for building the image and for `make ci`).

```bash
make install   # backend (uv) and frontend (npm) dependencies
make dev       # FastAPI backend + Vite dev server (Vite proxies /api to the backend)
make help      # list every target
```

By default the backend listens on `8000` and the frontend on `5173`. Ports always come from environment variables, for example:

```bash
MESTOLO_DEV_API_PORT=18100 MESTOLO_DEV_WEB_PORT=18101 make dev
```

To fill a running development instance with sample data, run `make seed-demo`.

### Make targets

| Target | What it does |
|---|---|
| `make lint` | ruff, mypy (`--strict` on `app/domain/`), eslint, tsc |
| `make test` | pytest (with Hypothesis) + Vitest |
| `make e2e` | Playwright on a mobile (390×844) and a desktop (1440×900) profile, against a dedicated server with a temporary data folder |
| `make ci` | lint, test, e2e, Docker build, then the acceptance flow (`scripts/flow_check`) against the freshly built container |
| `make build` | Docker image for the current platform |
| `make build-multiarch` | `amd64` + `arm64` image with buildx, exported as an OCI archive |
| `make lighthouse` | Lighthouse (mobile profile) and the installability check against the production build |
| `make perf` | Server-side timing of the shopping list and home screen with 500 recipes and a year of data |
| `make format` | Apply ruff fixes and formatting |
| `make hooks` | Install the git pre-commit hook |

## Testing

The test suite is the project's safety net:

- **Backend**: pytest with property-based tests (Hypothesis) on the pure domain logic: the parser, servings, the shopping list, the pantry estimate and the suggestions.
- **Frontend**: Vitest + Testing Library.
- **End to end**: Playwright against the real backend, on both mobile and desktop profiles. Time is simulated with `page.clock`, and every request to an external host is blocked.
- **Acceptance**: `scripts/flow_check` replays the acceptance scenario through the API against a running container.

The tests never make real network calls. Open Food Facts and Bring! are replaced with fake clients and fixtures, and the recipe-site pages used by the import tests are written by hand to mimic each site's markup.

## Project structure

```
.
├── backend/
│   ├── app/
│   │   ├── api/        # FastAPI routers, discovered and mounted automatically under /api
│   │   ├── domain/     # pure business logic, no I/O (parser, shopping, pantry, suggestions…)
│   │   ├── services/   # recipe import, Open Food Facts, Bring!, data composition
│   │   ├── models/     # SQLModel tables
│   │   ├── hooks/      # ordered startup hooks (migrations, catalogue loading, re-parsing)
│   │   └── seed/       # versioned ingredient catalogue (YAML) and demo data
│   ├── alembic/        # database migrations
│   └── tests/
├── frontend/
│   ├── src/
│   │   ├── features/   # one folder per feature: routes, types, translations
│   │   ├── components/ui/
│   │   ├── lib/
│   │   └── locales/{it,en}/
│   └── e2e/            # Playwright tests
├── scripts/            # dev server, E2E server, flow_check, demo seed, perf and Lighthouse checks
├── docs/               # state, decisions, API contract, design notes (Italian)
├── Dockerfile
└── docker-compose.yml
```

## Architecture

- **Backend**: Python 3.12, FastAPI, SQLModel, Alembic and SQLite (WAL). One Docker image serves both the API and the compiled single-page app.
- **Frontend**: React 18, TypeScript (strict), Vite, Tailwind CSS, TanStack Query, React Router and react-i18next. A minimal PWA manifest and service worker make the app installable and enable timer notifications; there is no offline data cache.
- **Server-side computation**: servings, the shopping list, the pantry estimate and the suggestions are computed once, on the server, by pure functions in `app/domain/`. The client only displays them.
- **The client defines "today"**: it sends the current date to the API, and the server never uses its own clock to decide what to show or what counts as cooked.
- **Localisation**: the server returns codes and parameters, never sentences; all UI text lives in `frontend/src/locales/`.
- **Product decisions in one place**: each owner decision (for example how many days count as "expiring soon", or which categories "Suggest meals" proposes) is a single constant in `app/domain/`, listed in `PIANO.md` §0.

## Documentation

Apart from the guide on how Mestolo works, the project documentation is written in Italian:

| File | Contents |
|---|---|
| [`docs/how-it-works.md`](docs/how-it-works.md) | **How Mestolo works** (in English): the weekly loop, the shopping list, the pantry estimate |
| [`PIANO.md`](PIANO.md) | Product plan: vision, interface principles, owner decisions, features, tasks |
| [`LEZIONI.md`](LEZIONI.md) | Lessons learned from the prototype and the previous version |
| [`docs/API.md`](docs/API.md) | HTTP API contract |
| [`docs/DECISIONI.md`](docs/DECISIONI.md) | Log of technical decisions |
| [`docs/design.md`](docs/design.md) | Design system and UI guidelines |
| [`docs/CONSEGNA.md`](docs/CONSEGNA.md) | Delivery notes: running, backups, what is verified, known limits |
| [`docs/STATO.md`](docs/STATO.md) | Task status and open follow-ups |
| [`CLAUDE.md`](CLAUDE.md) | Rules for the coding agents that develop the project |

## Known limitations

- **One user, no login.** It is meant for a trusted home network (see the warning above).
- **Third-party integrations are verified only against fakes.** Open Food Facts and Bring! have only been tested with fake servers and clients. The Bring! integration relies on an unofficial library (`bring-api`) and may break if Bring! changes its API.
- **Recipe import depends on the sites' markup.** If a site changes its markup, import quality can drop until a fixture and a fix are added.
- **First week**: with an empty pantry, "Check before you go" is longer (about 15 items with the demo data), because the app does not know yet what you have. From the second week it settles at 4–7 items.
- **Phone features** (camera, wake lock, timer sound and vibration, installation) were verified in Chromium with a Pixel 7 profile, not on a physical device.

More details are in [`docs/CONSEGNA.md`](docs/CONSEGNA.md) §6 and in [`docs/BLOCCATI.md`](docs/BLOCCATI.md).

## Contributing

Issues and pull requests are welcome. Before opening a pull request:

1. read the interface principles in [`PIANO.md`](PIANO.md) §1: every new button, field or question must serve an existing flow and respect the tap budget;
2. keep business logic in `app/domain/` as pure functions with type hints (`mypy --strict` must pass);
3. add an Alembic migration for every schema change;
4. put every UI string in `frontend/src/locales/{it,en}/` and never hard-code it;
5. update [`docs/API.md`](docs/API.md) when you change an API contract;
6. make sure `make lint test` passes, plus `make e2e` if you touched the UI.

Most of Mestolo was developed by AI coding agents (Claude Code) following the workflow in [`CLAUDE.md`](CLAUDE.md): one task per branch, a fresh verifier after every wave of tasks, and an end-to-end acceptance test with a tap count.

## Acknowledgements

- [Open Food Facts](https://world.openfoodfacts.org/) for the open product database behind barcode lookups.
- [recipe-scrapers](https://github.com/hhursev/recipe-scrapers) for recipe extraction.
- [bring-api](https://github.com/miaucl/bring-api) for the unofficial Bring! client.
- [ZXing](https://github.com/zxing-js/library) for barcode reading in the browser.

Mestolo is not affiliated with Bring!, Open Food Facts or any of the recipe sites it can import from.

## License

No license has been chosen yet. Until one is added, all rights are reserved by the author.
