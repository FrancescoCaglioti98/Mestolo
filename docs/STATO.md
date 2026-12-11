# Stato dei lavori — Mestolo v3

Ultimo aggiornamento: 2026-12-11 · ondata 1 verificata; ondata 2 in corso (T03, T05, T06)

Fonte di verità per l'orchestratore (`CLAUDE.md`, "Ripresa e parallelismo"), insieme ai branch `task/*`. Si modifica **con sostituzioni mirate** (una riga per volta) e si controlla il diff prima del commit.

**Stati**: `da fare` · `in corso` · `consegnato` · `mergiato` · `bloccato` · `fermo per dipendenza (<ID>)`

## Task

Una riga per ogni task di `PIANO.md` §8, in ordine di ondata.

| ID | Titolo | Ondata | Dipendenze | Stato | Branch | Note |
|---|---|---|---|---|---|---|
| T01 | Scaffold | 1 | — | mergiato | `task/T01-scaffold` | merge `07f6f75`: `make lint test` verde sul branch e su `main` (pytest 13, Vitest 37); `make lint test` verde; proxy `/api` di `make dev` verificato con una chiamata reale (porte 18100/18101). Vedi `docs/pr/T01.md` |
| T03 | Harness E2E e flow_check | 2 | T01 | in corso | `task/T03-e2e-harness` | |
| T05 | Database e modello | 2 | T01 | in corso | `task/T05-database` | |
| T06 | Catalogo ingredienti v3 | 2 | T01 | in corso | `task/T06-catalogo` | |
| T02 | Docker e CI locale | 3 | T01, T03 | da fare | | |
| T04 | Design system e shell | 3 | T01, T03 | da fare | | |
| T07 | Parser tollerante e sezioni | 3 | T06 | da fare | | |
| T08 | Porzioni e quantità | 3 | T06 | da fare | | |
| T30 | Stima della dispensa: dominio | 3 | T06 | da fare | | |
| T10 | API ricette | 4 | T05, T07, T08 | da fare | | |
| T24 | Proponimi: dominio | 4 | T01 | da fare | | |
| T40 | Lista della spesa: dominio | 4 | T30, T08, T07 | da fare | | |
| T11 | UI ricettario | 5 | T10, T04 | da fare | | |
| T20 | API del piano e avanzi | 5 | T10, T05 | da fare | | |
| T12 | Import da link | 6 | T10, T11 | da fare | | |
| T21 | UI del piano | 6 | T20, T11, T04 | da fare | | |
| T31 | Dispensa: API e pagina | 6 | T30, T20, T05, T04 | da fare | | |
| T23 | Voglie | 7 | T20, T21, T10, T31 | da fare | | |
| T41 | Lista della spesa: API e UI | 7 | T40, T31, T21 | da fare | | |
| T50 | Card dei pasti e valutazioni | 7 | T20, T31, T21 | da fare | | |
| T25 | Proponimi: API e UI | 8 | T24, T21, T23 | da fare | | |
| T32 | Codice a barre | 8 | T31 | da fare | | |
| T43 | Bring! | 8 | T41 | da fare | | |
| T52 | Modalità cottura | 8 | T11, T08, T50 | da fare | | |
| T51 | Home "Oggi" | 9 | T50, T41, T31 | da fare | | |
| T53 | Dati di esempio | 9 | T25, T41, T50 | da fare | | |
| T60 | Settimana tipo e rifinitura | 10 | tutti gli altri task | da fare | | |

## FIX

| ID | Origine | Problema | Stato | Branch |
|---|---|---|---|---|

## Verifiche di ondata

| Ondata | Inizio | Fine | Esito | Note |
|---|---|---|---|---|
| 1 | `81f6529` | `5a20ea1` | superata, nessun FIX | `make lint test` verde (pytest 13, Vitest 37); CA di T01 tutti con prova; proxy `/api` riverificato dal verificatore. Da coprire con T03: E2E della pagina iniziale contro il backend vero |

## Da fare scoperti

<!-- Lavoro necessario fuori dallo scope di un task: una riga in fondo, con il task che l'ha scoperto. -->

## Note per gli agenti

<!-- Una riga in fondo per nota, con il task che la scrive. -->
- (T01) **Porte**: `make dev` legge `MESTOLO_DEV_API_PORT` e `MESTOLO_DEV_WEB_PORT` (default 8000/5173 di `PIANO.md` §7); usa sempre il tuo blocco, es. `MESTOLO_DEV_API_PORT=18s00 MESTOLO_DEV_WEB_PORT=18s01 make dev`. Per fermarlo: SIGTERM al PID di `scripts/dev.py` (ferma anche uvicorn e Vite).
- (T01) `make e2e`, `make flow-check`, `make build`, `make build-multiarch`, `make ci` e `make seed-demo` **escono con errore** e dicono quale task li porta (T03, T02, T53): chi li implementa sostituisce il target.
- (T01) **T02**: aggiungere `static_dir` a `app/config.py` e montare la SPA in `create_app()` (`app/main.py`) **dopo** i router API; aggiungere `.env.example` (§7).
- (T01) **T03**: aggiungere a `frontend/package.json` gli script `e2e` / `e2e:install` e `tsc -p tsconfig.e2e.json --noEmit` allo script `typecheck` (tolti perché i file non esistono ancora); `@playwright/test` 1.65.2 è già nelle devDependencies e nel lock. Per `flow_check`: `mypy_path` e `pythonpath` di `backend/pyproject.toml`.
- (T01) **T04**: `src/app/AppLayout.tsx` è un layout minimo da sostituire con l'`AppShell`; `tailwind.config.ts` e `src/index.css` non hanno ancora i token (vanno ripresi da riuso/04). Finché nessuna feature dichiara la route `/`, `buildRoutes` mostra `src/app/StartPage.tsx`; quando una feature la dichiara, la pagina iniziale sparisce da sola (si può cancellare con il suo test).
- (T01) **T05**: `db.py`, `migrations.py`, Alembic e `app/hooks/database.py` (hook `db.migrate`, priorità 10) non ci sono; in `backend/tests/conftest.py` vanno aggiunte le fixture `engine`/`session` e il reset dell'engine in `_isolated_data_dir`.
- (T01) **T12**: `import_allowed_hosts` in `app/config.py`, la guardia `_no_real_dns` in `conftest.py` e il default `MESTOLO_IMPORT_ALLOWED_HOSTS` in `scripts/dev.py` (riuso/02) arrivano con l'import. `recipe-scrapers`, `beautifulsoup4` e `pillow` sono già in `pyproject.toml`/`uv.lock`.
- (T01) Errori dell'API: codici + parametri nel formato di `docs/API.md` ("Convenzioni"); i testi li traduce il client.
