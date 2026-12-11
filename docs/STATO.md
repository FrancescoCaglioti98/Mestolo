# Stato dei lavori — Mestolo v3

Ultimo aggiornamento: 2026-12-11 · ondata 3: T07 mergiato; T02, T04, T08, T30 in corso

Fonte di verità per l'orchestratore (`CLAUDE.md`, "Ripresa e parallelismo"), insieme ai branch `task/*`. Si modifica **con sostituzioni mirate** (una riga per volta) e si controlla il diff prima del commit.

**Stati**: `da fare` · `in corso` · `consegnato` · `mergiato` · `bloccato` · `fermo per dipendenza (<ID>)`

## Task

Una riga per ogni task di `PIANO.md` §8, in ordine di ondata.

| ID | Titolo | Ondata | Dipendenze | Stato | Branch | Note |
|---|---|---|---|---|---|---|
| T01 | Scaffold | 1 | — | mergiato | `task/T01-scaffold` | merge `07f6f75`: `make lint test` verde sul branch e su `main` (pytest 13, Vitest 37); `make lint test` verde; proxy `/api` di `make dev` verificato con una chiamata reale (porte 18100/18101). Vedi `docs/pr/T01.md` |
| T03 | Harness E2E e flow_check | 2 | T01 | mergiato | `task/T03-e2e-harness` | merge `1ff53c2`: `make lint test e2e` verdi sul branch e su `main` (pytest 26, Vitest 46, E2E 16). Vedi `docs/pr/T03.md` |
| T05 | Database e modello | 2 | T01 | mergiato | `task/T05-database` | merge `ae7bfa4`: `make lint test e2e` verdi sul branch e su `main` (pytest 210, Vitest 46, E2E 16). Vedi `docs/pr/T05.md` |
| T06 | Catalogo ingredienti v3 | 2 | T01 | mergiato | `task/T06-catalogo` | merge `7aeb4a8`: `make lint test` verdi sul branch e su `main` (pytest 178, Vitest 46). Vedi `docs/pr/T06.md` |
| T02 | Docker e CI locale | 3 | T01, T03 | consegnato | `task/T02-docker` | `make ci` verde sul branch (pytest 280, Vitest 46, E2E 16, `flow_check` contro il container); `docker compose up`, deep link e dati dopo il riavvio provati davvero; `make build-multiarch` verde. `.env.example` negato dall'ambiente: testo in `docs/pr/T02.md`, lo crea il proprietario. Vedi `docs/pr/T02.md` |
| T04 | Design system e shell | 3 | T01, T03 | consegnato | `task/T04-design-shell` | `make lint test` (pytest 417, Vitest 120) e `make e2e` (24 passati) verdi dopo `git merge main`; nuova API `GET/PATCH /api/settings`. Vedi `docs/pr/T04.md` |
| T07 | Parser tollerante e sezioni | 3 | T06 | mergiato | `task/T07-parser` | merge `700a0bd`: `make lint test` verdi sul branch e su `main` (fixture parser 340/352 = 96,6%). Vedi `docs/pr/T07.md` |
| T08 | Porzioni e quantità | 3 | T06 | in corso | `task/T08-porzioni` | |
| T30 | Stima della dispensa: dominio | 3 | T06 | in corso | `task/T30-dispensa-dominio` | |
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
| FIX-1 | T06 | `backend/app/domain/catalog.py` ~r. 408: una voce `stock_candidate: true` con `usual_package: null` passa la validazione (si controlla la chiave, non il valore) | consegnato | `task/FIX-1-catalogo-usual-package`

## Verifiche di ondata

| Ondata | Inizio | Fine | Esito | Note |
|---|---|---|---|---|
| 1 | `81f6529` | `5a20ea1` | superata, nessun FIX | `make lint test` verde (pytest 13, Vitest 37); CA di T01 tutti con prova; proxy `/api` riverificato dal verificatore. Da coprire con T03: E2E della pagina iniziale contro il backend vero |
| 2 | `5c8c221` | `22f07e0` | 1 problema → FIX-1 | `make lint test` (pytest 210→211, Vitest 46), `make e2e` 16, `flow-check` contro `make dev` 1 ok / 13 saltati; CA di T03, T05, T06 con prova; test del verificatore `02e886d` mergiato (reparti catalogo = reparti DB)

