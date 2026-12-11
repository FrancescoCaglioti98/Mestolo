# riuso/ — pezzi salvati dalla v2

Codice della v2 di Mestolo **mergiato su `main`, verificato e con test verdi** (ultima esecuzione su `main` `5276aa4`, 2026-12-11: 4454 pytest, 377 Vitest, 134 E2E). È stato copiato qui così com'era. Ogni pezzo è stato scelto perché è utile alla v3 e non dipende da allergie, diete, compatibilità o AI, oppure perché se ne stacca togliendo le parti indicate sotto.

**Come si usa**
- È un **archivio di sola lettura**: non si importa e non si modifica. Il task v3 indicato **copia** i file nella posizione giusta (i percorsi qui dentro ricalcano quelli del repository: `riuso/05-import-link/backend/app/...` → `backend/app/...`), poi toglie e cambia ciò che è scritto sotto, e fa passare i test.
- I test copiati sono test **della v2**. Dipendono dal catalogo, dai tipi e dai modelli della v2: vanno adattati, non ricopiati alla cieca. Un test che verificava una regola di sicurezza alimentare si **cancella**, non si adatta.
- I numeri di riga si riferiscono ai file copiati qui.
- Nel dubbio il task riscrive: un pezzo piccolo riscritto è meglio di uno trascinato con la logica vecchia.

| Pezzo | Cosa | Task v3 |
|---|---|---|
| 01-docker | Immagine, entrypoint, compose, servizio della SPA, CI in locale | T02 |
| 02-scaffold-backend | App FastAPI, hook di avvio, config, DB, Alembic, Makefile, versioni fissate | T01, T05 |
| 03-harness-e2e | Playwright, supporto E2E, `flow_check` | T03 |
| 04-frontend-base | Configurazione, shell, componenti UI, i18n, versioni fissate, `design.md` | T01, T04 |
| 05-import-link | Import di una ricetta da un URL, con fixture HTML | T12 |
| 06-parser-catalogo | Parser delle righe-ingrediente (parte quantità e sezioni), catalogo YAML, fixture | T06, T07 |
| 07-porzioni-spesa | Scalatura delle porzioni, aggregazione e unità d'acquisto, formattazione | T08, T40 (e T11, T52 per `recipeText.ts`) |

---

## 01-docker → T02

**Cosa fa.** Immagine a tre stadi (build della SPA con Node, `uv sync --frozen --no-dev`, runtime Python slim come uid 1000, healthcheck con urllib), entrypoint che da root crea e assegna `/data` e scende di privilegi con `setpriv`, compose con porta host da variabile, servizio della SPA da FastAPI con fallback a `index.html` (mai per `/api/*`), CI in locale contro il container appena costruito.

