## Task
FIX-22 — Unità poco leggibili per le ricette in tazze (fixture Budget Bytes): "Cheddar circa 40 ml" e "Polpa di pomodoro serve 1" senza unità (origine: T07/T11/T41, collaudo finale; PIANO.md §4.1–§4.3, §4.6)

## Cosa
**Cause trovate**
1. *Cheddar circa 40 ml*: il parser convertiva ogni tazza in ml già alla lettura (`cup`/`tazza` → 240 ml) e `cheddar` non aveva `density_g_per_ml`: in lista la quantità restava in ml ("1 cup" per 6 porzioni, pianificata per 1 → 40 ml). Lo stesso per ogni solido senza densità misurato in tazze, anche nella scheda scalata ("80 ml shredded cheddar").
2. *Polpa di pomodoro serve 1*: "1 15oz. can diced tomatoes" — il parser leggeva "1" come pezzi e "15 oz" restava nel nome; i contenitori (can, lattina, barattolo, scatola, vasetto, jar…) erano `piece`, e per un prodotto in grammi senza peso del pezzo la lista mostrava un numero nudo. Anche "1 (15 oz.) can" non vinceva sul pezzo per il punto dopo `oz`.

**Correzioni**
- `app/domain/ingredient_parser.py` (`PARSER_VERSION` 3.3, dopo il 3.2 di FIX-18: le righe salvate si rileggono all'avvio):
  - `cup`/`tazza` restano unità `cup`; diventano ml (×`CUP_ML`) solo se l'ingrediente è in `ml` (latte, brodo: invariato rispetto a prima);
  - contenitori: `can` (can, tin, lattina, scatola, scatoletta, barattolo) e `jar` (jar, vasetto); un contenitore di un ingrediente a pezzi resta `piece` (come spicchio e costa);
  - una dimensione col contenitore vince: "1 15oz. can" → 425 g, "2 15 oz cans" → 850 g, "1 400 g lattina" → 400 g; "(15 oz.)" tra parentesi ora è letto anche col punto.
- `app/domain/scaling.py`: `CUP_ML = 240` (unica costante), `cup` tra le misure da cucina (quarti, mezzi), `can`/`jar` tra le unità contabili; `split_amount` riconosce la tazza sia come `cup` sia come ml (liquidi).
- `app/domain/shopping.py`: `cup` in `VOLUME_ML` (convertibile in g con la densità, in ml per i liquidi); una tazza non convertibile resta "circa 1 tazza", mai ml.
- `app/domain/catalog.py`: `UNITS` + `cup`, `can`, `jar`.
- `app/seed/ingredients.yaml`: `density_g_per_ml` per i formaggi misurati in tazze (cheddar 0,5, mozzarella 0,5, formaggio grattugiato 0,45, emmental, groviera, fontina, provolone, formaggio 0,5, feta 0,65, ricotta 1,05, formaggio spalmabile 1,0, fiocchi di latte 0,95, mascarpone 1,0), al limite alto del peso di una tazza.
- Frontend: `src/lib/quantity.ts` + `src/locales/{it,en}/quantity.json`: "tazza/tazze", "scatola/scatole", "vasetto/vasetti" (cup/can/jar).
- `docs/API.md` (vocabolario delle unità), `docs/DECISIONI.md` (2 righe).

Risultato con la fixture Budget Bytes (pianificata per 1 su 6 porzioni): **Cheddar · circa 20 g**, **Polpa di pomodoro · circa 75 g**; scheda per 3 porzioni: "½ tazza shredded cheddar"; anteprima dell'editor: "1 tazza", "425,25 g".

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- **Nessuna conversione incerta**: `can`/`jar` senza dimensione scritta **non** si convertono con `usual_package` (una lattina americana è 425 g, quella italiana 400 g: stimare dal pacco abituale potrebbe far consumare meno del vero). Restano "1 scatola" in lista e un uso senza quantità in dispensa, come prima (regola 2 di §4.8).
- **Densità dei formaggi per eccesso** (cheddar 120 g a tazza contro 113 g USDA): una tazza non conta mai meno formaggio, quindi la dispensa non stima di più; in lista si compra al più un po' di più (quantità indicative). **Parmigiano, grana e pecorino senza densità di proposito**: "2 cucchiai di parmigiano" resta non convertibile (decisione di T40 in `docs/DECISIONI.md`, e i test di T40 lo usano come esempio). Una tazza di parmigiano mostra quindi "circa 1 tazza".
- **La tazza dei liquidi resta in ml già nel parser** (come per gli spicchi → pezzi): la scheda scalata del brodo continua a mostrare ml e i test esistenti sui liquidi ("1 1/2 cups milk" → 360 ml, "2 cups beef broth" → 480 ml) sono invariati.
- **Scheda**: per un solido la scheda scalata mostra la misura della ricetta ("½ tazza"), come per i cucchiai (che restano cucchiai); la conversione in grammi è della lista.
- Un solo test esistente cambia attesa, perché è proprio il comportamento corretto da FIX-22: `test_quantities_and_units["¾ cup sugar"]` da 180 ml a 0,75 `cup` (lo zucchero è un solido: in lista diventa grammi con la sua densità, come prima).

## Come testare (comandi ed esito)
- Nuovi test:
  - `backend/tests/test_ingredient_parser.py::test_cups_and_containers_keep_a_readable_unit` (16 casi: cup cheddar/parmesan/mozzarella shredded, tazza di riso, cups beef broth e tazza di latte → ml, "1 can", "2 cans", lattina, scatolette di tonno, barattolo di pelati, vasetto di pesto, "1 15oz. can … ($0.89)", "1 (15 oz.) can", "2 15 oz cans", "1 400 g lattina") e `::test_a_container_of_an_ingredient_counted_in_pieces_is_a_piece`;
  - `backend/tests/test_shopping_quantities.py::test_a_cup_of_cheese_is_shown_in_grams_never_in_millilitres`, `::test_a_cup_of_a_solid_without_density_stays_a_cup`, `::test_a_can_is_a_readable_unit_or_the_weight_written_with_it` (parser vero → lista);
  - `backend/tests/test_recipe_import_api.py::test_budget_bytes_cups_and_cans_are_readable_in_the_recipe_and_the_list` (import della fixture, scheda a 3 porzioni, piano + `GET /api/shopping`: cheddar `about 20 g`, polpa `about 75 g`);
  - `backend/tests/test_scaling.py::test_split_amount` (+2 casi: tazza, lattine);
  - `frontend/src/lib/quantity.test.ts` "names cups and containers";
  - E2E `frontend/e2e/recipe-import.spec.ts` "una ricetta americana in tazze e lattine mostra unità leggibili (FIX-22)" (mobile + desktop, backend vero, fixture servita dal server delle fixture): anteprima "1 tazza", "425,25 g", "480 ml"; scheda a 3 porzioni "½ tazza shredded cheddar".
- **Controprova**: con `backend/app`, `quantity.ts` e le traduzioni di `main` (git stash) falliscono 19 test backend nuovi/aggiornati (tutti i casi del parser con tazza/contenitore, i 3 della lista, l'API Budget Bytes) e il test Vitest; passano solo i casi "di guardia" che erano già giusti (brodo e latte in ml, uova a pezzi).
- `make lint test` dopo `git merge main` (`f7c5b68`): verde — ruff "All checks passed!", mypy strict su `app/domain` senza problemi, eslint/tsc ok, pytest **1662 passed**, Vitest **286 passed** (45 file).
- `MESTOLO_E2E_PORT=18300 MESTOLO_E2E_FIXTURE_PORT=18301 make e2e` (stesso commit): **65 passed, 2 skipped** (i 2 già saltati con motivo scritto, invariati). Nessuna settimana nuova nel registro dei dati E2E: solo i nomi della ricetta Budget Bytes e dei suoi tag per `recipe-import.spec.ts`.

## Cosa NON ho verificato
- Il DB vero del proprietario (`data/`): le righe salvate dal parser si rileggono all'avvio (`recipes.reparse`, `PARSER_VERSION` 3.3); quelle corrette a mano no.
- La controprova dell'E2E contro il codice di `main` (fatta solo per i test pytest e Vitest).
- "14-ounce can" con il trattino (non presente nelle fixture): resta letto come prima (pezzo).

## Screenshot (mobile 390×844, desktop 1440×900) — se UI
Nessuno nuovo: cambiano solo le parole delle unità.

## Rischi / debiti tecnici
- `bicchiere` resta 200 ml anche per un solido senza densità ("1 bicchiere di parmigiano grattugiato" → ml): caso raro, annotato in "Da fare scoperti".
- La scheda scalata mostra le tazze dei solidi arrotondate ai quarti (¼ di tazza per 1/6): stessa regola dei cucchiai.