## Da fare scoperti

<!-- Lavoro necessario fuori dallo scope di un task: una riga in fondo, con il task che l'ha scoperto. -->
- (T05) **T06**: i reparti del catalogo devono essere quelli di `DEFAULT_AISLES` (`app/models/shopping.py`); la validazione del catalogo può importarli o confrontarsi con loro in un test. Una voce a mano o un reparto spostato con un reparto sconosciuto viola la FK su `aisle.key`.
- (T05) **T02**: l'immagine deve contenere `backend/alembic.ini` e `backend/alembic/` (`.dockerignore` a lista di permessi), altrimenti nel container il DB non si crea (Lezioni §4).
- (T06) **Acqua** (`water`): le righe "acqua" delle ricette sono riconosciute ma l'acqua del rubinetto non si compra né si stima. T40 (lista) e T31 (dispensa) devono escluderla (es. una costante `NEVER_SHOPPED = {"water"}` in `app/domain/shopping.py`); nel catalogo non è più `stock_candidate` (lo era nella v2 come `staple_candidate`).
- (T02) **Proprietario**: creare `.env.example` nella radice (PIANO.md §7) con il testo di `docs/pr/T02.md`: l'ambiente degli agenti nega la scrittura dei file `.env*`.
- (T07) **Catalogo** (T06): sinonimi mancanti che il parser tollerante sbaglia (righe "known miss" di `tests/fixtures/parser_lines.yaml`): "pepperoni" → `salami`, "cannelloni" → `pasta`, "crema di latte" → `cream`, "salsa di pesce" → `fish_sauce`, "chili oil" → `chili_oil`, "cured ham" → `prosciutto_crudo`, "bologna" → `mortadella`; nessuna voce per polpette e pasta di curry. Cambiando il catalogo la ri-analisi parte da sola all'avvio; aggiornare le attese della fixture.
- (T04) **T10/T20**: usare `MAX_SERVINGS` (`app/domain/limits.py`, 99) come massimo di `?servings=N` e di persone/porzioni di un pasto, e `household_size` delle impostazioni come default di `meal_slot.people` (oggi la costante limita solo `household_size`).
- (T04) **T43**: la riga della lista di Bring! nel menu impostazioni è un campo di testo (nome della lista); con il client Bring! si può sostituire con una scelta tra le liste dell'account (stesso `PATCH /api/settings` con `bring_list`).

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
- (T03) **E2E**: `MESTOLO_E2E_PORT=18s00 MESTOLO_E2E_FIXTURE_PORT=18s01 make e2e`. Ogni spec importa `test`/`expect` da `e2e/support/test.ts` (mai da `@playwright/test`) e va **registrata** in `e2e/support/data-registry.ts` con le sue settimane (lunedì) e i suoi nomi, anche se di sola lettura: altrimenti la suite non parte. Per i giorni: `setToday(page, specData.weeks[0]!)` prima di `openApp`, poi `advanceDays`. Test che cambiano dati: tag `@flow` nel titolo (solo mobile). Testi attesi con `t('<ns>:<chiave>')` di `e2e/support/i18n.ts`.
- (T03) **flow_check**: ogni task aggiunge `scripts/flow_check/flow_steps/t<ID>_<tema>.py` con `CHECKS` sui passi della tabella `STEPS` di `flowlib.py` (il task deve essere tra quelli del passo) e aggiorna i conteggi di `test_green_against_the_real_backend` in `backend/tests/test_flow_check.py`. Uso: `MESTOLO_FLOW_BASE_URL=http://127.0.0.1:<porta web di make dev> make flow-check`.
- (T03) **T02**: in `scripts/e2e_server.py` togliere `vite preview` e far ascoltare uvicorn su `MESTOLO_E2E_PORT` con `MESTOLO_STATIC_DIR=frontend/dist`; in `backend/tests/test_flow_check.py` sostituire il server di comodo `_front_handler` di `live_backend` con `MESTOLO_STATIC_DIR` (cartella con `index.html`). La pagina sonda delle fixture `example-recipe.html` esiste già (per `scripts/ci_container.py`).
- (T03) **T04**: quando arriva il `Toast`, copiare `riuso/03-harness-e2e/frontend/e2e/support/toast.ts` (cerca i toast nella regione delle notifiche, evita i doppioni della regione nascosta di Radix). Se la pagina iniziale cambia, aggiornare `e2e/smoke.spec.ts` (oggi verifica `common:start.*` e `data-testid="backend-status"`).
- (T03) **T60** (passo 12): usare la fixture `taps` (`taps.moment`, `taps.tap`, `taps.type`, `taps.navigate` per le voci di navigazione, poi `taps.expectWithinBudget()`): un clic fatto senza il contatore fa fallire il test.
- (T05) **Nuova migrazione**: modifica il modello in `app/models/`, poi in `backend/`, con `MESTOLO_DATA_DIR` su una cartella temporanea: `uv run alembic upgrade head` e `uv run alembic revision --autogenerate --rev-id 00NN -m "..."`; rileggi il file e lancia `make test`. `tests/test_migrations.py` prova da solo upgrade → downgrade -1 → upgrade per ogni revisione e "modelli = migrazioni". Se la migrazione ricostruisce `recipe` o `recipe_ingredient` in batch, mettila dentro `recipe_fts_triggers_suspended(op.get_bind())` (`app/migrations.py`). Una colonna nuova va anche in `EXPECTED_COLUMNS` di `tests/test_db.py` e deve servire a un flusso di `PIANO.md` (§9 punto 8). Con due branch che aggiungono una migrazione, il secondo la rinumera sulla nuova head (test "una sola head").
- (T05) **Fixture**: `engine` (DB temporaneo del test, migrato alla head), `session` (`Session` su quel DB), `client` (app vera avviata: l'hook `db.migrate` crea il DB). Ogni test ha la sua cartella dati; `_isolated_data_dir` svuota le cache di impostazioni ed engine.
- (T05) **Sessione nelle API**: `from app.db import SessionDep` e un parametro `session: SessionDep` nella rotta (una sessione per richiesta). Datetime solo con fuso (`app.models.base.utcnow()`): un datetime naive fa fallire il commit.
- (T05) **T10**: scrivere `recipe_ingredient.catalog_terms` (nomi e sinonimi it/en della voce del catalogo, separati da spazi; `""` se non riconosciuta) a ogni salvataggio di una riga; la ricerca è `SELECT rowid FROM recipe_fts WHERE recipe_fts MATCH ?` con termini a prefisso (`zucchin*`), colonne `title`, `tags`, `ingredients`, `ingredient_names`. Eliminando una ricetta righe, passaggi e valutazioni spariscono da soli; gli slot che la usavano restano con `recipe_id` nullo: riportarli a `empty` è del servizio (§4.1). **T07**: l'hook di ri-analisi (priorità 25) riscrive anche `catalog_terms`.
- (T05) **Impostazioni**: `read_settings(session)` / `update_settings(session, household_size=2)` di `app/services/settings.py`; nuove chiavi solo come campi di `AppSettings` (tipo + default). `pantry_product.margin` e `meal_slot.people`/`servings` non hanno default: li imposta il servizio (T31 con `INITIAL_MARGIN`, T20 con `household_size`).
- (T06) **Catalogo**: `from app.services.catalog import get_catalog` (cache, caricato dall'hook `catalog.load`); il dominio riceve un `Catalog` come argomento (`app.domain.catalog`): `catalog.get(id)`, `catalog.lookup(testo)` (esatto dopo `normalize`), `catalog.search(q, limit)`, `catalog.terms` (termine normalizzato → id, per l'indice "frase più lunga" di T07), `catalog.version` (`compute_version`, per l'hook di ri-analisi di T07, priorità 25). Altre funzioni pure: `normalize`, `unify_apostrophes`. `IngredientId` è in `app/domain/types.py` (T07 ci aggiunge `ParsedLine`). Nei test: `get_catalog()` (niente fixture in `conftest.py`) o un catalogo finto con `parse_catalog({...})` (vedi `entry()` in `tests/test_catalog_validation.py`).
- (T06) **Campi di `Ingredient`** (dataclass immutabile): `id, name_it, name_en, synonyms_it, synonyms_en, aisle, default_unit, scale_type, kind, shelf_life_days, density_g_per_ml, piece_weight_g, purchase_unit, purchase_unit_g, package_size, usual_package, stock_candidate`. `default_unit` è sempre `g|ml|piece` (`DEFAULT_UNITS`) ed è l'unità del prodotto in dispensa; `usual_package` è `UsualPackage(amount, unit)` con `unit == default_unit`, presente su ogni `stock_candidate`. `UNITS` resta il vocabolario delle unità delle righe (`tbsp`, `tsp`, `pinch`, `clove`, `stalk`, `bunch`, `head`, `pack`…).
- (T06) **T07**: il parser legge "spicchio/spicchi d'aglio" e "costa di sedano" come unità `clove`/`stalk`, ma `garlic` e `celery` hanno ora `default_unit: piece` (1 pezzo = 1 spicchio / 1 costa, `piece_weight_g` 5 e 40): `clove`/`stalk` vanno convertiti in `piece`. Le spezie (`cinnamon`, `cumin`, `oregano`…) sono in `g` con `density_g_per_ml`, le salse (`soy_sauce`…) in `ml`. Generici reinseriti: "olio", "brodo", "dado", "prosciutto", "pesce", "formaggio", "salsa", "lievito", "vino", "curry", "macinato" (elenco in `tests/test_catalog_data.py`); la frase più lunga del catalogo deve vincere ("burro di arachidi", "latte di mandorla", "brodo vegetale", "lievito di birra", "noce moscata").
- (T06) **T08**: i test di riuso/07 usano il catalogo v2: rispetto a quello, `default_unit` di spezie, salse, aglio, sedano, paste pronte e vanillina è cambiato (vedi `docs/DECISIONI.md`, T06) e `coffee` è in `g`. `purchase_unit`/`purchase_unit_g`/`package_size` sono invariati (uova `package_size: 6`).
- (T06) **T30/T31**: `kind` (`fresh|long_life`) e `shelf_life_days` ci sono su ogni voce; `usual_package` su 101 voci (tutte le lunga conservazione comuni e tutte le 29 `stock_candidate`, comprese le uova: 6 pezzi). `milk` ("latte") è UHT a lunga conservazione, `fresh_milk` ("latte fresco") è fresco; burro, parmigiano, grana e pecorino sono `long_life`; i surgelati sono `long_life`.
- (T02) **Docker**: usa sempre tag e progetti tuoi, mai i default: `MESTOLO_IMAGE=mestolo-t0X:latest make build`; `make ci` con `MESTOLO_E2E_PORT=18s00 MESTOLO_E2E_FIXTURE_PORT=18s01 MESTOLO_HOST_PORT=18s04 MESTOLO_CI_IMAGE=mestolo-<id>-ci:latest MESTOLO_CI_PROJECT=mestolo-<id>-ci` (il progetto deve iniziare con `mestolo`; container, volume e immagine si rimuovono da soli). Sulla macchina ci sono `mestolo:latest` e il container `mestolo-mestolo-1` del proprietario: non toccarli. `make build-multiarch` lascia un builder buildx (`MESTOLO_BUILDER`): toglilo con `docker buildx rm <nome>`.
- (T02) **SPA servita da FastAPI** (`app/spa.py`, `MESTOLO_STATIC_DIR`): E2E e immagine usano lo stesso servizio; `vite preview` non c'è più. Una nuova rotta API non serve registrarla da nessuna parte: tutto ciò che sta sotto `/api` non finisce mai nella SPA. **T12**: `docker-compose.yml` e `docker/compose.ci.yml` passano già `MESTOLO_IMPORT_ALLOWED_HOSTS` (in CI `host.docker.internal`); il container raggiunge le pagine fixture dell'host (provato da `scripts/ci_container.py`).
- (T07) **Parser** (`app.domain.ingredient_parser`, contratto in `docs/API.md`, "Parser delle righe"): `parse_line(text, catalog, aliases=..., group=...)` → `LineParse(line: ParsedLine, name, match)`; `parse_ingredients(text, catalog, aliases=...)`; `parse_steps(text)`; `split_sections`/`sections_to_text` per salvare e rimostrare il testo con le sezioni senza perdite. Il dominio non legge il DB: gli alias si passano come `Mapping[str, id | None]` (`app.services.recipe_lines.load_aliases(session)`).
- (T07) **T10**: salvando una riga scrivi `catalog_terms = catalog_terms(catalog, ingredient_id)` (`app.domain.ingredient_parser`); `mapping_source = user` solo per la riga corretta dall'utente. **Alias**: chiave = `LineParse.name` della riga (`ingredient_alias.text`), valore id o `None` ("nessuno"); dopo averne salvato uno chiama `reanalyze_lines(session, get_catalog())` (`app.services.recipe_lines`) e le altre righe `parser` con lo stesso nome si aggiornano (fa il commit). `LineParse.match` (`alias|name|line|fuzzy|None`) può servire all'anteprima di `POST /api/ingredients/parse`.
- (T07) **T12/T40**: le righe non riconosciute hanno `ingredient_id = None` e quantità/unità se lette; aglio e sedano arrivano in `piece` (uno spicchio/una costa = un pezzo), le unità `clove`/`stalk` restano solo su righe non riconosciute o voci in g/ml. Chi cambia le regole del parser incrementa `PARSER_VERSION`: all'avvio l'hook `recipes.reparse` (25) rianalizza le righe `parser` (stato in `setting`, chiave interna `internal.lines_analyzed_with`, non un'impostazione).
- (T04) **Componenti** (`src/components/ui/`, importa da `../../components/ui`): guida completa in `docs/design.md`, tutti visibili su `/design`. `Sheet` = bottom sheet su telefono e pannello a destra su computer (`title` obbligatorio, `trigger` = un `Button`, `footer` per le azioni sempre in vista, `SheetClose` per chiudere da un pulsante); `Dialog` solo per una decisione. `Stepper` per un numero (persone), `ServingsStepper` per le porzioni: massimo predefinito `MAX_SERVINGS` di `src/lib/limits.ts`, uguale al backend.
- (T04) **Toast**: `const { toast } = useToast(); toast({ title: t('...'), tone: 'success' | 'danger', action: { label: t('common:actions.undo'), onClick } })`. Negli E2E cercali con `toast(page, testo)` di `e2e/support/toast.ts`, **mai** con `getByText` (Radix duplica il testo per circa 1 s in una regione nascosta).
- (T04) **Pagine delle sezioni**: `features/{today,plan,recipes,shopping,pantry}/routes.tsx` montano `PlaceholderPage`: chi costruisce la sezione sostituisce l'elemento (stesso percorso, `/` per Oggi) e la riga del test "placeholder" in `src/app/AppShell.test.tsx` e in `e2e/shell.spec.ts` (la sezione non ha più "In arrivo"). Ogni pagina inizia con `PageHeader` (un solo `<h1>`). Un'icona o un'etichetta della barra: `src/app/navigation.ts` e `common:nav.*`.
- (T04) **Impostazioni**: `useSettings()` / `useUpdateSettings()` di `features/settings/api.ts` (chiave `queryKeys.settings`); `bring_available` dice se mostrare ciò che riguarda Bring! (T43: anche il pulsante "Invia a Bring!"). Negli E2E le impostazioni sono globali nel DB condiviso: un test che le cambia è `@flow` e le rimette ai default (`PATCH /api/settings` con `household_size: 1, language: 'it', bring_list: null`) in `afterEach`, come `e2e/shell.spec.ts`.
- (T04) **E2E della shell**: il menu si apre con `page.getByRole('button', { name: t('settings:menu.open'), exact: true })` (su ogni larghezza se ne vede uno solo); la pagina iniziale di T01 (`backend-status`) non esiste più: per provare il backend vero all'avvio aspetta la risposta di `/api/settings`.
