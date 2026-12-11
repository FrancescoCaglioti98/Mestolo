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

## Tipi di dominio condivisi (contratto interno, orchestratore, prima dell'ondata 3)

Non è un'API HTTP: è il contratto tra i moduli puri di `backend/app/domain/` che partono in parallelo (T07 parser, T08 porzioni e quantità, poi T10, T40). Definito in `backend/app/domain/types.py`; i campi si aggiungono **solo in modo additivo**, con un default.

- `IngredientId = str` (slug del catalogo), `RecipeId = int`, `SlotId = int`.
- `ParsedLine(raw_text, quantity=None, unit=None, ingredient_id=None, note="", optional=False, group="")`, dataclass immutabile:
  - `quantity`/`unit`: ciò che il parser ha letto (unità del vocabolario `UNITS` del catalogo, es. `g`, `ml`, `tbsp`, `clove`, `piece`); `None` per "q.b." o se assenti (nota `"q.b."` in `note`);
  - `ingredient_id`: `None` = riga non riconosciuta (in lista con il testo originale, non tracciata in dispensa, `PIANO.md` §4.3);
  - `group`: nome della sezione (`""` = nessuna).
- Produttore: `app.domain.ingredient_parser` (T07). Consumatori: `app.domain.scaling` e la parte di aggregazione di `app.domain.shopping` (T08), che **non** importano il parser.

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
