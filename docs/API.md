# API di Mestolo

Contratti tra backend e frontend. Chi cambia o aggiunge un contratto (anche un campo) aggiorna questo file **nello stesso commit** (`CLAUDE.md`). Ogni area ha la sua sezione, scritta dal task che la possiede; se backend e frontend di un'area procedono in parallelo, la sezione esiste prima che partano.

## Convenzioni comuni

- **Prefisso**: tutte le rotte stanno sotto `/api`. Ogni modulo di `backend/app/api/` che espone `router` viene montato da solo sotto `/api` (le rotte del modulo si scrivono senza prefisso: `@router.get("/health")` → `GET /api/health`). Tutto ciò che non inizia con `/api` è della SPA.
- **Formato**: JSON in UTF-8 (`Content-Type: application/json`) in richiesta e risposta. Nomi dei campi in inglese, `snake_case`.
- **"Oggi" lo passa il client**: ogni rotta il cui risultato dipende dal giorno (piano, lista della spesa, dispensa, home, card, Proponimi) riceve `?today=YYYY-MM-DD` (data locale del client) e, dove serve, la settimana come lunedì `YYYY-MM-DD`. Il server non usa mai `date.today()` per decidere cosa mostrare, cosa contare come cucinato o cosa mettere in lista. Settimana = lunedì–domenica.
- **Date e orari**: date come `YYYY-MM-DD`; datetime in ISO 8601 **con fuso** (`2026-12-14T19:30:00+01:00` o `…Z`). Un datetime senza fuso in ingresso è un errore 422.
- **Errori: codici + parametri, mai frasi.** Il corpo di un errore applicativo è

  ```json
  { "detail": { "code": "recipe_not_found", "params": { "id": 42 } } }
  ```

  `code` è uno slug inglese stabile, `params` (facoltativo) contiene i valori da inserire nel testo. Il client traduce con `src/locales/{it,en}/<feature>.json`. Codici HTTP: 400 richiesta non valida per il dominio, 404 risorsa inesistente, 409 conflitto (es. duplicato), 422 validazione, 502 servizio esterno non raggiungibile (Open Food Facts, Bring!). Gli errori di validazione di FastAPI (422) restano nel loro formato standard (`detail` = lista di errori).
- **Segreti**: mai nelle risposte (né nei log). Le credenziali di Bring! esistono solo come variabili d'ambiente.
- **Client**: il frontend chiama sempre URL relativi `/api/...` (`src/lib/api.ts`: `apiGet`, `apiSend`; un errore diventa `ApiError` con `status` e `body`). In sviluppo Vite inoltra `/api` al backend; in produzione FastAPI serve sia la SPA sia l'API.

## Sistema

### `GET /api/health`

Stato del backend: usato dalla pagina iniziale, dal controllo del proxy di `make dev` e dall'healthcheck del container (T02).

Risposta `200`:

```json
{ "status": "ok" }
```

Nessun parametro; non tocca il database.

### Servizio della SPA compilata (T02)

