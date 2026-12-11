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
