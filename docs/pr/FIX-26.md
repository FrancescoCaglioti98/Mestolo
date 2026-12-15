## Task
FIX-26 — L'anteprima dell'editor delle ricette mostra le quantità convertite senza arrotondare ("453,6 g", "425,25 g", "226,8 g" con la fixture Budget Bytes) (origine: T11/FIX-22, collaudo finale giro 2; PIANO.md §4.1–§4.3)

## Cosa
- **Causa**: `PreviewLine` di `RecipeEditorPage.tsx` formattava `quantity` così com'è (`writtenQuantity` costruiva un `DisplayQuantity` senza arrotondare), e il parser converte le misure americane in modo esatto (1 lb = 453,6 g, 15 oz = 425,25 g, 8 oz = 226,8 g).
- **Correzione** (i passi di arrotondamento restano solo in `app/domain/scaling.py`, il client non arrotonda come dice `src/lib/quantity.ts`):
  - `app/domain/scaling.py`: `preview_quantity(quantity, unit)` = `round_quantity(…, NEAREST)`, gli stessi passi della scheda ricetta scalata; un numero senza unità vale pezzi.
  - `app/api/ingredient_lines.py`: `POST /api/ingredients/parse` restituisce per ogni riga anche `display` (`DisplayQuantity`, `null` senza quantità); `quantity` resta il valore esatto. `DisplayQuantityOut` è passato qui da `app/api/recipes.py` (che lo importa), per non definirlo due volte.
  - Frontend: `ParsedLine.display` in `features/recipes/types.ts`; `previewQuantity(t, line, language)` in `features/recipes/format.ts` (sostituisce `writtenQuantity`) formatta `display` con `formatQuantity` (la stessa funzione della scheda), oppure la nota ("q.b.").
  - `docs/API.md` (campo `display` dell'anteprima), `docs/DECISIONI.md` (1 riga).
- Risultato con Budget Bytes: **450 g** carne macinata, **430 g** polpa di pomodoro, **230 g** pasta, 480 ml brodo, **½ cucchiaino** sale (prima "0,5 cucchiaino"), 1 tazza cheddar. La riga salvata conserva 453,6 / 425,25 / 226,8 g.
- Altri punti dell'editor e dell'import controllati: l'anteprima dell'import da link è lo stesso `RecipeForm`/`PreviewLine` (corretto insieme); il foglio di correzione mostra solo nomi e testo della riga; la scheda e la modalità cottura usano già `display` del server (`shownLine`); i campi quantità di dispensa e spesa sono campi da modificare precompilati dal server (fuori scope). Nessun altro punto mostra una quantità grezza.

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- **Arrotondamento sul server**, non nel client: `src/lib/quantity.ts` dichiara che il client non arrotonda, e duplicare i passi in TypeScript avrebbe creato una seconda fonte. Per questo la prova del "453,6 → 450" è in pytest (dominio + API) e la Vitest prova che l'anteprima mostra `display` e mai la conversione esatta.
- **Al passo più vicino** (come la scheda), non per eccesso o per difetto: l'anteprima dice cosa ha letto il parser, non è né lista né dispensa (che restano sulle quantità esatte).
- **Pezzi**: l'anteprima mostra il valore scritto arrotondato al mezzo ("1½"), non l'arrotondamento per eccesso della scheda scalata ("2 (1,5)"): registrato in `docs/DECISIONI.md`.
- **Test esistenti cambiati**, solo perché il comportamento richiesto è cambiato:
  - E2E `recipe-import.spec.ts` (test di FIX-22): l'asserzione "425,25 g" nell'anteprima è diventata "430 g" (più "450 g", "230 g", "½ cucchiaino" e l'assenza di "453,6|425,25|226,8"); titolo aggiornato con FIX-26; aggiunto lo screenshot `recipe-import-us-units`.
  - `test_ingredient_lines_api.py::test_preview_gives_sections_quantities_and_recognition`: la risposta esatta ha il campo nuovo `display`.
  - `::test_preview_is_the_same_as_the_saved_lines_and_saves_nothing`: confronta gli stessi campi di prima su entrambi i lati (`display` c'è solo nell'anteprima).
  - `format.test.ts`: il test di `writtenQuantity` (funzione tolta) è sostituito da quelli di `previewQuantity`.

## Come testare (comandi ed esito)
- Nuovi test:
  - `backend/tests/test_scaling.py::test_preview_quantity_is_rounded_like_the_recipe_page` (453,6 → 450 g, 425,25 → 430 g, 226,8 → 230 g, 236,6 ml → 240 ml, 1360,8 g → 1,35 kg, 480 ml invariato, 1,5 cucchiai → 1½, 1,5 pezzi → 1½, numero senza unità → pezzi);
  - `backend/tests/test_ingredient_lines_api.py::test_preview_shows_converted_quantities_rounded_and_the_saved_line_stays_exact` (anteprima: `quantity` esatta + `display` arrotondato; poi `POST /api/recipes` con lo stesso testo: le righe salvate hanno 453,6 / 425,25 / 226,8 g, 480 ml, 0,5 tsp, 2 pezzi);
  - `frontend/src/features/recipes/format.test.ts` "previewQuantity" (2 test: 450 g, 430 g, 230 g, 240 ml, 1,35 kg; pezzi "2" e "1½", "½ cucchiaino", "q.b.");
  - E2E `frontend/e2e/recipe-import.spec.ts` "una ricetta americana in tazze e lattine mostra unità e quantità leggibili (FIX-22, FIX-26)" (mobile + desktop, backend vero, fixture Budget Bytes, navigazione lato client).
- **Controprova** (codice di produzione di `main` con `git stash`, test nuovi presenti):
  - pytest `test_ingredient_lines_api.py`: **2 failed** (i due test con `display`); `test_scaling.py`: errore di import (`preview_quantity` non esiste);
  - Vitest `format.test.ts`: **2 failed** (`previewQuantity is not a function`);
  - E2E (mobile, `-g FIX-26`): **1 failed** — `Expected substring: "430 g"`, `Received string: "425,25 gpolpa di pomodoro…"`.
- `git merge main`: "Already up to date" (base `869f3e5`).
- `make lint test`: verde — ruff "All checks passed!", mypy "no issues found in 174 source files" / "21 source files", eslint/tsc ok, pytest **1695 passed**, Vitest **287 passed** (45 file).
- `MESTOLO_E2E_PORT=18300 MESTOLO_E2E_FIXTURE_PORT=18301 make e2e`: **65 passed, 2 skipped** (i 2 già saltati con motivo scritto, invariati). Nessuna settimana nuova nel registro dei dati E2E.

## Cosa NON ho verificato
- Il DB vero del proprietario (`data/`): nessuna migrazione e nessun dato cambiano (si arrotonda solo la risposta dell'anteprima).
- La lingua inglese dell'anteprima nell'E2E (solo `formatQuantity`, già coperta per l'inglese da `src/lib/quantity.test.ts`).
- `scripts/flow_check`: l'anteprima non è un passo del test di accettazione via API (il campo `display` in più non cambia i campi letti).

## Screenshot (mobile 390×844, desktop 1440×900) — se UI
Generati da `make e2e` (non committati, `frontend/screenshots/` è ignorata):
- `frontend/screenshots/mobile/recipe-import-us-units.png`: anteprima di Budget Bytes, "450 g carne macinata di manzo", "½ cucchiaino sale", "430 g polpa di pomodoro", "480 ml brodo di carne"; Salva/Annulla visibili.
- `frontend/screenshots/desktop/recipe-import-us-units.png`: lo stesso a 1440×900, anche "230 g pasta".

## Rischi / debiti tecnici
- Un valore scritto a mano non tondo si vede arrotondato nell'anteprima ("333 g" → "330 g"), come nella scheda scalata; il testo originale della riga resta visibile sotto il nome, e il valore salvato è quello scritto.
- "½ cucchiaino" va a capo nella colonna larga 80 px della quantità (`w-20` di `PreviewLine`, già così prima di FIX-26): leggibile, non cambiato.