FastAPI serve anche la SPA compilata (`frontend/dist`), dalla cartella `MESTOLO_STATIC_DIR` (`/app/static` nell'immagine, `frontend/dist` nel server E2E; default `static`, relativo a `backend/`). Regole (`backend/app/spa.py`, test in `backend/tests/test_spa.py`):

- `GET`/`HEAD` di un file esistente nella cartella → il file, con il suo `Content-Type`;
- `GET`/`HEAD` di qualunque altro percorso **fuori da `/api`** (deep link: `/recipes/1`, `/plan`) → `index.html` (`200`, `text/html`, `Cache-Control: no-cache`, così una nuova immagine si vede subito);
- un percorso sconosciuto sotto `/api` (`/api`, `/api/`, `/api/xyz`) → `404` JSON standard (`{"detail": "Not Found"}`), **mai** `index.html`; un metodo sbagliato su una rotta API esistente resta `405`;
- nessun file fuori dalla cartella (né con `..` né con link simbolici);
- se la cartella non esiste o non contiene `index.html` si serve solo `/api` (in sviluppo la SPA la serve Vite).

## Catalogo ingredienti (T06)

Sola lettura: il catalogo è `backend/app/seed/ingredients.yaml`, caricato e validato all'avvio (hook `catalog.load`, priorità 20). Non dipende da "oggi" e non tocca il database. Lo usano le caselle di ricerca: correzione del riconoscimento di una riga nell'editor (T11), "Aggiungi" della dispensa (T31), ingredienti da usare nelle voglie (T23).

### Oggetto `Ingredient`

```json
{
  "id": "rice",
  "name_it": "riso",
  "name_en": "rice",
  "synonyms_it": ["riso arborio", "riso carnaroli"],
  "synonyms_en": ["arborio rice"],
  "aisle": "pantry",
  "default_unit": "g",
  "scale_type": "linear",
  "kind": "long_life",
  "shelf_life_days": 730,
  "density_g_per_ml": null,
  "piece_weight_g": null,
  "purchase_unit": null,
  "purchase_unit_g": null,
  "package_size": null,
  "usual_package": { "amount": 1000.0, "unit": "g" },
  "stock_candidate": true
}
```

- `aisle`: `produce|bakery|meat|fish|dairy|deli|frozen|pantry|spices|drinks|household|other` (reparto predefinito).
- `default_unit`: `g|ml|piece` (unità del prodotto, anche in dispensa).
- `scale_type`: `linear|piece|to_taste|sublinear|fixed` (`PIANO.md` §4.3).
- `kind`: `fresh|long_life`, proposto dal catalogo (l'utente lo può cambiare per la sua dispensa, T31).
- `shelf_life_days`: durata tipica in casa, sempre presente.
- `purchase_unit`: `bunch|head|piece|pack` o `null`; `purchase_unit_g` solo se c'è `purchase_unit`; `package_size` = pezzi per confezione (uova 6).
- `usual_package`: `{amount, unit}` con `unit` = `default_unit`, oppure `null`. Sempre presente se `stock_candidate` è vero.
- `stock_candidate`: proposto come scorta al primo uso della dispensa.
- I nomi da mostrare sono `name_it` / `name_en` secondo la lingua della UI.

### `GET /api/ingredients?q=<testo>&limit=<n>`

Ricerca su nomi e sinonimi it/en, normalizzati (maiuscole, accenti, apostrofi tipografici ignorati). Ordine: termine esatto, poi termine che inizia con `q`, poi parola che inizia con `q`, poi sottostringa; a parità, per `name_it`. `q` vuoto o assente → tutte le voci per `name_it`.

- `q`: stringa, facoltativo (default `""`).
- `limit`: intero 1–500, default 20. Fuori intervallo → 422 (formato standard di FastAPI).

Risposta `200` (lista vuota se nessuna voce corrisponde):

```json
{ "items": [ { "id": "olive_oil", "name_it": "olio extravergine d'oliva", "...": "..." } ] }
```

### `GET /api/ingredients/{id}`

Risposta `200`: un `Ingredient`. Id sconosciuto → `404`:

```json
{ "detail": { "code": "ingredient_not_found", "params": { "id": "unicorn_meat" } } }
```

## Impostazioni (T04)

Le tre impostazioni di `PIANO.md` §3 ("Impostazioni"), lette e cambiate dal **menu impostazioni** della barra di navigazione (non è una voce, `PIANO.md` §5.1). Tipi e default stanno solo in `AppSettings` di `app/services/settings.py` (T05). Non dipendono da "oggi".

### Oggetto `Settings`

```json
{ "household_size": 2, "language": "it", "bring_list": null, "bring_available": false }
```

- `household_size`: persone di casa, intero da 1 a `MAX_SERVINGS` (99, `app/domain/limits.py`; lo stesso massimo dello stepper delle porzioni nel frontend, `src/lib/limits.ts`). Default 1. È il default di `meal_slot.people` (T20).
- `language`: `it|en`, lingua della UI. Default `it`. Il client la applica all'avvio (la copia in `localStorage` serve solo a disegnare la prima schermata già nella lingua giusta).
- `bring_list`: nome della lista di Bring! a cui inviare la spesa (T43), oppure `null` (non scelta).
- `bring_available`: **sola lettura**, vero se sul server sono impostate entrambe le variabili d'ambiente `BRING_EMAIL` e `BRING_PASSWORD` (non vuote). Senza credenziali la riga della lista nel menu e il pulsante "Invia a Bring!" (T43) non si vedono. Le credenziali non compaiono mai nella risposta.

### `GET /api/settings`

Risposta `200`: un `Settings` (i default se nessuna impostazione è mai stata scritta).

### `PATCH /api/settings`

Cambia solo le chiavi presenti nel corpo (una o più tra `household_size`, `language`, `bring_list`); le altre restano come sono. Risposta `200`: il `Settings` aggiornato.

```json
{ "household_size": 3 }
```

- `bring_list`: il testo viene ripulito dagli spazi ai lati; `""` o `null` = nessuna lista.
- Corpo con una chiave sconosciuta (anche `bring_available`) o un valore del tipo sbagliato (es. `"household_size": "tre"`) → `422` nel formato standard di FastAPI.
- Valore fuori dal dominio (`household_size` < 1 o > 99, `language` diversa da `it`/`en`) → `400`, nulla viene salvato:

  ```json
  { "detail": { "code": "invalid_setting", "params": { "key": "household_size" } } }
  ```

- Il client, dopo la risposta, chiama `invalidateKitchen` (le persone di casa sono il default dei pasti; piano, spesa e home dipendono dal piano).

## Tipi di dominio condivisi (contratto interno, orchestratore, prima dell'ondata 3)

Non è un'API HTTP: è il contratto tra i moduli puri di `backend/app/domain/` che partono in parallelo (T07 parser, T08 porzioni e quantità, poi T10, T40). Definito in `backend/app/domain/types.py`; i campi si aggiungono **solo in modo additivo**, con un default.

- `IngredientId = str` (slug del catalogo), `RecipeId = int`, `SlotId = int`.
- `ParsedLine(raw_text, quantity=None, unit=None, ingredient_id=None, note="", optional=False, group="")`, dataclass immutabile:
  - `quantity`/`unit`: ciò che il parser ha letto (unità del vocabolario `UNITS` del catalogo, es. `g`, `ml`, `tbsp`, `clove`, `piece`); `None` per "q.b." o se assenti (nota `"q.b."` in `note`);
  - `ingredient_id`: `None` = riga non riconosciuta (in lista con il testo originale, non tracciata in dispensa, `PIANO.md` §4.3);
  - `group`: nome della sezione (`""` = nessuna).
- Produttore: `app.domain.ingredient_parser` (T07). Consumatori: `app.domain.scaling` e la parte di aggregazione di `app.domain.shopping` (T08), che **non** importano il parser.

### Parser delle righe (T07, contratto interno per T10, T11, T12, T40)

Funzioni pure di `app.domain.ingredient_parser` (ricevono il `Catalog` e gli alias come argomenti, niente DB):

- `parse_line(text, catalog, *, aliases=None, group="") -> LineParse`: `LineParse(line: ParsedLine, name: str, match)`. `name` è la chiave dell'alias (`ingredient_alias.text`); `match` è `"alias" | "name" | "line" | "fuzzy" | None` (come è stato riconosciuto; `None` = non riconosciuto). Unità del vocabolario `UNITS`; `clove`/`stalk` diventano `piece` se la voce riconosciuta è a pezzi (aglio, sedano).
- `aliases`: `Mapping[str, IngredientId | None]`, testo normalizzato → id, `None` = "nessuno". Un alias verso un id assente dal catalogo è ignorato.
- `parse_ingredients(text, catalog, *, aliases=None) -> tuple[LineParse, ...]`: testo incollato con sezioni (`## Nome` sempre; `…:` se inizia con `Per `/`For ` o è una parola di sezione nota).
- `parse_steps(text) -> tuple[TextLine, ...]` (`TextLine(group, text)`): passaggi con sezioni (basta il `:` finale).
- `split_sections(text, kind)` / `sections_to_text(lines, kind)` con `kind = "ingredients" | "steps"`: round-trip testo ↔ struttura senza perdite (una riga che sembrerebbe un'intestazione si scrive con `\` davanti).
- `catalog_terms(catalog, ingredient_id) -> str`: valore di `recipe_ingredient.catalog_terms` (nomi e sinonimi it/en, separati da spazi, senza doppioni; `""` se `None` o sconosciuto).
- `name_key(text)`: forma normalizzata di un nome (la stessa di `LineParse.name`).
- `PARSER_VERSION`: da cambiare quando una modifica può cambiare il risultato di una riga già salvata.

Servizio `app.services.recipe_lines` (DB): `load_aliases(session)`, `reanalyze_lines(session, catalog, *, aliases=None)` (rianalizza le righe `parser`, aggiorna `catalog_terms` delle righe `user`; fa il commit), `reanalyze_if_needed(session, catalog)` (hook di avvio `recipes.reparse`, priorità 25, solo se catalogo o parser sono cambiati).

## Quantità (forma JSON condivisa, T08)

Non è una rotta: è la forma in cui le API che mostrano quantità (scheda ricetta con `?servings=N`, T10; lista della spesa, T41; modalità cottura, T52) serializzano i tipi di `app/domain/scaling.py` e `app/domain/shopping.py`. Il client li formatta con `src/lib/quantity.ts` (namespace di traduzione `quantity`); il server non manda mai frasi.

- **`DisplayQuantity`** — quantità arrotondata, pronta da mostrare:
  ```json
  { "amount": 1.25, "unit": "kg", "whole": 1, "fraction": null, "exact": null }
  ```
  `unit`: un'unità di `catalog.UNITS` (`g`, `ml`, `piece`, `tbsp`, `tsp`, `pinch`, `clove`, `bunch`, `stalk`, `head`, `pack`) oppure `kg`/`l` da 1000 g/ml in su; `whole` + `fraction` (`"1/4"`, `"1/2"`, `"3/4"` o `null`) per cucchiai e unità contabili ("2½"); `exact`: il valore esatto quando un ingrediente a pezzi è stato arrotondato per eccesso ("2 (1,5)"), altrimenti `null`.
- **`IndicativeQuantity`** — quantità indicativa della lista e quantità precompilata della spunta (`PIANO.md` §4.6):
  ```json
  { "kind": "packages", "display": { "amount": 1, "unit": "pack", "whole": 1, "fraction": null, "exact": null }, "package_size": 6 }
  ```
  `kind`: `about` ("circa 20 g", "circa 1,25 kg"), `amount` ("1 kg": quantità esatta, es. una confezione abituale precompilata), `count` (unità intere: "4" pezzi, "1 mazzetto", "2 teste"), `packages` ("1 confezione da 6": `display.amount` confezioni da `package_size`). `package_size` è `null` tranne che per `packages`.
- **Quantità precompilata** (`Prefill`): `{ "shown": IndicativeQuantity, "amount": 600.0 | null, "unit": "g" }` — `amount` è la stessa quantità nell'unità del prodotto (`default_unit`: `g`, `ml`, `piece`), quella dell'evento `purchase` della dispensa; `null` se non si può sapere (una testa d'aglio): l'acquisto si registra senza quantità.

## Stima della dispensa (contratto interno, T30)

Non è un'API HTTP: è il contratto di `backend/app/domain/pantry.py` per T31 (servizio e pagina), T40 (lista), T50 (card), T51 (home). Tutte funzioni pure; "oggi" è sempre un argomento.

- Ingressi: `Product(item_key, kind, is_stock, unit, margin, shelf_life_days, usual_package=None, expires_on=None)`; `Event(type, on, amount=None, source="manual")` con `on` = giorno **locale**; `Use(on, amount, source="plan"|"cooking", to_taste=False)` con `amount` nell'unità del prodotto (`None` se non convertibile o "q.b."; per "q.b." `to_taste=True`).
- `estimate(product, events, uses, today) -> PantryState(item_key, kind, is_stock, amount, confidence, status, reasons, stock_state, answer, rhythm_due, reference_amount, aligned_on, last_purchase_on, last_question_on)`.
  - `confidence`: `high|medium|low`; `status`: `in_casa|incerto|finito|sconosciuto` (freschi), `ok|basso|finito|sconosciuto` (lunga conservazione); `stock_state`: `ok|running_low|finished`; `answer`: `to_buy|finished|None`.
  - `reasons` (codici `Reason`, li traduce la UI): `never_seen`, `purchased`, `purchased_usual_package`, `purchased_unknown_amount`, `carried_over`, `answered_have`, `answered_enough`, `answered_to_buy`, `answered_finished`, `manual_set`, `running_low`, `card_ignored`, `unknown_use`, `estimate_zero`, `many_uses`, `not_recent`, `stale`, `rhythm_due`, `shelf_life_passed`, `expired` (+ `needed_soon` per le domande urgenti).
- `needs_check(state, need) -> "none"|"check"|"buy"`: `need` = fabbisogno fino a domenica (`None` = senza quantità, `0` = nessun pasto lo usa). `counts_as_to_buy(decision)`: `check` senza risposta conta tra le voci da comprare.
- `calibrate(margin, estimate_before, answer, need=None) -> float`: nuovo margine da salvare in `pantry_product.margin` quando arriva una risposta.
- `purchase_rhythm(dates) -> float|None`, `is_rhythm_due(dates, today)`, `confidence(days, uses, unknown_uses, rhythm_due)`.
- `shows_on_card(state) -> bool` (chip dei freschi nella card), `is_expiring_soon(product, today)` (D4, `EXPIRY_SOON_DAYS`).
- `urgent_questions(states, needs_next_day, stock, today) -> tuple[UrgentQuestion(item_key, reason), ...]` (al massimo `MAX_URGENT`).
- Costanti: `INITIAL_MARGIN` (margine di un prodotto nuovo), `EXPIRY_SOON_DAYS` e le altre di §4.8, solo in questo modulo.

## Proponimi: dominio (contratto interno, T24)

Non è un'API HTTP: è il contratto di `backend/app/domain/proposals.py` per **T25** (endpoint e UI). Funzioni pure, deterministiche: "oggi" e il `seed` sono argomenti. T25 costruisce gli ingressi dal DB e salva i risultati; il dominio non salva nulla.

**Ingressi** (dataclass immutabili; i valori chiusi sono gli stessi stringhe di `app/models/enums.py`):
- `Candidate(recipe_id, title, category, tags=(), total_min=None, is_favorite=False, to_try=False, to_try_since=None, ingredient_ids=frozenset(), ingredient_texts=(), ratings=(), last_cooked=None)` — **ogni** ricetta del ricettario (nessun filtro: anche quelle cucinate di recente, la penalità la decide il punteggio):
  - `total_min` = `prep_min + cook_min` (solo quello noto se l'altro manca; `None` se mancano entrambi: nessuna penalità);
  - `ingredient_ids` = `ingredient_id` delle righe riconosciute; `ingredient_texts` = `raw_text` di ogni riga **più** `catalog_terms` delle righe riconosciute (nomi e sinonimi it/en, `app.domain.ingredient_parser.catalog_terms`);
  - `ratings` = `RatingInfo(on, verdict, stars=None, effort=None)` per ogni riga di `rating` della ricetta (`on` = `rating.date`), in qualunque ordine;
  - `last_cooked` = data dell'ultimo **pasto fatto** con la ricetta (slot `recipe`, non `skipped`, data < oggi del client oppure con `cooked_at`; mai gli avanzi), `None` se mai;
  - `to_try_since` = `recipe.to_try_since` come giorno locale: il bonus "da provare" vale finché la ricetta non è cucinata in quel giorno o dopo.
- `WeekSlot(slot_id, on, meal, kind, recipe_id=None, skipped=False, draft_recipe_id=None, draft_rejected=())` — le 14 righe di `meal_slot` della settimana mostrata. `recipe_id`: la ricetta di uno slot `recipe` **e**, per uno slot `leftover`, la ricetta del pasto d'origine (contano entrambi per la varietà).
- `Wishes(tags=(), words=(), ingredients_to_use=())` — `week_wishes` della settimana mostrata; `ingredients_to_use` = `IngredientToUse(ingredient_id=None, text="")` per ogni ingrediente scritto a mano (id del catalogo o testo) **più** quelli automatici della dispensa (T23: in scadenza entro `EXPIRY_SOON_DAYS`, freschi a fine durata). I doppioni contano una volta.

**Funzioni**:
- `propose_week(candidates, slots, *, today, seed, wishes=None) -> tuple[Proposal, ...]` — un nuovo giro: una `Proposal(slot_id, recipe_id, score, reasons)` per ogni slot `empty` con data ≥ `today`, in ordine di pasto (mai slot passati, `free`, `out`, `leftover`, `recipe`). Bozze e `draft_rejected` del giro precedente sono ignorati (il nuovo giro li sostituisce). Nessuna ricetta → tupla vuota.
- `change_proposal(slot_id, candidates, slots, *, today, seed, wishes=None) -> Change(slot_id, proposal, rejected)` — "cambia": la bozza attuale conta come scartata; `rejected` è il **nuovo** `draft_rejected` da salvare; `proposal` è `None` (`outcome == "no_other_proposal"`) se non resta nessuna ricetta. Le bozze degli altri slot contano per la varietà. Slot sconosciuto o non proponibile → `SlotNotProposableError(slot_id)` (T25: 400 o 409 secondo le convenzioni).
- `is_proposable(slot, today)`, `score_candidate(candidate, slot, *, wishes=None, context=None, seed=0) -> Score(recipe_id, total, parts, reasons)` (ogni termine del punteggio in `parts`, utile per i test).

**Motivi** (`Proposal.reasons`, al massimo 2, solo positivi, in quest'ordine di priorità) — da salvare in `meal_slot.draft_reasons` con `[r.as_dict() for r in reasons]`, forma `{"code": ..., "params": {...}}`; la frase la scrive la UI:

| Codice | Params | Quando | Esempio di testo |
|---|---|---|---|
| `to_try` | — | da provare e non ancora cucinata | "Da provare" |
| `wish` | `wish` (la voglia come scritta) | un tag della voglia tra i tag, o una parola trovata in titolo, tag o ingredienti | "Voglia: pesce" |
| `uses_ingredient` | `ingredient_id` **oppure** `text` | un ingrediente da usare presente | "Usa le zucchine" |
| `favorite` | — | preferita | "Preferita" |
| `liked` | — | valutazioni positive nel complesso e l'ultima 👍 | "Ti è piaciuta" |
| `not_cooked_lately` | `days` | non cucinata da ≥ 21 giorni | "Non la fai da 30 giorni" |
| `never_cooked` | — | mai cucinata (non mostrato insieme a `to_try`) | "Mai provata" |

**Seed**: per "Proponimi" il servizio usa un seed nuovo a ogni pressione (es. `secrets.randbits(32)`), così una nuova pressione può dare una settimana diversa; per "cambia" qualunque seed va bene (le scartate si accumulano, niente alternanza).

**Ricerca delle voglie**: testo normalizzato (minuscole, senza accenti), ogni parola della voglia deve essere l'**inizio** di una parola del testo (`zucchin` trova "zucchine"; "pesce" non trova "pesca"; "al forno" vuole entrambe le parole), come la ricerca a prefisso di §4.1.

Pesi e soglie: costanti in testa al modulo (`FAVORITE`, `TO_TRY`, `WISH`/`WISH_MAX`, `INGREDIENT_TO_USE`/`INGREDIENT_TO_USE_MAX`, `LONG_WEEKDAY`/`WEEKDAY_MAX_MINUTES`, `SAME_RECIPE_IN_WEEK`, `SAME_CATEGORY_AS_PREVIOUS`, `NOISE_MAX`, `MAX_REASONS`…), definite una sola volta.
## Lista della spesa: dominio (contratto interno, T40)
Non è un'API HTTP: è il contratto di `build_list` in `backend/app/domain/shopping.py` per **T41** (servizio, API e UI della lista), **T43** (Bring!) e **T51** (home). Funzione pura, chiamata **a ogni lettura** della lista (niente "genera/rigenera"): T41 costruisce gli ingressi dal DB e serializza l'uscita, senza toccare il dominio.
```python
build_list(plan_needs, pantry_states, manual_items, today, *,
           catalog, aisle_order, aisle_overrides=None, cart=frozenset()) -> ShoppingList
```
### Ingressi
- `plan_needs: Iterable[PlannedMeal]` — gli slot del piano attorno a `today` (almeno quelli della settimana di `today`; quelli fuori orizzonte sono ignorati). `PlannedMeal(slot_id, on, meal, kind, recipe_title="", recipe_servings=1, servings=1, lines=(), skipped=False, cooked=False)`:
  - `on` = `meal_slot.date`, `meal` = `lunch|dinner`, `kind` = `meal_slot.kind` (solo `recipe` aggiunge qualcosa);
  - `recipe_title`, `recipe_servings` (≥ 1) e `lines` (`ParsedLine` delle righe salvate, facoltative comprese: le esclude il dominio) della ricetta; `servings` = `meal_slot.servings` (≥ 1);
  - `cooked` = `meal_slot.cooked_at` non nullo (un pasto di oggi cucinato con la modalità cottura è "fatto").
  - **Orizzonte** (`meals_in_horizon(meals, today)`): slot `recipe`, non `skipped`, non `cooked`, con `today ≤ on ≤ domenica` della settimana di `today` (`horizon(today)`, `week_bounds(day)`). Il lunedì entra la nuova settimana. Gli slot di avanzi, liberi, fuori e vuoti non aggiungono nulla; una bozza di Proponimi non accettata non è un pasto (`kind` resta `empty`).
- `pantry_states: Mapping[item_key, PantryState]` — `pantry.estimate(...)` di **ogni** `pantry_product` (stessi ingressi di T31: "Stima della dispensa"), per `item_key`. Una chiave assente = mai visto dalla dispensa (D3). Le risposte di "Controlla" (`have`/`to_buy`, `source="check"`) arrivano qui come eventi: "ce l'ho" toglie la voce, "da comprare" la sposta tra quelle da comprare.
- `manual_items: Iterable[ManualItem]` — `ManualItem(id, label, ingredient_id=None, aisle="other")` dalle righe aperte di `shopping_manual_item` (più quelle spuntate oggi, che finiscono nel carrello). Chiave = `item_key(ingredient_id, label)`.
- `today: date` — dal client (`?today=`).
- `catalog` — `get_catalog()`.
- `aisle_order: Sequence[str]` — chiavi della tabella `aisle` ordinate per `position`.
- `aisle_overrides: Mapping[item_key, aisle]` — tabella `aisle_override`.
- `cart: Collection[item_key]` — `shopping_cart.item_key` con `date == today`.
### Regole (PIANO.md §4.6, §4.7)
Per ogni voce con un fabbisogno nell'orizzonte (`plan_need`: righe scalate e sommate con T08, facoltative escluse):
| Caso | Sezione |
|---|---|
| `water` (`NEVER_SHOPPED`) | mai, salvo voce a mano |
| riga non riconosciuta, senza stato di dispensa | `buy`, con il testo della riga senza quantità e unità (`label`) |
| mai vista (`pantry_states` senza la chiave o `status == "sconosciuto"`) | **D3** `UNSEEN_RULE` per `kind` (dello stato, se c'è, altrimenti del catalogo): `fresh` → `buy`, `long_life` → `check` |
| altrimenti | `pantry.needs_check(stato, fabbisogno nell'unità del prodotto)` (`None` per le sole righe "q.b."/pizzico): `none` → non in lista, `check`, `buy`; se una parte del fabbisogno non si converte e la dispensa ha una quantità, un `none` diventa `check` |
Poi: le **scorte** (`is_stock`) senza fabbisogno con `needs_check(stato, 0)` ≠ `none` ("sta finendo"/finito → `buy`, ritmo superato → `check`); le **voci a mano** sempre in `buy` (una voce a mano con la stessa chiave di una voce del piano si unisce a lei e la porta in `buy`); ogni chiave di `cart` va in `cart` (anche se il piano non la chiede più: una voce spuntata non sparisce in giornata).
### Uscita
- `ShoppingList(check, aisles, cart)`:
  - `check: tuple[ListItem]` — "Controlla prima di uscire", nell'ordine dei reparti;
  - `aisles: tuple[AisleGroup(aisle, items)]` — voci da comprare raggruppate per reparto nell'ordine di `aisle_order` (reparti sconosciuti in fondo, mai persi), voci per `label`; solo reparti non vuoti;
  - `cart: tuple[ListItem]` — "Nel carrello", per `label`;
  - `to_buy` (proprietà): le voci di `aisles` in fila;
  - **`items_to_buy`** (proprietà): `check + to_buy`, cioè le voci da comprare **più quelle di "Controlla" senza risposta** — è ciò che inviano "Invia a Bring!" (T43) e propone "Ho fatto la spesa" (D1).
- `ListItem(key, label, ingredient_id, aisle, section, quantity, needed, prefill, uses, manual_ids, need_amount)`:
  - `key`: `item_key` stabile (id del catalogo o testo normalizzato) per spunta, carrello e reparto spostato;
  - `label`: `name_it` del catalogo (il client può usare `name_en` da `ingredient_id`), il testo della riga per le non riconosciute, il testo della voce a mano, la chiave per una scorta scritta a testo;
  - `aisle`: override, altrimenti reparto del catalogo / della voce a mano, altrimenti `other`;
  - `section`: `buy|check|cart`;
  - `quantity: tuple[IndicativeQuantity]` — **da comprare**, indicativa e arrotondata per eccesso sul totale, nell'unità d'acquisto (forma JSON in "Quantità"); se la dispensa ne ha con certezza una parte (stato `in_casa`/`ok`, fiducia non `low`, nessuna risposta "finito/da comprare") la **differenza**; vuota per "q.b." e per le scorte senza fabbisogno;
  - `needed: tuple[IndicativeQuantity]` — il fabbisogno fino a domenica (da mostrare in "Controlla", §4.7);
  - `prefill: Prefill | None` — quantità precompilata della spunta (da `quantity`); `None` = acquisto senza quantità;
  - `uses: tuple[ItemUse(slot_id, on, meal, recipe_title, amounts, to_taste)]` — "a cosa serve", per data e pasto; `amounts` = `DisplayQuantity` del pasto arrotondate per eccesso (vuote se "q.b.");
  - `manual_ids`: id delle voci a mano dietro la voce (per toglierle).
  - `need_amount: float | None` — fabbisogno esatto fino a domenica nell'unità del prodotto (`None` se non quantificato): è l'`amount` dell'evento `have` di "ce l'ho" e il `need` di `pantry.calibrate`.
- Costanti: `UNSEEN_RULE` (D3) e `NEVER_SHOPPED` solo in `app/domain/shopping.py`.