**File**: `Dockerfile`, `docker/entrypoint.sh`, `docker-compose.yml`, `docker/compose.ci.yml`, `.dockerignore` (lista di permessi), `backend/app/spa.py`, `scripts/ci_container.py`.
**Test**: `backend/tests/test_spa.py` (17, generici), `backend/tests/test_ci_container.py` (19, runner finto, nessuna chiamata a Docker; l'ultimo è saltato perché il workflow GitHub non esiste).
**Dipendenze**: Docker con buildx per `build-multiarch`; immagini `node:22-slim`, `python:3.12.16-slim-trixie`.

**Togliere o cambiare per la v3**
- `docker-compose.yml`: il blocco Ollama commentato (righe 42–55); `MESTOLO_IMPORT_ALLOWED_HOSTS` (23–26) si tiene, serve all'import da link.
- `docker/compose.ci.yml`: `AI_PROVIDER: none` (riga 24) e il commento sulle chiavi AI e Bring! (riga 7).
- `Dockerfile` riga 55 controlla `head_revision()` a build time: tenerlo (l'immagine deve contenere `alembic.ini` e `alembic/`, Lezioni §4).
- `scripts/ci_container.py` riga 47 (`PROBE_PAGE = "example-recipe.html"`) usa una fixture d'import: tenerlo se T12 è mergiato, altrimenti saltare il passo.
- Il workflow GitHub non c'è (scrittura negata agli agenti): se serve, lo crea il proprietario.

---

## 02-scaffold-backend → T01, T05

**Cosa fa.** `create_app()` che monta da solo ogni router di `app/api/` e importa `app/hooks/`; registro di hook di avvio con priorità (`lifecycle.py`); impostazioni da variabili `MESTOLO_*` (`config.py`); engine SQLite con WAL, `foreign_keys=ON`, `busy_timeout` e `SessionDep` (`db.py`); helper di migrazione Alembic (`migrations.py`), `env.py` che spegne le FK durante le migrazioni e fa `foreign_key_check` alla fine; `models/__init__.py` che importa ogni modulo di tabelle e fissa la naming convention dei vincoli (serve alle migrazioni batch di SQLite); `models/base.py` con `UTCDateTime` (datetime naive rifiutati) e `json_list_column()` (`MutableList`).

**File**: `backend/pyproject.toml`, `backend/uv.lock`, `backend/.python-version`, `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/script.py.mako`, `backend/app/{__init__,main,lifecycle,config,db,migrations}.py`, `backend/app/api/{__init__,health}.py`, `backend/app/hooks/{__init__,database}.py`, `backend/app/models/{__init__,base}.py`, `Makefile`, `scripts/dev.py`, `.pre-commit-config.yaml`, `.gitignore`.
**Test**: `test_health.py`, `test_config.py`, `test_app_assembly.py` (generici); `conftest.py` (fixture con DB temporaneo per test); `test_migrations.py` (**da riscrivere**, vedi sotto).
**Versioni** (hanno funzionato insieme): Python 3.12, uv 0.9.26, fastapi 0.166.0, uvicorn 0.56.0, sqlmodel 0.0.50, alembic 1.20.1, pydantic-settings 2.16.4, httpx2 2.18.1 (client dei test: con `httpx` FastAPI dà un avviso trattato come errore), pytest 9.2.0, hypothesis 6.170.36, mypy 2.4.1, ruff 0.17.6, coverage 7.18.0.

**Togliere o cambiare per la v3**
- `pyproject.toml`: togliere `extruct` (serviva solo ai controlli di sicurezza dell'import); tenere `recipe-scrapers==15.14.0`, `beautifulsoup4==4.15.0`, `pillow==13.0.0` per T12; aggiungere `bring-api` con T43. Rigenerare `uv.lock`.
- `config.py`: togliere `auto_backup` (righe 28–29); `import_allowed_hosts` (30–33) resta per T12.
- `hooks/database.py`: tenere solo l'hook `db.migrate` (righe 12–15); togliere il profilo "Io" (riga 9 e 18–49).
- `migrations.py`: le parti FTS (righe 28–32 e 58–95, `recipe_fts_triggers_suspended`) servono se T05 usa FTS5 sulle ricette (sì, §4.1 di `PIANO.md`): adattarle alle nuove colonne.
- `db.py` e `lifecycle.py`: aggiornare i docstring che citano `Person`, catalogo e "Io".
- `conftest.py`: togliere `MESTOLO_AUTO_BACKUP` (riga 36) e `AI_ENVIRONMENT` (45–54); tenere il proxy morto di `_no_real_ai` (63–73) rinominandolo `_no_real_network`; `_no_real_dns` (103–124) importa `app.services.url_fetch`: va tenuto solo quando T12 porta quel modulo.
- `test_migrations.py`: cita tabelle, reparti e FTS della v2 (righe 31, 77–112, 192–220). Tenere solo i test generici: una sola head, upgrade idempotente, `upgrade → downgrade -1 → upgrade` per ogni revisione, downgrade fino a base, modelli = migrazioni, ogni colonna datetime in UTC, upgrade da CLI.
- `test_app_assembly.py`: i nomi di hook "catalog.load" e "owner.create" (righe 82–100, 143–145) sono solo stringhe di esempio: rinominarli.
- `Makefile`: togliere i target `coverage-*` (righe 67–133, e dalla riga 59), `catalog-review` (154–155) e il vecchio `seed-demo` (215–218); aggiungere la cancellazione di `backend/.hypothesis/` a `test-backend`.
- **Non** copiare le migrazioni della v2: la v3 parte da uno schema nuovo.

---

## 03-harness-e2e → T03

**Cosa fa.** Playwright con progetti mobile (Pixel 7, 390×844) e desktop (1440×900), `workers: 1`, server dedicato (`scripts/e2e_server.py`: build della SPA + uvicorn con cartella dati ricreata a ogni esecuzione) e server statico per le fixture d'import; `support/test.ts` blocca ogni richiesta del browser verso host esterni e fornisce `captureScreenshot`; `support/navigation.ts` con `openApp` e `navigateByLink` (navigazione lato client con controllo che la pagina non si ricarichi); `support/toast.ts` (i toast di Radix duplicano il testo in una regione nascosta per circa 1 s: cercarli con questo helper); `smoke.spec.ts` e `network-isolation.spec.ts` (verificano l'harness stesso). `scripts/flow_check`: libreria in sola libreria standard che ripercorre il test di accettazione via API contro un'istanza viva (anche il container), con un file di passi per task.

**File**: `frontend/playwright.config.ts`, `frontend/tsconfig.e2e.json`, `frontend/e2e/support/{test,env,global-setup,i18n,toast,navigation}.ts`, `frontend/e2e/{smoke,network-isolation}.spec.ts`, `scripts/e2e_server.py`, `scripts/flow_check/{__main__.py,flowlib.py,flow_steps/__init__.py,flow_steps/t07_preflight.py}`.
**Test**: `backend/tests/test_flow_check.py` (esegue `flow_check` contro un backend vero in processo).
**Versioni**: `@playwright/test` 1.65.2, solo Chromium.

**Togliere o cambiare per la v3**
- `scripts/e2e_server.py`: togliere `FakeOllama` (righe 30, 43–45, 111–112, 137) e le variabili AI (68–70, 79–82). Non copiare `fake_ollama.py` (non è qui).
- `flowlib.py`: la tabella `STEPS` (righe 46–69) è il test di accettazione della v2 (allergie, compatibilità): sostituirla con i passi di `PIANO.md` §6.
- `flow_steps/t07_preflight.py`: il controllo dello "stato dell'AI" va tolto.
- `test_flow_check.py`: adattare il numero di passi (riga 195), gli ID ammessi (riga 203) e `live_backend` (232–245: catalogo, persone, host d'import).
- `smoke.spec.ts`: usa la pagina `/status` e testi `status:*` della v2: adattarlo alla shell della v3.
- Aggiungere: l'helper che **conta i tocchi** (passo 12 di §6), l'uso di `page.clock` e il registro dei dati per spec (`support/data-registry.ts`), che nella v2 mancavano (Lezioni §5).
- Non sono stati salvati gli helper `shopping.ts` e `staples.ts` (legati alla lista della v2).

---

## 04-frontend-base → T01, T04

**Cosa fa.** Configurazione completa del frontend (Vite con porte da variabile e proxy `/api`, TypeScript strict, Tailwind con token e tema chiaro/scuro, eslint con la regola `no-literal-ui-text` che vieta testi hardcoded nel JSX); shell dell'app (`src/app/`: `AppShell` con barra in basso su telefono e laterale su computer, router, raccolta automatica delle route di ogni feature con `import.meta.glob`, `queryClient`, pagina 404); componenti UI (`Button`, `Card`, `Chip`, `Dialog`, `Sheet` — bottom sheet su telefono, pannello su computer —, `Tabs`, `Toast`, `EmptyState`, `Skeleton`, `Switch`, `Input`, `ServingsStepper`, `PageHeader`) con i loro test; `lib/api.ts`, `lib/cn.ts`, `lib/i18n.ts` (namespace per feature caricati in automatico), `lib/queryKeys.ts`; test di contrasto WCAG dei token; `docs/design.md`.

**File**: `frontend/package.json`, `frontend/package-lock.json`, `frontend/index.html`, `frontend/{vite.config.ts,tsconfig*.json,postcss.config.js,tailwind.config.ts,eslint.config.js}`, `frontend/eslint-rules/`, `frontend/src/{main.tsx,index.css}`, `frontend/src/styles/tokens.test.ts`, `frontend/src/app/`, `frontend/src/components/ui/`, `frontend/src/lib/{api,cn,i18n,queryKeys}.ts` (+ test), `frontend/src/test/{render.tsx,setup.ts}`, `frontend/src/locales/{it,en}/common.json`, `docs/design.md`.
**Versioni**: Node 22, React 18.3.1, react-router-dom 6.30.6, @tanstack/react-query 5.108.7, i18next 27.2.11, react-i18next 18.0.3, Radix (dialog 1.3.4, slot 1.5.3, tabs 1.2.4, toast 1.3.4), lucide-react 1.89.0, clsx 2.1.1, tailwind-merge 2.6.2, vite 8.4.2, @vitejs/plugin-react 6.3.1, vitest 5.1.2, jsdom 29.1.1 (≥ 30 chiede Node ≥ 22.22.2), typescript 6.0.3 (typescript-eslint 8.75 non supporta TS ≥ 6.1), eslint 10.16.0, tailwindcss 3.4.19.

**Togliere o cambiare per la v3**
- `src/lib/queryKeys.ts`: togliere i prefissi `ai`, `people`, `mapping`, `ingredients` (righe 19–23) e `COMPATIBILITY_PREFIXES`/`invalidateCompatibility` (26–49), con i test relativi (`queryKeys.test.ts` 31–60); aggiungere i prefissi `pantry` e `today` e l'helper `invalidateKitchen` (`PIANO.md` §2).
- `src/app/navigation.ts`: togliere la sezione `people` (righe 8, 12, 33); le voci diventano Oggi · Piano · Ricette · Spesa · Dispensa, più il menu impostazioni.
- `src/app/App.tsx`: importa `features/settings/SavedLanguage` (riga 6), che non è stato salvato: togliere o riscrivere con le impostazioni della v3.
- `src/app/AppShell.test.tsx`: aggiornare le sezioni elencate (righe 28, 66–68).
- `src/lib/i18n.ts`: aggiornare i commenti su `SavedLanguage` (40–44).
- `locales/*/common.json`: togliere `nav.people` (riga 13) e le chiavi di feature della v2; tenere `nav`, `actions`, `toast`, `servings`, `notFound`, `placeholder` e le unità.
- `components/ui/Chip.tsx`: i commenti alle righe 6–7 e 30 citano la compatibilità (il codice è generico).
- `components/ui/ServingsStepper.tsx`: il massimo predefinito è 99, il backend ammetteva 100: allinearli.
- `docs/design.md`: togliere "Funzioni AI" (righe 71–74), "Compatibilità" (75–86) e "Piano" (87–94); correggere la riga 98 (`/people`).
- **Non** salvati: `src/lib/types.ts` (solo persone, allergeni e compatibilità) e tutte le feature della v2.

---

## 05-import-link → T12

**Cosa fa.** `import_from_url` (servizio, righe 960–982): fetch sicuro (`url_fetch.py`: DNS fissato sull'indirizzo risolto, IP privati rifiutati salvo host ammessi, al massimo 5 redirect, 5 MB, timeout 10 s per operazione e 20 s in tutto) → decodifica (`UnicodeDammit`) → `recipe-scrapers` in wild mode → ingredienti e passaggi letti dai valori schema.org grezzi (le `HowToSection` diventano nomi di sezione, mai passaggi) → **recupero delle sezioni** dalle intestazioni HTML con selettori per sito, accettato solo se coerente (`assign_sections`) → **pulizia dei numeri delle foto** (`span.num-step` su GialloZafferano, regex prudente altrove) → tag ripuliti, porzioni (default 2), tempi, lingua → **immagine scaricata** e convertita in WebP (`recipe_photos.py`), con un token che scade dopo 24 h → **duplicati** sull'URL normalizzato.

**File**: `backend/app/services/url_fetch.py`, `backend/app/domain/recipe_import.py`, `backend/app/services/recipe_import.py`, `backend/app/api/recipe_import.py`, `backend/app/services/recipe_photos.py`, `backend/tests/fixtures/pages/` (7 pagine HTML scritte a mano + `import-photo.png`), `frontend/src/features/recipeImport/` (solo come riferimento per la UI).
**Test**: `test_url_fetch.py` (22), `test_recipe_import_domain.py` (18), `test_recipe_import_extract.py` (11), `test_recipe_import_visible_text.py` (15), `test_recipe_import_api.py` (24), `test_recipe_photos.py` (13).
**Dipendenze**: `recipe-scrapers==15.14.0`, `beautifulsoup4==4.15.0`, `pillow==13.0.0`, `lxml` (transitiva); `extruct==0.18.0` solo per le parti da togliere.

**Togliere o cambiare per la v3**
- **Controlli di sicurezza alimentare** (FIX-4 e FIX-6 della v2: testo nascosto, microdata diversi dal testo visibile), da togliere:
  - servizio, righe 205–517 (un blocco unico: `_AttributeValue`, `_MicrodataItem`, `_MarkedMicrodata`, `_never_shown_node`, `_shown`, `_hides_text`, `_check_unshown_microdata` e simili), `_has_line_itemprop` (798–805), in `extract_recipe` le righe 822–823 e 829–834, in `_schema_steps` le righe 578–579; ogni `_shown(x, m, strict=…)` diventa `(x, m)` (righe 562, 572, 581, 743, 751, 760, 849); gli import di `extruct` (44–46);
  - dominio, righe 256–502 (`attribute_text`, `NEVER_SHOWN_TAGS`, `hiding_style`, `never_shown`, `unshown_line`, `covered_by_lines`).
  - Resta `_Origin` + `visible_text`, che toglie solo i tag HTML veri: è corretto e va tenuto.
- Semplificazioni possibili: `_schema_ingredients` rifiuta la pagina se le voci non sono stringhe (righe 746–750): si può ripiegare su `scraper.ingredients()`; `_ingredient_lines` ignora di proposito `ingredient_groups()` della libreria (766–772): si possono usare.
- Il dominio importa `TextLine` e `sections_to_text` dal parser (riga 36): usare quelli del parser v3 (T07).
- L'API usa `set_photo`, `PhotoOut` e `photo_url` del servizio ricette della v2 (non salvato): sostituirli con quelli di T10 (`set_photo` erano 14 righe).
- `test_recipe_import_api.py`: togliere `_person` (circa riga 312), `test_saved_draft_lines_pass_from_parser_and_engine` (317), `test_saved_import_with_an_unknown_line_is_to_verify` (341) e il parametro `?people=` (284). `test_recipe_import_visible_text.py`: ricontrollare dopo i tagli la proprietà sui microdata (riga 206) e i test di rifiuto rigoroso (279–296).
- Docstring: togliere le frasi sul motore delle restrizioni (servizio 23–25, dominio 21–23, API 3–7).
- **Non** salvati: i 9 file di test avversari dell'import e i test dei controlli sul testo nascosto (verificano tutti la compatibilità per un allergico).

---

## 06-parser-catalogo → T06, T07

**Cosa fa.** Il parser legge una riga-ingrediente it/en (quantità, unità, frazioni, intervalli, parole-numero, unità prima del numero, quantità in coda, peso tra parentesi, q.b., facoltativi, "noce di burro") e le sezioni (`## Nome`, intestazioni con `:`), con round-trip testo ↔ struttura; poi **mappa** il nome su una voce del catalogo con regole prudenti pensate per la sicurezza alimentare. Il catalogo è un YAML di 404 voci (2436 nomi e sinonimi) con validazione all'avvio e hash di versione.

**File**: `backend/app/domain/ingredient_parser.py` (1811 righe), `backend/app/domain/catalog.py`, `backend/app/services/catalog.py` (caricatore YAML che rifiuta le chiavi duplicate), `backend/app/seed/ingredients.yaml`, `backend/app/domain/types.py` (solo come riferimento per `ParsedLine`), `backend/tests/fixtures/parser_lines.yaml` (352 righe).
**Test**: `test_ingredient_parser.py` (70), `test_ingredient_parser_fixture.py` (4), `test_catalog_validation.py` (30).

**Parser: cosa tenere (T07)**
- Pulizia del testo 119–182 (`clean_text`, `_tokens`, `_join`, `name_key`); marcatori q.b., facoltativo, circa e parentesi 385–417; unità, parole-numero, frazioni, intervalli, "noce di burro", quantità in testa e in coda, peso tra parentesi 419–838 (**senza** le liste di descrittori 186–383, da riscrivere larghe); `_split_words` 1156–1180; la parte di `_parse_line` che non mappa 1309–1381; `_round` 1699, `is_measure_only` 1066; sezioni 1703–1811 (`section_header`, `split_sections`, `sections_to_text`, `parse_ingredients`).
- `_index` e `_occurrences` (841–862) sono un indice "frase più lunga" riusabile.
- **Da non tenere** (logica di sicurezza): 928–1063 (`naming_words`, `catalog_phrases_in`, separatori nascosti), `_map_name` 1081–1130 e `_fuzzy` 1133 così come sono (ambiguità, "altro ingrediente", parole in più), `_map_line` 1182–1210, `parse_line` 1213–1255 (doppia lettura), 1258–1300, 1382–1436 (veti), 1458–1697 (analisi delle note), `UnmappedReason` e `LineParse.mentioned` 82–108.
- La mappatura v3 si riscrive (`PIANO.md` §4.3): alias → frase più lunga nel nome → nella riga → fuzzy → non riconosciuto.

**Catalogo: cosa tenere (T06)**
- Campi utili: `id`, `name_it`, `name_en`, `synonyms_it`, `synonyms_en`, `aisle`, `default_unit`, `scale_type`, `density_g_per_ml` (64 voci), `piece_weight_g` (56), `shelf_life_days` (403 su 404), `purchase_unit` (30), `purchase_unit_g` (28), `package_size` (1), `staple_candidate` (14; diventa `stock_candidate`).
- **Da togliere**: `allergens`, `diet_flags`, `family`, `precautionary`, `naturally_lactose_free`, `sources`, i commenti `# PRUDENT`; in `catalog.py` le righe 40–138 (allergeni, flag, famiglie, precauzioni), 145 (`SOURCES`), 536–554 e 568–570 (controlli relativi), il metodo `families()` (289) e quei campi in `Ingredient` e `_canonical`.
- **Da aggiungere**: `kind` (`fresh|long_life`; nessun campo lo diceva: `shelf_life_days` è solo un indizio — circa 198 voci ≤ 30 giorni, 205 oltre —, e `milk` unisce latte fresco e UHT), `usual_package`.
- **Da reinserire**: i termini generici tolti per prudenza nella v2 (intestazione del YAML, righe 27–60): olio, brodo, dado, prosciutto, pesce, curry, panna da cucina, salsa, formaggio, lievito, vino…
- Generici e da tenere: `normalize` (351), `unify_apostrophes` (339), `lookup`, `search` (300), `compute_version` (369), i controlli su chiavi, valori ammessi, numeri positivi, duplicati e collisioni di sinonimi.

**Fixture e test**
- `parser_lines.yaml`: 352 righe, di cui 105 con `id: null` ("non mappare"). Sezioni pulite da tenere così: quantità italiane (83), quantità in coda (8), frazioni (13), q.b. (25), inglese (38), apostrofi (7). Sezioni che codificano "nel dubbio non mappare" e vanno **riscritte** con il risultato tollerante: casi difficili, aggettivi, termini rimossi, avversari, note, voci composte.
- `test_ingredient_parser_fixture.py`: togliere le asserzioni "zero mappature sbagliate" e "almeno N righe non mappate"; soglia v3 ≥ 90% (`PIANO.md` T07).
- `test_ingredient_parser.py`: tenere quantità e unità (righe 400–525), sezioni (631–745) e `clean_text`; il resto (47–398, 527–1016) verifica regole di sicurezza.
- `test_catalog_validation.py`: metà generica (YAML, normalize, versione, ricerca); importa `app.domain.diets` (riga 21), da togliere.
- `types.py`: tenere solo `ParsedLine` senza `traces`; `Restrictions`, `Reason`, `Compatibility` (52–146) non servono.

---

## 07-porzioni-spesa → T08, T40 (T11 e T52 per `recipeText.ts`)

**Cosa fa.**
- `scaling.py` (515 righe, puro, unico import `app.domain.types`): tipi di scalatura `linear|piece|to_taste|sublinear|fixed` (meno che lineare = fattore^0,7), riga senza quantità = q.b., righe non mappate = lineari; `scale_quantity`, `round_quantity` (più vicino o per eccesso), `display_quantity`, `split_amount` (toglie la quantità dal testo, parole it/en), `scale_line(s)`. Arrotondamenti: g/ml a passi di 0,1 (< 1), 0,5 (< 10), 1 (< 50), 5 (< 100), 10 (< 1000), poi 50 e kg/l da 1000; cucchiai a quarti e mezzi; un valore positivo non va mai a 0; tolleranza `EPSILON = 1e-6`.
- `shopping.py` (644 righe): righe della spesa dalle righe scalate, **arrotondamento per eccesso dei soli totali**, normalizzazione delle unità (g↔ml con la densità, pezzi↔g con il peso al pezzo, cucchiai come tali, unità incompatibili in voci separate), **unità d'acquisto** (mazzetti, teste, confezioni di uova), voci non mappate che non spariscono mai, q.b. e pizzico in "controlla di avere", unione delle origini (`from_slots`) quando una voce assorbe l'altra, validazione delle voci a mano.
- Frontend: `quantity.ts` (formattazione di quantità e unità con i18n), `recipeText.ts` (riconosce durate e temperature it/en nel testo dei passaggi: base dei timer della modalità cottura).

**File**: `backend/app/domain/scaling.py`, `backend/app/domain/shopping.py`, `frontend/src/lib/{quantity,recipeText}.ts`.
**Test**: `test_scaling.py` (30), `test_shopping_domain.py` (55), `quantity.test.ts`, `recipeText.test.ts`.

**Togliere o cambiare per la v3**
- `scaling.py`: solo il docstring sulle compatibilità (righe 30–32).
- `shopping.py`: togliere `item_warnings` e `unplaced_reasons` (righe 595–644) e l'import di `Reason` (56), legati ai blocchi del motore; togliere `ItemState`, `_grew`, `carry_over`, `plan_signature`, `default_from_date` (471–547), legati alla lista "generata e rigenerata" della v2 (`week_bounds` si può tenere); riscrivere il punto 3 del docstring (29–30) e il commento alle righe 451–453 (l'unione delle origini serve ad "a cosa serve"). La regola di sezione (`section_of`, 221) va sostituita dalle regole di `PIANO.md` §4.6 (che dipendono dalla dispensa).
- Servono, dal T06/T07 della v3: `catalog.UNITS`, `normalize`, i campi del catalogo `name_it`, `aisle`, `default_unit`, `scale_type`, `density_g_per_ml`, `piece_weight_g`, `purchase_unit`, `purchase_unit_g`, `package_size`, e i tipi `ParsedLine`, `ShoppingLine`, `ShoppingEntry`, `IngredientId`, `SlotId`.
- `test_shopping_domain.py`: tenere le righe 72–365, 482–516, 523–561; togliere quelle su rigenerazione (371–445) e sicurezza (`test_item_warnings…` 470, `test_notes_of_an_absorbed_meal…` 563, `test_unplaced_reasons…` 570). I test usano il catalogo vero (id come `onion`, `basil`, `parmigiano_reggiano`) e `parse_line` della v2: riallinearli al catalogo v3 o passare a un piccolo catalogo finto.
- `quantity.ts`: aggiungere la forma "circa" (nuova chiave i18n); dipende dalle chiavi `common:quantity.*` e `common:units.*`.

---

## Valutati e non salvati

| Pezzo della v2 | Perché no |
|---|---|
| Motore delle restrizioni, persone, mappatura in un tocco, ingredienti personalizzati, layer AI, traduzione | Fuori dalla v3 (Lezioni §2) |
| Generatore del piano (`planner.py`, `plan_generation.py`) | Importa il motore delle restrizioni ed è costruito attorno a "solo ricette compatibili"; Proponimi ha segnali nuovi. I pesi collaudati sono in Lezioni §6.4 |
| Avanzi (`leftovers.py`, 337 righe) | Puro, ma intrecciato con conferme e blocchi del motore; le regole utili sono poche e scritte in Lezioni §6.4: si riscrivono più in fretta |
| Valutazioni (`cook_log.py`) | Costruito sul foglio "L'ho cucinata"; la v3 ha la card in un tocco e i pasti contati in silenzio |
| Dispensa di base (`staples.py`) | Modello "ho / finito" che il proprietario ha scartato; la v3 ha la stima |
| Servizi e API di spesa e piano | Mescolati con compatibilità, rigenerazione e conferme |
| Backup (`backup.py`) | Generico e verificato, ma la v3 non lo prevede (backup = copiare `data/`) |
| Impostazioni (`settings.py`) | Piccolo; la v3 ha tre impostazioni |
| Migrazioni Alembic della v2 | Schema nuovo |
| Test avversari dei verificatori (~40 file `verify_*`) | Verificano quasi tutti regole di sicurezza alimentare |
| Modalità cottura | Mai costruita nella v2 (solo nel prototipo, cancellato); resta `recipeText.ts` |
